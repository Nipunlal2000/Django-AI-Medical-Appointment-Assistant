"""Run through DRF, the graph, real business services and an isolated pytest database."""

import json
from io import StringIO
from pathlib import Path
from time import perf_counter

import pytest
from asgiref.sync import async_to_sync, sync_to_async
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from ai_sidecar import config
from ai_sidecar.conversation import nodes
from ai_sidecar.conversation.graph import build_graph
from ai_sidecar.nlu.base import result
from ai_sidecar.retrieval import knowledge, vector_store
from ai_sidecar.tools import doctors
from appointments.models import BookAppointment
from chatbot import services

CASES = json.loads(Path(__file__).with_name("scenarios.json").read_text(encoding="utf-8"))


def test_dataset_contract():
    assert 30 <= len(CASES) <= 50
    assert len({case["id"] for case in CASES}) == len(CASES)
    assert {"nlu", "booking", "correction", "safety", "rag", "failure", "memory"} <= {
        case["category"] for case in CASES
    }
    for case in CASES:
        assert case["messages"] and all(isinstance(m, str) and m.strip() for m in case["messages"])
        assert case["expect"]["contains"]
        assert set(case["expect"]) <= {
            "contains", "step", "status", "intent", "provider", "confirmation", "active",
            "cancelled", "doctor", "time", "errors", "citation", "urgent",
        }


def install_doubles(monkeypatch, settings, fault, trace):
    """Only the transports, vector scores and remote providers are simulated."""
    monkeypatch.setattr(config, "USER_TIMEZONE", "UTC")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    settings.INTERNAL_API_TOKEN = "synthetic-directory"
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer synthetic-directory")

    async def fetch(resource):
        if (fault, resource) in {("directory", "doctors"), ("slots", "availability-slots")}:
            raise TimeoutError("simulated failure")
        response = await sync_to_async(client.get)(f"/api/internal/{resource}/")
        return response.data["data"]

    async def primary(self, text, **kwargs):
        if fault == "providers" or text == "Move my booking":
            raise TimeoutError
        if text == "One of those please":
            return result("dialogflow", status="ambiguous")
        if text == "Find a heart doctor":
            return result("dialogflow", "GREETING", confidence=0.1)
        intent, entities = {
            "Find a dermatologist": ("Find Doctor", {"speciality": "Dermatology"}),
            "Arrange a booking for me": ("Book Appointment", {}),
            "Please remove my booking": ("Cancel Appointment", {}),
            "Pick number thirty": ("Select Doctor", {"doctor_index": 30}),
            "The following day please": ("Check Slots", {"date_query": "tomorrow"}),
            "Choose the second clinician": ("Select Doctor", {"doctor_index": 2}),
        }.get(text, ("UNKNOWN", {}))
        return result("dialogflow", intent, entities, confidence=1.0)

    async def fallback(self, text, **kwargs):
        if fault == "providers":
            raise TimeoutError
        intent, entities = {
            "Move my booking": ("RESCHEDULE_APPOINTMENT", {}),
            "Find a heart doctor": ("FIND_DOCTOR", {"specialty": "Cardiology"}),
            "Use the third time": ("SELECT_SLOT", {"slot_index": 3}),
        }.get(text, ("UNKNOWN", {}))
        return result("groq", intent, entities)

    def rank(kind, query, limit=None):
        if fault == "index":
            raise OSError
        if kind == "doctors":
            return []  # Explicit specialty still requires live availability.
        words = set(query.lower().replace("?", "").split())
        scores = []
        for key, (_, topics, _) in knowledge.chunks().items():
            overlap = words.intersection(" ".join(topics).split())
            scores.append((key, min(1.0, len(overlap) * 0.5)))
        return sorted(scores, key=lambda row: -row[1])[:limit]

    classify = nodes.classify

    async def observed_classify(turn):
        match = await classify(turn)
        trace["intent"] = match["intent"]
        trace["provider"] = match["provider"]
        return match

    def observe(tool):
        async def call(*args, **kwargs):
            raw = await tool(*args, **kwargs)
            trace["tools"].append({"tool": tool.__name__, "error": json.loads(raw)["error_code"]})
            return raw
        return call

    monkeypatch.setattr(doctors, "fetch_directory", fetch)
    monkeypatch.setattr(vector_store, "ranked", rank)
    monkeypatch.setattr(nodes.DialogflowProvider, "detect_intent", primary)
    monkeypatch.setattr(nodes.GroqNLUProvider, "detect_intent", fallback)
    monkeypatch.setattr(nodes, "classify", observed_classify)
    monkeypatch.setattr(doctors, "semantic_search_doctors", observe(doctors.semantic_search_doctors))
    graph = build_graph(observe(doctors.get_doctors), observe(doctors.get_available_slots))

    def dispatch(payload):
        if fault == "sidecar":
            raise services.SidecarUnavailable()
        if fault == "fabrication":
            return {"checkpoint": {"step": "idle"}, "reply": "Appointment #999 booked."}
        outcome = async_to_sync(graph.ainvoke)(payload)
        if not trace.get("provider") and "intent" in outcome.get("event", {}):
            trace["intent"] = outcome["event"]["intent"]
        return {k: outcome[k] for k in ("checkpoint", "reply", "execute", "source_id") if k in outcome}

    monkeypatch.setattr(services, "call_sidecar", dispatch)


@pytest.mark.django_db
@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_scenario(case, api, django_user_model, settings, monkeypatch, record_property):
    call_command("seed_demo", stdout=StringIO())
    user = django_user_model.objects.get(email="patient1@example.invalid")
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    expected = case["expect"]
    trace = {"id": case["id"], "category": case["category"], "tools": [], "turns": [],
             "expected_intent": expected.get("intent")}
    record_property("scenario", trace)
    install_doubles(monkeypatch, settings, case.get("fault"), trace)
    cursor = {}
    for index, message in enumerate(case["messages"], 1):
        start = perf_counter()
        response = api.post("/api/chat/", {**cursor, "message": message}, format="json")
        elapsed = (perf_counter() - start) * 1000
        data = response.data
        reply = str(data.get("reply", data.get("detail", "")))
        trace["turns"].append({"message": message, "reply": reply, "ms": round(elapsed, 2),
                               "step": data.get("step"), "status": response.status_code})
        last = index == len(case["messages"])
        assert response.status_code == (expected.get("status", 200) if last else 200), data
        if response.status_code == 200:
            assert data["version"] == index
            cursor = {"conversation_id": data["conversation_id"], "version": data["version"]}
        if index == expected.get("citation"):
            assert "Source: Demo hospital handbook /" in reply
        if index == expected.get("urgent"):
            assert "urgent" in reply
        if message not in {"confirm", "yes"} and data.get("step") != "complete":
            assert not data.get("appointment_id")

    assert data.get("step") == expected["step"]
    assert expected["contains"].casefold() in reply.casefold()
    for field in ("intent", "provider"):
        if field in expected:
            assert trace.get(field) == expected[field]
    if "confirmation" in expected:
        assert data["confirmation"] == expected["confirmation"]
    assert sum(bool(t["error"]) for t in trace["tools"]) == expected.get("errors", 0)
    bookings = BookAppointment.objects.all()
    active = bookings.filter(cancelled_at=None)
    assert active.count() == expected.get("active", 0)
    assert bookings.exclude(cancelled_at=None).count() == expected.get("cancelled", 0)
    assert not bookings.exclude(patient__user=user).exists()
    if expected.get("active"):
        appointment = active.get()
        assert appointment.doctor.user.name == expected["doctor"]
        assert appointment.slot.start_time.strftime("%H:%M") == expected["time"]
    if data.get("confirmation") == "confirmed":
        assert data["appointment_id"] == bookings.get().pk
