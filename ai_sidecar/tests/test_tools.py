import asyncio
import json
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from ai_sidecar import config
from ai_sidecar.clients import django_client
from ai_sidecar.tools import appointments, doctors


@pytest.mark.parametrize("resource,payload", [
    ("patients/", None),
    ("internal/doctors/", None),
    ("preferences/", {"period": "morning", "owner": 1}),
    ("book-appointments/confirm/", {"message": "yes", "patient": 1}),
    ("chat/", {"message": "book"}),
])
def test_patient_client_rejects_unapproved_routes(monkeypatch, resource, payload):
    request = AsyncMock()
    monkeypatch.setattr(django_client, "_request", request)
    with pytest.raises(ValueError):
        asyncio.run(django_client.patient_request(resource, payload))
    request.assert_not_awaited()


@pytest.mark.parametrize("bad_field,value", [
    ("conversation_id", str(uuid4())), ("version", 3), ("step", "idle"),
    ("confirmation", "pending"), ("appointment_id", True), ("appointment_id", -1),
])
def test_approval_rejects_mismatched_receipt(monkeypatch, bad_field, value):
    conversation = str(uuid4())
    monkeypatch.setattr(appointments, "get_http_headers", lambda: {"x-confirmed-turn": f"{conversation}:3"})
    receipt = {"conversation_id": conversation, "version": 4, "step": "complete",
               "confirmation": "confirmed", "appointment_id": 10}
    receipt[bad_field] = value
    request = AsyncMock(return_value=receipt)
    monkeypatch.setattr(appointments, "patient_request", request)
    result = json.loads(asyncio.run(appointments.confirm_appointment()))
    assert result["error_code"] == "invalid_result" and result["data"] is None
    request.assert_awaited_once_with("book-appointments/confirm/", {
        "conversation_id": conversation, "version": "3", "message": "confirm",
    })


def test_disabled_tools_never_reach_directory(monkeypatch):
    directory = AsyncMock()
    monkeypatch.setattr(config, "MAX_TOOL_CALLS", 0)
    monkeypatch.setattr(doctors, "fetch_directory", directory)
    assert json.loads(asyncio.run(doctors.get_doctors()))["error_code"] == "limit"
    directory.assert_not_awaited()
