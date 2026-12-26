from concurrent.futures import ThreadPoolExecutor
from datetime import time, timedelta
from threading import Barrier
from unittest.mock import Mock

import pytest
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from doctors.models import DoctorAvailability, DoctorAvailabilitySlot

from .models import AppointmentNotification, BookAppointment, BookingReceipt
from .tasks import retry_pending_notifications, send_appointment_email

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


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("same_actor", [False, True])
def test_concurrent_booking(patient, doctor, slot, django_user_model, same_actor):
    other = django_user_model.objects.create_user("two@example.invalid", name="Two")
    barrier = Barrier(2)

    def reserve(user):
        try:
            client = APIClient()
            client.force_authenticate(user)
            barrier.wait(timeout=10)
            response = client.post(URL, {"doctor": doctor.pk, "slot": slot.pk},
                                   HTTP_IDEMPOTENCY_KEY="same-key")
            return response.status_code, response.data
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reserve, [patient.user, patient.user if same_actor else other]))
    assert sorted(status for status, _ in results) == ([201, 201] if same_actor else [201, 400])
    if same_actor:
        assert results[0] == results[1]
    assert BookAppointment.objects.count() == BookingReceipt.objects.count() == 1
    assert not AppointmentNotification.objects.exists()


def test_receipt_and_email(api, patient, doctor, slot, settings, monkeypatch,
                           django_capture_on_commit_callbacks, mailoutbox):
    settings.EMAIL_NOTIFICATIONS_ENABLED = True
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    dispatch = Mock()
    monkeypatch.setattr(send_appointment_email, "delay", dispatch)
    api.force_authenticate(patient.user)
    data = {"doctor": doctor.pk, "slot": slot.pk}
    headers = {"HTTP_IDEMPOTENCY_KEY": "booking-1"}
    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            assert api.post(URL, data, **headers).status_code == 201
            transaction.set_rollback(True)
        assert not BookingReceipt.objects.exists()
        assert not AppointmentNotification.objects.exists()
        booked = api.post(URL, data, **headers)
        assert booked.status_code == 201
        assert api.post(URL, data, **headers).data == booked.data
        second = DoctorAvailabilitySlot.objects.create(
            doctor_availability=slot.doctor_availability, start_time=time(10, 30), end_time=time(11)
        )
        assert api.post(URL, {**data, "slot": second.pk}, **headers).status_code == 409
        dispatch.assert_not_called()
    notice = AppointmentNotification.objects.get()
    dispatch.assert_called_once_with(notice.pk)
    settings.EMAIL_NOTIFICATIONS_ENABLED = False
    send_appointment_email(notice.pk)
    assert not mailoutbox
    settings.EMAIL_NOTIFICATIONS_ENABLED = True
    send_appointment_email(notice.pk)
    send_appointment_email(notice.pk)
    assert len(mailoutbox) == 1 and mailoutbox[0].to == [patient.user.email]
    notice.refresh_from_db()
    assert notice.sent_at
    retry_pending_notifications()
    dispatch.assert_called_once_with(notice.pk)


def test_broker_outage_keeps_booking(api, patient, doctor, slot, settings, monkeypatch,
                                     django_capture_on_commit_callbacks):
    settings.EMAIL_NOTIFICATIONS_ENABLED = True
    dispatch = Mock(side_effect=OSError())
    monkeypatch.setattr(send_appointment_email, "delay", dispatch)
    api.force_authenticate(patient.user)
    with django_capture_on_commit_callbacks(execute=True):
        response = api.post(URL, {"doctor": doctor.pk, "slot": slot.pk})
    assert response.status_code == 201
    pending = AppointmentNotification.objects.get(sent_at=None)
    assert pending.appointment_id == BookAppointment.objects.get().pk
    dispatch.side_effect = None
    dispatch.reset_mock()
    retry_pending_notifications()
    dispatch.assert_called_once_with(pending.pk)
