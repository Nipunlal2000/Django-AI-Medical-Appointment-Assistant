from datetime import datetime

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from doctors.models import DoctorAvailabilitySlot

from .models import BookAppointment
from .tasks import queue_notification


def slot_details(slot):
    schedule = slot.doctor_availability
    return {
        "id": slot.pk, "doctor_id": schedule.doctor_id, "doctor_name": schedule.doctor.user.name,
        "date": schedule.date.isoformat(), "start_time": slot.start_time.isoformat(),
        "end_time": slot.end_time.isoformat(),
    }


def is_future(slot):
    start = datetime.combine(slot.doctor_availability.date, slot.start_time)
    return timezone.make_aware(start) > timezone.now()


def lock_slot(doctor_id, slot_id, expected=None):
    try:
        slot = DoctorAvailabilitySlot.objects.select_for_update().select_related(
            "doctor_availability__doctor__user"
        ).get(pk=slot_id)
    except DoctorAvailabilitySlot.DoesNotExist:
        raise ValidationError({"slot": "Slot no longer available."}) from None
    doctor = slot.doctor_availability.doctor
    if doctor.pk != doctor_id:
        raise ValidationError({"doctor": "Slot belongs to a different doctor."})
    if not doctor.is_available or not doctor.user.is_active:
        raise ValidationError({"doctor": "Doctor unavailable."})
    if expected is not None and slot_details(slot) != expected:
        raise ValidationError({"slot": "The schedule has changed."})
    if not is_future(slot) or BookAppointment.objects.filter(slot=slot, cancelled_at=None).exists():
        raise ValidationError({"slot": "Slot no longer available."})
    return slot


@transaction.atomic
def book_appointment(*, actor, doctor, slot, patient=None):
    if not actor.is_active:
        raise PermissionDenied()
    if actor.is_superadmin:
        if patient is None:
            raise ValidationError({"patient": "Select a patient."})
    elif actor.role == "PATIENT" and hasattr(actor, "patient"):
        if patient is not None and patient.pk != actor.patient.pk:
            raise PermissionDenied("You may only book for yourself.")
        patient = actor.patient
    else:
        raise PermissionDenied("Patient account required.")
    if not patient.user.is_active:
        raise ValidationError({"patient": "Inactive account."})
    return create_booking(patient, doctor.pk, slot.pk)


@transaction.atomic
def create_booking(patient, doctor_id, slot_id, expected=None):
    slot = lock_slot(doctor_id, slot_id, expected)
    appointment = BookAppointment.objects.create(patient=patient, doctor_id=doctor_id, slot=slot)
    queue_notification(appointment, "booked")
    return appointment


def appointment_details(appointment):
    return {
        "id": appointment.pk, "slot": slot_details(appointment.slot),
        "version": appointment.updated_at.isoformat(),
    }


@transaction.atomic
def execute_confirmed(*, actor, action, original=None, target=None):
    """Execute only the server-held snapshot for the authenticated patient."""
    if actor.role != "PATIENT" or not hasattr(actor, "patient") or not actor.is_active:
        raise PermissionDenied("Patient account required.")
    if action == "book":
        return create_booking(actor.patient, target["doctor_id"], target["id"], target)
    if action not in {"cancel", "reschedule"} or not original:
        raise ValidationError("Invalid appointment action.")
    current = BookAppointment.objects.select_for_update().select_related(
        "slot__doctor_availability__doctor__user"
    ).filter(pk=original["id"], patient__user=actor, cancelled_at=None).first()
    if not current or appointment_details(current) != original or not is_future(current.slot):
        raise ValidationError("Appointment changed or unavailable.")
    if action == "cancel":
        current.cancelled_at = timezone.now()
        current.save(update_fields=["cancelled_at", "updated_at"])
    else:
        current.slot = lock_slot(current.doctor_id, target["id"], target)
        current.save(update_fields=["slot", "updated_at"])
    queue_notification(current, "cancelled" if action == "cancel" else "rescheduled")
    return current


def patient_context(user):
    if user.role != "PATIENT" or not hasattr(user, "patient"):
        return {"patient": False, "appointments": []}
    upcoming = BookAppointment.objects.filter(
        patient__user=user, cancelled_at=None,
        slot__doctor_availability__date__gte=timezone.localdate(),
    ).select_related("slot__doctor_availability__doctor__user").order_by(
        "slot__doctor_availability__date", "slot__start_time"
    )
    return {
        "patient": True,
        "appointments": [appointment_details(row) for row in upcoming if is_future(row.slot)],
    }
