import asyncio
import json
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from django.core.management import call_command
from fastmcp.utilities.tests import run_server_async

from ai_sidecar import assistant, config, server
from ai_sidecar.chatbot_utils import format_tool_response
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
    monkeypatch.setattr(config, "GEMINI_API_KEY", "synthetic-key")
    monkeypatch.setattr(assistant, "conversation_state", {})
    provider = Mock()
    monkeypatch.setattr(assistant.genai, "Client", provider)
    chat = provider.return_value.chats.create.return_value
    chat.send_message.side_effect = [
        SimpleNamespace(function_calls=[SimpleNamespace(name="get_doctors", args={"speciality": "derm"})]),
        SimpleNamespace(function_calls=[], text="Dr Demo 1"),
        SimpleNamespace(function_calls=[SimpleNamespace(
            name="get_available_slots", args={"doctor_id": doctor.pk, "date_query": "tomorrow"},
        )]),
        SimpleNamespace(function_calls=[], text="Four slots available"),
        SimpleNamespace(function_calls=[SimpleNamespace(name="book_appointment", args={})]),
    ]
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
    assert chat.send_message.call_count == 5
    assert not BookAppointment.objects.exists()
