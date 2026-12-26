import asyncio
import json
from unittest.mock import AsyncMock

import fastmcp
import groq
import httpx
import pytest
from django.core.management import call_command
from fastmcp.utilities.tests import run_server_async

from ai_sidecar.tools import doctors as doctor_tools
from ai_sidecar import assistant, config, server
from ai_sidecar.clients.mcp_client import mcp_client
from ai_sidecar.chatbot_utils import format_tool_response
from ai_sidecar.llm import groq_client
from ai_sidecar.retrieval import knowledge
from appointments.models import BookAppointment
from chatbot.models import Conversation
from patients.models import Patient
from rest_framework_simplejwt.tokens import AccessToken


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

    monkeypatch.setattr(doctor_tools, "fetch_directory", fail)
    result = json.loads(asyncio.run(doctor_tools.get_doctors()))
    assert result["success"] is False and "private detail" not in result["message"]


def test_django_timeout_is_redacted(monkeypatch, service_token):
    monkeypatch.setattr(httpx.AsyncClient, "get", AsyncMock(side_effect=httpx.ReadTimeout("private")))
    result = json.loads(asyncio.run(doctor_tools.get_doctors()))
    assert result == {
        "success": False, "data": None, "error_code": "timeout",
        "message": "Django request timed out.",
    }


def test_slot_format():
    response = {"success": True, "data": {"slots": [{"start_time": "09:00", "end_time": "09:30"}]}}
    assert "09:00 - 09:30" in format_tool_response("get_available_slots", response)


@pytest.mark.django_db(transaction=True)
def test_synthetic_conversation(live_server, service_token, monkeypatch, capsys, settings):
    """A real authenticated CLI turn, a sidecar restart, then a confirmed write."""
    monkeypatch.setattr(fastmcp.settings, "stateless_http", True)
    call_command("seed_demo")
    parking = next(key for key, row in knowledge.chunks().items() if "Visitor parking" in row[0])
    monkeypatch.setattr(
        doctor_tools.vector_store, "ranked",
        lambda kind, *args, **kwargs: [(parking, 0.95)] if kind == "handbook" else [],
    )
    user = Patient.objects.first().user
    token = str(AccessToken.for_user(user))
    monkeypatch.setattr(config, "DJANGO_API_URL", live_server.url + "/api/")
    monkeypatch.setattr(config, "DIALOGFLOW_PROJECT_ID", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "synthetic")
    requests = []

    def provider(request):
        requests.append(json.loads(request.content))
        return completion({"content": json.dumps({
            "intent": "FIND_DOCTOR", "entities": {"specialty": "Dermatology"},
        })})

    monkeypatch.setattr(groq_client, "create_client", lambda: mock_client(provider))
    messages = iter(["Find a dermatologist", "Where can I park?", "Tomorrow", "first", "exit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(messages))
    monkeypatch.setattr(assistant, "getpass", lambda prompt: token)

    async def first_session():
        mcp = server.create_server()
        names = {tool.name for tool in await mcp.list_tools()}
        assert {"get_doctors", "get_available_slots", "semantic_search_doctors"} <= names
        assert not names.intersection({"book_appointment", "search_patients", "get_patient",
                                       "build_semantic_index", "build_intent_index"})
        async with run_server_async(mcp, transport="streamable-http") as url:
            settings.MCP_SERVER_URL = url
            async with httpx.AsyncClient(trust_env=False) as client:
                response = await client.post(url, json={})
                assert response.status_code == 401
                denied = await client.post(url.removesuffix("/mcp") + "/internal/chat", json={})
                assert denied.status_code == 401
                invalid = await client.post(
                    url.removesuffix("/mcp") + "/internal/chat",
                    headers={"Authorization": f"Bearer {service_token}"},
                    json={"message": "confirm", "execute": True},
                )
                assert invalid.status_code == 400
            monkeypatch.setattr(config, "MCP_SERVER_URL", url)
            async with mcp_client() as client:
                response = await client.call_tool("get_my_profile", {})
                assert json.loads(response.content[0].text)["error_code"] == "unauthorized"
            async with mcp_client(token) as client:
                profile = await client.call_tool("get_my_profile", {})
                result = json.loads(profile.content[0].text)
                assert result["success"] and result["error_code"] is None
                assert result["data"]["name"] == user.name
                saved = await client.call_tool("save_memory", {"memory_text": "Morning slots"})
                assert json.loads(saved.content[0].text)["success"]
                recalled = await client.call_tool("recall_memory", {"query": "preferred time"})
                assert json.loads(recalled.content[0].text)["data"] == ["Morning slots"]
                missing = await client.call_tool("confirm_appointment", {})
                assert json.loads(missing.content[0].text)["error_code"] == "confirmation_required"
            await assistant.run_chatbot()

    asyncio.run(asyncio.wait_for(first_session(), timeout=40))
    output = capsys.readouterr().out
    assert "Lot B" in output and "visitor-faq.json" in output
    assert "Reply confirm" in output and "Dr Demo 1" in output
    conversation_id = output.split("Conversation ID: ")[1].splitlines()[0]
    assert len(requests) == 1
    assert requests[0]["response_format"] == {"type": "json_object"}
    assert "tools" not in requests[0]
    assert requests[0]["model"] == config.GROQ_MODEL
    assert not BookAppointment.objects.exists()

    # The CLI resumes once before issuing its approval.
    approved = (conversation_id, Conversation.objects.get(pk=conversation_id).version + 1)

    async def second_session():
        async with run_server_async(server.create_server(), transport="streamable-http") as url:
            settings.MCP_SERVER_URL = url
            await assistant.run_chatbot(conversation_id)
            monkeypatch.setattr(config, "MCP_SERVER_URL", url)
            async with mcp_client(token) as client:
                appointments = await client.call_tool("get_my_appointments", {})
                booked = json.loads(appointments.content[0].text)["data"]
                assert len(booked) == 1
            async with mcp_client(token, confirmed_turn=approved) as client:
                replay = await client.call_tool("confirm_appointment", {})
                assert json.loads(replay.content[0].text)["data"]["appointment_id"] == booked[0]["id"]

    messages = iter(["resume", "confirm", "exit"])
    asyncio.run(asyncio.wait_for(second_session(), timeout=40))
    assert BookAppointment.objects.get().patient.user == user
    assert "booked" in capsys.readouterr().out
    assert len(requests) == 1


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
        groq_client.parse_calls(calls, {"get_doctors"}, 0)
    calls[0]["function"]["arguments"] = "{"
    with pytest.raises(groq_client.ChatError, match="arguments"):
        groq_client.parse_calls(calls, {"get_doctors"}, 1)


def test_timeout_is_redacted():
    client = AsyncMock()
    client.chat.completions.create.side_effect = TimeoutError("private detail")
    with pytest.raises(groq_client.ChatError, match="timed out"):
        asyncio.run(groq_client.complete(client, [], []))



def test_groq_function_and_tool_result_contract():
    responses = iter([
        completion(call("doctor", "get_doctors", {})),
        completion({"content": "Dr Demo"}),
    ])

    async def exercise():
        async with mock_client(lambda _: next(responses)) as client:
            reply = await groq_client.complete(client, [], [])
            assert groq_client.parse_calls(reply["tool_calls"], {"get_doctors"}, 1) == [
                ("doctor", "get_doctors", {})
            ]
            messages = [reply, {"role": "tool", "tool_call_id": "doctor", "content": "Dr Demo"}]
            assert (await groq_client.complete(client, messages, []))["content"] == "Dr Demo"

    asyncio.run(exercise())


def test_client_uses_configured_timeout(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "synthetic-key")
    monkeypatch.setattr(config, "AI_REQUEST_TIMEOUT", 7)

    async def exercise():
        async with groq_client.create_client() as client:
            assert client.timeout == 7 and client.max_retries == 0

    asyncio.run(exercise())
