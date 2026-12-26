from rest_framework import serializers

from doctors.models import DoctorAvailabilitySlot
from patients.models import Patient

from .models import BookAppointment
from .services import book_appointment


class BookAppointmentSerializer(serializers.ModelSerializer):
    patient = serializers.PrimaryKeyRelatedField(queryset=Patient.objects.all(), required=False)
    slot = serializers.PrimaryKeyRelatedField(queryset=DoctorAvailabilitySlot.objects.all())

    class Meta:
        model = BookAppointment
        fields = "__all__"
        read_only_fields = ("cancelled_at",)

    def create(self, validated_data):
        return book_appointment(actor=self.context["request"].user, **validated_data)
