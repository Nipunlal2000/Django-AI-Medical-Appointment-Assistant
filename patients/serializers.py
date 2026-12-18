from accounts.serializers import ProfileSerializer

from .models import Patient


class PatientSerializer(ProfileSerializer):
    role = "PATIENT"

    class Meta:
        model = Patient
        fields = ("id", "name", "email", "doctor", "created_at", "updated_at")
