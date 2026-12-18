from datetime import time, timedelta

import pytest
from django.utils import timezone

from doctors.models import DoctorAvailability, DoctorAvailabilitySlot

from .models import BookAppointment

pytestmark = pytest.mark.django_db
URL = "/api/book-appointments/"


@pytest.fixture
def slot(doctor):
    schedule = DoctorAvailability.objects.create(
        doctor=doctor, date=timezone.localdate() + timedelta(days=1),
        start_time=time(10), end_time=time(11), slot_duration=30,
    )
    return DoctorAvailabilitySlot.objects.create(
        doctor_availability=schedule, start_time=time(10), end_time=time(10, 30)
    )


def test_booking_is_scoped_and_removes_slot(api, patient, doctor, slot, django_user_model):
    other = django_user_model.objects.create_user("two@example.invalid", name="Two")
    data = {"doctor": doctor.pk, "slot": slot.pk}
    assert api.get(URL).status_code == api.post(URL, data).status_code == 401
    api.force_authenticate(doctor.user)
    assert api.post(URL, data).status_code == 403
    api.force_authenticate(patient.user)
    assert api.post(URL, {**data, "patient": other.patient.pk}).status_code == 403
    result = api.post(URL, data)
    assert result.status_code == 201 and result.data["data"]["patient"] == patient.pk
    assert api.get("/api/availability-slots/").data["data"] == []
    assert api.post(URL, data).status_code == 400
    api.force_authenticate(other)
    assert api.get(URL).data["data"] == []
    api.force_authenticate(doctor.user)
    assert api.get(URL).data["data"][0]["patient"] == patient.pk
    assert api.get("/api/patients/").data["data"][0]["id"] == patient.pk
    assert BookAppointment.objects.count() == 1


def test_booking_validation(api, admin_user, doctor, patient, slot, django_user_model):
    other = django_user_model.objects.create_user(
        "other@example.invalid", name="Other", role="DOCTOR",
        profile={"speciality": "Medicine", "location": "Clinic"},
    )
    api.force_authenticate(admin_user)
    data = {"doctor": doctor.pk, "slot": slot.pk}
    assert api.post(URL, data).status_code == 400
    data["patient"] = patient.pk
    assert api.post(URL, {**data, "doctor": other.doctor.pk}).status_code == 400
    doctor.is_available = False
    doctor.save()
    assert api.post(URL, data).status_code == 400
    doctor.is_available = True
    doctor.save()
    schedule = slot.doctor_availability
    schedule.date = timezone.localdate() - timedelta(days=1)
    schedule.save()
    assert api.post(URL, data).status_code == 400
    assert not BookAppointment.objects.exists()
