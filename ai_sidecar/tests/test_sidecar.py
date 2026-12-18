import asyncio
import json
from unittest.mock import AsyncMock

import groq
import httpx
import pytest
from django.core.management import call_command
from fastmcp.utilities.tests import run_server_async

from ai_sidecar import assistant, config, server
from ai_sidecar.chatbot_utils import format_tool_response
from ai_sidecar.llm import groq_client
from appointments.models import BookAppointment
from doctors.models import Doctor


@pytest.fixture
def service_token(settings, monkeypatch):
    token = "synthetic-service-token"
    settings.INTERNAL_API_TOKEN = token
    monkeypatch.setattr(config, "INTERNAL_API_TOKEN", token)
    return token


@pytest.mark.django_db
@pytest.mark.parametrize("resource", ["doctors", "availability-slots"])
def test_internal_directory(api, resource, service_token, settings):
    path = f"/api/internal/{resource}/"
    assert api.get(path).status_code == 403
    api.credentials(HTTP_AUTHORIZATION="Bearer incorrect")
    assert api.get(path).status_code == 403
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {service_token}")
    assert api.get(path).status_code == 200
    assert api.post(path, {}).status_code == 405
    assert api.get("/api/patients/").status_code == 401
    settings.INTERNAL_API_TOKEN = ""
    assert api.get(path).status_code == 403


def test_no_token_no_server(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_TOKEN", "")
    with pytest.raises(ValueError, match="INTERNAL_API_TOKEN"):
        server.create_server()


def test_directory_failure_is_redacted(monkeypatch):
    async def fail(resource):
        raise RuntimeError("private detail")

    monkeypatch.setattr(server, "fetch_directory", fail)
    result = json.loads(asyncio.run(server.get_doctors()))
    assert result["success"] is False and "private detail" not in result["message"]


def test_slot_format():
    response = {"success": True, "data": {"slots": [{"start_time": "09:00", "end_time": "09:30"}]}}
    assert "09:00 - 09:30" in format_tool_response("get_available_slots", response)


@pytest.mark.django_db(transaction=True)
def test_synthetic_conversation(live_server, service_token, monkeypatch, capsys):
    """Run the CLI, authenticated SSE, Django HTTP and PostgreSQL with a scripted model."""
    call_command("seed_demo")
    doctor = Doctor.objects.get(speciality="Dermatology")
    monkeypatch.setattr(config, "DJANGO_API_URL", live_server.url + "/api/")
    monkeypatch.setattr(assistant, "conversation_state", {})
    monkeypatch.setattr(config, "DIALOGFLOW_PROJECT_ID", "")
    requests = []
    replies = iter([
        {"content": json.dumps({"intent": "FIND_DOCTOR", "entities": {"specialty": "Dermatology"}})},
        call("find", "get_doctors", {"speciality": "derm"}),
        {"content": "Dr Demo 1"},
        {"content": json.dumps({"intent": "CHECK_AVAILABILITY", "entities": {"date": "tomorrow"}})},
        call("slots", "get_available_slots", {"doctor_id": doctor.pk, "date_query": "tomorrow"}),
        {"content": "Four slots available"},
        {"content": json.dumps({"intent": "BOOK_APPOINTMENT", "entities": {}})},
    ])

    def provider(request):
        requests.append(json.loads(request.content))
        return completion(next(replies))

    monkeypatch.setattr(groq_client, "create_client", lambda: mock_client(provider))
    messages = iter(["Find a dermatologist", "Tomorrow", "Book it", "exit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(messages))

    async def exercise():
        mcp = server.create_server()
        names = {tool.name for tool in await mcp.list_tools()}
        assert assistant.CHAT_TOOLS <= names
        assert not names.intersection({"book_appointment", "search_patients", "get_patient",
                                       "semantic_search_doctors"})
        async with run_server_async(mcp, transport="sse") as url:
            monkeypatch.setattr(config, "MCP_SERVER_URL", url)
            async with httpx.AsyncClient(trust_env=False) as client:
                async with client.stream("GET", url) as response:
                    assert response.status_code == 401
            await assistant.run_chatbot()

    asyncio.run(asyncio.wait_for(exercise(), timeout=40))
    assert assistant.conversation_state["doctor_id"] == doctor.pk
    assert len(assistant.conversation_state["available_slots"]) == 4
    assert "Four slots available" in capsys.readouterr().out
    assert len(requests) == 7
    assert requests[0]["response_format"] == {"type": "json_object"}
    assert "tools" not in requests[0]
    assert "FIND_DOCTOR" in requests[1]["messages"][-1]["content"]
    assert requests[0]["model"] == config.GROQ_MODEL
    assert {t["function"]["name"] for t in requests[1]["tools"]} == assistant.CHAT_TOOLS
    first_result = requests[2]["messages"][-1]
    assert first_result["role"] == "tool" and first_result["tool_call_id"] == "find"
    assert json.loads(first_result["content"])["data"][0]["id"] == doctor.pk
    assert requests[5]["messages"][-1]["tool_call_id"] == "slots"
    assert not BookAppointment.objects.exists()


def call(call_id, name, arguments):
    return {"content": None, "tool_calls": [{
        "type": "function", "id": call_id,
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }]}


def completion(message):
    choice = {
        "index": 0, "finish_reason": "tool_calls" if message.get("tool_calls") else "stop",
        "message": {"role": "assistant", **message},
    }
    return httpx.Response(200, json={
        "id": "mock", "created": 1, "object": "chat.completion", "model": config.GROQ_MODEL,
        "choices": [choice],
    })


def mock_client(handler):
    return groq.AsyncGroq(
        api_key="synthetic", max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


@pytest.mark.parametrize("status, expected", [(401, "GROQ_API_KEY"), (429, "rate limit"), (500, "failed")])
def test_groq_errors(status, expected):
    async def exercise():
        async with mock_client(lambda _: httpx.Response(status, text="private detail")) as client:
            with pytest.raises(groq_client.ChatError, match=expected) as exc:
                await groq_client.complete(client, [], [])
            assert "private detail" not in str(exc.value)
    asyncio.run(exercise())


def test_missing_key(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    with pytest.raises(groq_client.ChatError, match="GROQ_API_KEY"):
        groq_client.create_client()


def test_malformed_or_excessive_calls_are_blocked():
    calls = call("one", "get_doctors", {})["tool_calls"]
    with pytest.raises(groq_client.ChatError, match="limit"):
        groq_client.parse_calls(calls, assistant.CHAT_TOOLS, 0)
    calls[0]["function"]["arguments"] = "{"
    with pytest.raises(groq_client.ChatError, match="arguments"):
        groq_client.parse_calls(calls, assistant.CHAT_TOOLS, 1)


def test_timeout_is_redacted():
    client = AsyncMock()
    client.chat.completions.create.side_effect = TimeoutError("private detail")
    with pytest.raises(groq_client.ChatError, match="timed out"):
        asyncio.run(groq_client.complete(client, [], []))



def test_groq_failure_after_lookup_uses_verified_results(monkeypatch):
    monkeypatch.setattr(assistant, "conversation_state", {})
    responses = iter([
        completion(call("doctor", "get_doctors", {})),
        httpx.Response(429, text="private detail"),
    ])
    result = {"success": True, "data": [
        {"id": 1, "name": "Dr Demo", "speciality": "Dermatology", "location": "Demo Clinic"}
    ]}
    mcp = AsyncMock()
    mcp.call_tool.return_value.content = [AsyncMock(text=json.dumps(result))]
    messages = []
    tools = [{"type": "function", "function": {"name": "get_doctors"}}]

    async def exercise():
        async with mock_client(lambda _: next(responses)) as client:
            return await assistant.respond(
                client, mcp, messages, tools, {"intent": "FIND_DOCTOR", "entities": {}}
            )

    reply = asyncio.run(exercise())
    assert "Dr Demo" in reply and "private detail" not in reply
    assert messages[-2]["tool_call_id"] == "doctor"
    assert messages[-1] == {"role": "assistant", "content": reply}


def test_client_uses_configured_timeout(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "synthetic-key")
    monkeypatch.setattr(config, "AI_REQUEST_TIMEOUT", 7)

    async def exercise():
        async with groq_client.create_client() as client:
            assert client.timeout == 7 and client.max_retries == 0

    asyncio.run(exercise())
