from django.conf import settings
from django.db import models


class BookAppointment(models.Model):
    patient = models.ForeignKey("patients.Patient", on_delete=models.PROTECT)
    doctor = models.ForeignKey("doctors.Doctor", on_delete=models.PROTECT)
    slot = models.ForeignKey("doctors.DoctorAvailabilitySlot", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["slot"], condition=models.Q(cancelled_at__isnull=True),
                name="unique_active_appointment_slot",
            )
        ]

    def __str__(self):
        return f"{self.doctor} at slot {self.slot_id}"


class BookingReceipt(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    key = models.CharField(max_length=128)
    response = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["actor", "key"], name="unique_booking_request")
        ]


class AppointmentNotification(models.Model):
    appointment = models.ForeignKey(BookAppointment, on_delete=models.CASCADE)
    event = models.CharField(max_length=16)
    revision = models.DateTimeField()
    sent_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["appointment", "revision"], name="unique_appointment_notice")
        ]
