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
