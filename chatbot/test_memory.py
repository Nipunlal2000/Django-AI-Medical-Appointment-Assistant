from unittest.mock import Mock

import pytest

from ai_sidecar.retrieval import knowledge
from . import services
from .models import AppointmentPreference, ConversationTurn

pytestmark = pytest.mark.django_db


def test_preferences_across_conversations_and_private_history(api, patient, django_user_model, monkeypatch):
    api.force_authenticate(patient.user)
    provider = Mock()
    monkeypatch.setattr(services, "call_sidecar", provider)

    def send(message):
        response = api.post("/api/chat/", {"message": message})
        assert response.status_code == 200
        return response.data

    first = send("Remember that I prefer afternoon appointments")
    assert "afternoon" in send("show my preferences")["reply"]
    assert api.get("/api/preferences/").data["data"] == {"period": "afternoon"}
    assert "only" in send("remember my diabetes and private address")["reply"]
    assert not ConversationTurn.objects.filter(request__icontains="diabetes").exists()
    assert AppointmentPreference.objects.get().period == "afternoon"
    history = f"/api/chat/{first['conversation_id']}/history/"
    turns = api.get(history).data["data"]
    assert len(turns) == 1 and turns[0]["reply"] == first["reply"]
    other = django_user_model.objects.create_user("second@example.invalid", name="Other")
    api.force_authenticate(other)
    assert api.get(history).status_code == 404
    assert "No time preference" in send("my preferences")["reply"]
    assert api.post("/api/preferences/", {"period": "morning", "owner": patient.user.pk}).status_code == 400
    assert api.post("/api/preferences/", {"period": "asthma"}).status_code == 400
    assert api.post("/api/preferences/", {"period": "morning"}).status_code == 200
    api.force_authenticate(patient.user)
    assert "cleared" in send("forget my preferences")["reply"]
    assert AppointmentPreference.objects.get().owner == other
    api.force_authenticate(None)
    assert api.get(history).status_code == api.get("/api/preferences/").status_code == 401
    provider.assert_not_called()


def test_verified_citation_and_rejected_substitution(api, patient, monkeypatch):
    api.force_authenticate(patient.user)
    ref = next(k for k, row in knowledge.chunks().items() if "Visiting hours" in row[0])
    result = {"reply": "Fabricated answer", "checkpoint": {"step": "idle"}, "source_id": ref}
    monkeypatch.setattr(services, "call_sidecar", lambda _: result.copy())
    response = api.post("/api/chat/", {"message": "What are visiting hours?"})
    assert response.status_code == 200
    assert "visitor-faq.json" in response.data["reply"] and "16:00" in response.data["reply"]
    assert "Fabricated" not in ConversationTurn.objects.get().reply
    assert api.post("/api/chat/", {"message": "Where can I park?"}).status_code == 503
    result["source_id"] = "forged"
    assert api.post("/api/chat/", {"message": "What are visiting hours?"}).status_code == 503
    assert ConversationTurn.objects.count() == 1


def test_doctor_cannot_read_patient_preferences(api, doctor):
    api.force_authenticate(doctor.user)
    assert api.get("/api/preferences/").status_code == 403
    assert api.post("/api/preferences/", {"period": "morning"}).status_code == 403
