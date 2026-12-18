from datetime import datetime

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from doctors.models import DoctorAvailabilitySlot

from .models import BookAppointment


@transaction.atomic
def book_appointment(*, actor, doctor, slot, patient=None):
    if actor.is_superadmin:
        if patient is None:
            raise ValidationError({"patient": "Select a patient."})
    elif actor.role == "PATIENT" and hasattr(actor, "patient"):
        if patient is not None and patient.pk != actor.patient.pk:
            raise PermissionDenied("You may only book for yourself.")
        patient = actor.patient
    else:
        raise PermissionDenied("Patient account required.")

    slot = DoctorAvailabilitySlot.objects.select_for_update().select_related(
        "doctor_availability__doctor__user"
    ).get(pk=slot.pk)
    schedule = slot.doctor_availability
    if schedule.doctor_id != doctor.pk:
        raise ValidationError({"doctor": "Slot belongs to a different doctor."})
    if not schedule.doctor.is_available or not schedule.doctor.user.is_active:
        raise ValidationError({"doctor": "Doctor unavailable."})
    if not patient.user.is_active:
        raise ValidationError({"patient": "Inactive account."})
    start = timezone.make_aware(datetime.combine(schedule.date, slot.start_time))
    if start <= timezone.now() or BookAppointment.objects.filter(slot=slot).exists():
        raise ValidationError({"slot": "Slot no longer available."})
    return BookAppointment.objects.create(patient=patient, doctor=doctor, slot=slot)
