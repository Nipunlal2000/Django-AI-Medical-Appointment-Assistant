from datetime import timedelta

import pytest
from django.utils import timezone

from doctors.models import DoctorAvailability
from doctors.serializers import DoctorAvailabilitySerializer

from .models import BookAppointment, BookingReceipt
from .services import appointment_details, execute_confirmed

pytestmark = pytest.mark.django_db
URL = "/api/book-appointments/"


def test_replayed_booking_cannot_reopen_cancelled_slot(api, doctor, patient, django_user_model):
    schedule = DoctorAvailabilitySerializer(data={
        "doctor": doctor.pk, "date": timezone.localdate() + timedelta(days=1),
        "start_time": "11:00", "end_time": "11:30", "slot_duration": 30,
    }, context={"actor": doctor.user})
    schedule.is_valid(raise_exception=True)
    slot = schedule.save().doctoravailabilityslot_set.get()
    data = {"doctor": doctor.pk, "slot": slot.pk}
    key = {"HTTP_IDEMPOTENCY_KEY": "shared-by-two-accounts"}
    api.force_authenticate(patient.user)
    original = api.post(URL, data, **key)
    assert original.status_code == 201
    execute_confirmed(actor=patient.user, action="cancel", original=appointment_details(BookAppointment.objects.get()))
    other = django_user_model.objects.create_user("other@example.invalid", name="Other")
    api.force_authenticate(other)
    replacement = api.post(URL, data, **key)
    assert replacement.status_code == 201
    assert replacement.data["data"]["id"] != original.data["data"]["id"]
    api.force_authenticate(patient.user)
    assert api.post(URL, data, **key).data == original.data
    assert BookAppointment.objects.get(cancelled_at=None).patient == other.patient
    assert BookingReceipt.objects.count() == BookAppointment.objects.count() == 2


@pytest.mark.parametrize("key", ["", "invalid key", "x" * 129])
def test_invalid_key_does_not_create_receipt(api, patient, doctor, key):
    schedule = DoctorAvailability.objects.create(
        doctor=doctor, date=timezone.localdate() + timedelta(days=1),
        start_time="09:00", end_time="09:30", slot_duration=30,
    )
    slot = schedule.doctoravailabilityslot_set.create(start_time="09:00", end_time="09:30")
    api.force_authenticate(patient.user)
    response = api.post(URL, {"doctor": doctor.pk, "slot": slot.pk}, HTTP_IDEMPOTENCY_KEY=key)
    assert response.status_code == 400
    assert not BookingReceipt.objects.exists() and not BookAppointment.objects.exists()
