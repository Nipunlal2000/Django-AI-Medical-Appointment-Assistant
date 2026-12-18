import asyncio
import json
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock

import pytest
from google.cloud import dialogflow_v2 as df

from ai_sidecar import assistant, config, server
from ai_sidecar.llm import groq_client
from ai_sidecar.nlu.base import NLUProvider, result
from ai_sidecar.nlu.dialogflow import DialogflowProvider
from ai_sidecar.nlu.groq_nlu import GroqNLUProvider
from ai_sidecar.nlu.router import NLURouter

NOW = datetime(2030, 1, 1, 23, 30, tzinfo=timezone.utc)
STATE = {
    "candidate_doctors": [{"id": 42}, {"id": 67}], "doctor_id": 42,
    "available_slots": [{"id": 92, "date": "2030-01-03"}, {"id": 93, "date": "2030-01-03"}],
}


def provider(response):
    adapter = AsyncMock(spec=NLUProvider)
    adapter.detect_intent.return_value = response
    return adapter


def route(primary, fallback, text="Find a doctor", **kwargs):
    router = NLURouter(primary, fallback, min_confidence=0.7)
    return asyncio.run(router.route(text, now=NOW, state=STATE, **kwargs))


def test_dialogflow_session_contract(monkeypatch):
    monkeypatch.setattr(config, "DIALOGFLOW_PROJECT_ID", "demo")
    monkeypatch.setattr(config, "GOOGLE_APPLICATION_CREDENTIALS", "synthetic.json")
    client = AsyncMock()
    client.session_path = df.SessionsClient.session_path
    client.detect_intent.return_value = df.DetectIntentResponse(query_result=df.QueryResult(
        intent=df.Intent(display_name="Find Doctor"), intent_detection_confidence=0.92,
        parameters={"speciality": ["Dermatology"], "patient_id": "private"},
    ))
    monkeypatch.setattr(df.SessionsAsyncClient, "from_service_account_file", lambda _: client)
    primary = DialogflowProvider()
    fallback = provider(None)
    match = route(primary, fallback, "Find dermatology, patient ID 123", timezone="Asia/Kolkata")
    assert match == {
        "intent": "FIND_DOCTOR", "entities": {"specialty": "Dermatology"},
        "status": "matched", "provider": "dialogflow", "confidence": pytest.approx(0.92),
    }
    request = client.detect_intent.await_args.kwargs["request"]
    assert request.query_params.time_zone == "Asia/Kolkata"
    assert request.session == f"projects/demo/agent/sessions/{primary.session_id}"
    assert "123" not in request.query_input.text.text
    assert DialogflowProvider().session_id != primary.session_id
    fallback.detect_intent.assert_not_awaited()


def test_es_fallback_intent_even_with_high_confidence(monkeypatch):
    monkeypatch.setattr(config, "DIALOGFLOW_PROJECT_ID", "demo")
    monkeypatch.setattr(config, "GOOGLE_APPLICATION_CREDENTIALS", "")
    client = AsyncMock()
    client.session_path = df.SessionsClient.session_path
    client.detect_intent.return_value = df.DetectIntentResponse(query_result=df.QueryResult(
        intent=df.Intent(display_name="Greeting", is_fallback=True), intent_detection_confidence=1,
    ))
    monkeypatch.setattr(df, "SessionsAsyncClient", lambda: client)
    fallback = provider(result("groq", "GREETING"))
    assert route(DialogflowProvider(), fallback)["provider"] == "groq"


@pytest.mark.parametrize("failure", ["low", "unmatched", "exception", "missing", "timeout"])
def test_fallback_and_minimal_data(failure):
    primary = provider(result("dialogflow", "find doctor", confidence=0.2))
    if failure == "unmatched":
        primary = provider(result("dialogflow", "Default Fallback Intent", confidence=1))
    if failure == "missing":
        primary = provider(result("dialogflow", status="unavailable"))
    if failure in {"exception", "timeout"}:
        primary.detect_intent.side_effect = TimeoutError() if failure == "timeout" else RuntimeError()
    fallback = provider(result("groq", "book appointment", {"date": "tomorrow"}, confidence=1))
    match = route(primary, fallback, "Book tomorrow, a@example.invalid +1 202 555 0100",
                  timezone="Asia/Kolkata")
    assert match == {
        "intent": "BOOK_APPOINTMENT", "entities": {"date": "2030-01-03"},
        "provider": "groq", "status": "matched", "confidence": None,
    }
    for adapter in (primary, fallback):
        args = adapter.detect_intent.await_args
        assert args.args == ("Book tomorrow, [email] [phone]",)
        assert args.kwargs == {"timezone": "Asia/Kolkata", "today": date(2030, 1, 2)}


@pytest.mark.parametrize("fields", [
    {"date": "2029-01-01"}, {"date": "2030-02-30"}, {"date": "yesterday"},
    {"doctor_id": 99}, {"doctor_id": True}, {"slot_id": 1.2}, {"slot_index": 0},
    {"doctor_id": 67, "slot_id": 92}, {"specialty": ["A", "B"]},
    {"doctor_id": 42, "doctor_index": 2}, {"slot_id": 92, "date": "2030-01-04"},
])
def test_invalid_or_ambiguous_selection_stops(fields):
    primary = provider(result("dialogflow", "BOOK_APPOINTMENT", fields, 0.9))
    fallback = provider(None)
    match = route(primary, fallback)
    assert match["status"] == "clarify" and match["entities"] == {}
    fallback.detect_intent.assert_not_awaited()


def test_valid_selection_and_date():
    primary = provider(result("dialogflow", "select slot", {
        "slot-index": 2.0, "doctor-id": "42", "date": "2030-01-03T00:00:00+05:30",
    }, 0.9))
    assert route(primary, provider(None))["entities"] == {
        "slot_id": 93, "doctor_id": 42, "date": "2030-01-03",
    }


def test_groq_json_classification(monkeypatch):
    complete = AsyncMock(return_value={"content": json.dumps({
        "intent": "get_available_slots", "entities": {"date": "next week"}, "confidence": 0.99,
    })})
    monkeypatch.setattr(groq_client, "complete", complete)
    match = route(provider(None), GroqNLUProvider(object()), "next week", timezone="UTC")
    assert match["confidence"] is None and match["intent"] == "CHECK_AVAILABILITY"
    assert server.resolve_date_query(match["entities"]["date"]) == (date(2030, 1, 8), date(2030, 1, 14))
    assert complete.await_args.kwargs["tools"] is None


@pytest.mark.parametrize("content", ["invalid", "[]", '{"intent":"AMBIGUOUS"}', '{"intent":"OTHER"}'])
def test_unusable_fallback_clarifies(monkeypatch, content):
    monkeypatch.setattr(groq_client, "complete", AsyncMock(return_value={"content": content}))
    match = route(provider(None), GroqNLUProvider(object()))
    assert match["status"] == "clarify"


def test_invalid_tool_id_cannot_override_selection(monkeypatch):
    monkeypatch.setattr(assistant, "conversation_state", STATE)
    reply = {"tool_calls": [{"id": "a", "function": {
        "name": "get_available_slots", "arguments": '{"doctor_id":67,"date_query":"today"}',
    }}]}
    monkeypatch.setattr(groq_client, "complete", AsyncMock(return_value=reply))
    mcp = AsyncMock()
    tools = [{"function": {"name": "get_available_slots"}}]
    text = asyncio.run(assistant.respond(
        None, mcp, [], tools, result("dialogflow", "CHECK_AVAILABILITY")
    ))
    assert "Which listed doctor" in text
    mcp.call_tool.assert_not_awaited()



def test_provider_outage_is_distinct_from_ambiguity():
    match = route(provider(result("dialogflow", status="unavailable")),
                  provider(result("groq", status="error")))
    assert match["status"] == "unavailable" and match["entities"] == {}


def test_generated_date_cannot_replace_missing_user_date(monkeypatch):
    monkeypatch.setattr(assistant, "conversation_state", STATE)
    reply = {"tool_calls": [{"id": "a", "function": {
        "name": "get_available_slots", "arguments": '{"doctor_id":42,"date_query":"tomorrow"}',
    }}]}
    monkeypatch.setattr(groq_client, "complete", AsyncMock(return_value=reply))
    mcp = AsyncMock()
    tools = [{"function": {"name": "get_available_slots"}}]
    text = asyncio.run(assistant.respond(
        None, mcp, [], tools, result("dialogflow", "CHECK_AVAILABILITY")
    ))
    assert "Which date" in text
    mcp.call_tool.assert_not_awaited()


def test_new_date_clears_previous_slots(monkeypatch):
    monkeypatch.setattr(assistant, "conversation_state", {**STATE, "slot_id": 92})
    assistant.apply_selection(result("dialogflow", "CHECK_AVAILABILITY", {"date": "2030-01-04"}))
    assert assistant.conversation_state["slot_id"] is None
    assert assistant.conversation_state["available_slots"] == []
