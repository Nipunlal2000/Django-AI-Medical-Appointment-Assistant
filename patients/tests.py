import pytest

from .models import Patient

pytestmark = pytest.mark.django_db


def test_profile_creation_and_privacy(api, admin_user, doctor, patient):
    url = "/api/patients/"
    data = {"name": "New", "doctor": doctor.pk, "email": "new@example.invalid",
            "role": "SUPERADMIN", "is_staff": True}
    assert api.get(url).status_code == 401
    api.force_authenticate(patient.user)
    assert api.post(url, data).status_code == 403
    api.force_authenticate(admin_user)
    response = api.post(url, data)
    assert response.status_code == 201
    profile = Patient.objects.get(pk=response.data["data"]["id"])
    assert profile.user.role == "PATIENT" and not profile.user.is_staff
    assert api.post(url, data).status_code == 400
    api.force_authenticate(doctor.user)
    assert api.get(url).data["data"] == []
    api.force_authenticate(patient.user)
    assert [p["id"] for p in api.get(url).data["data"]] == [patient.pk]
