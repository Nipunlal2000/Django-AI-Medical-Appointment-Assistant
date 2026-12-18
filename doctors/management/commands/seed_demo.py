from datetime import time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from doctors.models import DoctorAvailability
from doctors.serializers import DoctorAvailabilitySerializer


class Command(BaseCommand):
    help = "Provision synthetic profiles and tomorrow's schedules without setting passwords."

    @transaction.atomic
    def handle(self, **options):
        tomorrow = timezone.localdate() + timedelta(days=1)
        for index, speciality in enumerate(("Dermatology", "Cardiology", "General Medicine"), 1):
            email = f"doctor{index}@example.invalid"
            user = User.objects.filter(email=email).first()
            if user is None:
                user = User.objects.create_user(
                    email, name=f"Dr Demo {index}", role="DOCTOR",
                    profile={"speciality": speciality, "location": "Demo Clinic"},
                )
            if user.role != "DOCTOR" or not hasattr(user, "doctor"):
                raise CommandError("Synthetic doctor identity conflicts with an existing account.")
            if not DoctorAvailability.objects.filter(doctor=user.doctor, date=tomorrow).exists():
                schedule = DoctorAvailabilitySerializer(
                    data={
                        "doctor": user.doctor.pk, "date": tomorrow,
                        "start_time": time(9), "end_time": time(11), "slot_duration": 30,
                    },
                    context={"actor": user},
                )
                schedule.is_valid(raise_exception=True)
                schedule.save()
            patient_email = f"patient{index}@example.invalid"
            if not User.objects.filter(email=patient_email).exists():
                User.objects.create_user(
                    patient_email, name=f"Demo Patient {index}", profile={"doctor": user.doctor}
                )
        self.stdout.write(self.style.SUCCESS(f"Demo profiles and schedules ready for {tomorrow}."))
