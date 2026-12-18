from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from .models import Doctor, DoctorAvailability, DoctorAvailabilitySlot

pytestmark = pytest.mark.django_db


def test_create_doctor(api, admin_user, patient):
    url = "/api/doctors/"
    data = dict(name="Demo", speciality="Medicine", location="Clinic", email="dr@example.invalid")
    assert api.post(url, data).status_code == 401
    api.force_authenticate(patient.user)
    assert api.post(url, data).status_code == 403
    api.force_authenticate(admin_user)
    assert api.post(url, data).status_code == 201
    api.force_authenticate(None)
    result = api.get(url).data["data"][0]
    assert result["name"] == "Demo" and "email" not in result and "user" not in result
    assert Doctor.objects.get().user.role == "DOCTOR"


def test_schedule_validation_and_nested_slots(api, doctor, django_user_model):
    url = "/api/availability/"
    data = dict(doctor=doctor.pk, date=timezone.localdate() + timedelta(days=1),
                start_time="09:00", end_time="10:00", slot_duration=30)
    other = django_user_model.objects.create_user(
        "other@example.invalid", name="Other", role="DOCTOR",
        profile={"speciality": "Cardiology", "location": "Demo"},
    )
    api.force_authenticate(other)
    assert api.post(url, data).status_code == 403
    api.force_authenticate(doctor.user)
    for override in ({"slot_duration": 0}, {"end_time": "08:00"}, {"slot_duration": 45}):
        assert api.post(url, {**data, **override}).status_code == 400
    response = api.post(url, data)
    assert response.status_code == 201
    assert api.post(url, data).status_code == 400
    assert len(api.get(url).data["data"]) == 1
    url = "/api/availability-slots/"
    slots = api.get(url).data["data"]
    assert len(slots) == 2 and slots[0]["doctor_name"] == doctor.user.name
    schedule_id = slots[0]["doctor_availability"]["id"]
    slot_data = dict(doctor_availability=schedule_id, start_time="09:00", end_time="09:30")
    assert api.post(url, slot_data).status_code == 400
    DoctorAvailabilitySlot.objects.filter(start_time="09:00").delete()
    assert api.post(url, slot_data).status_code == 201


def test_seed_is_repeatable():
    call_command("seed_demo")
    call_command("seed_demo")
    assert Doctor.objects.count() == DoctorAvailability.objects.count() == 3
    assert DoctorAvailabilitySlot.objects.count() == 12
