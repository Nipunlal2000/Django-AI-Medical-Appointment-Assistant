from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from accounts.serializers import ProfileSerializer

from .models import Doctor, DoctorAvailability, DoctorAvailabilitySlot


class DoctorSerializer(ProfileSerializer):
    role = "DOCTOR"

    class Meta:
        model = Doctor
        fields = (
            "id", "name", "email", "speciality", "location", "is_available",
            "created_at", "updated_at",
        )


def check_owner(user, doctor):
    if not user.is_superadmin and doctor.user_id != user.pk:
        raise PermissionDenied("You can only manage your own schedule.")


def interval(day, start, end):
    return datetime.combine(day, end) - datetime.combine(day, start)


class DoctorAvailabilitySerializer(serializers.ModelSerializer):
    slot_duration = serializers.IntegerField(min_value=1, max_value=1440)

    class Meta:
        model = DoctorAvailability
        fields = "__all__"

    def validate(self, attrs):
        check_owner(self.context["actor"], attrs["doctor"])
        day = attrs["date"]
        duration = timedelta(minutes=attrs["slot_duration"])
        span = interval(day, attrs["start_time"], attrs["end_time"])
        if day < timezone.localdate() or span < duration or span % duration:
            raise serializers.ValidationError("Use a current or future day and a whole number of slots.")
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        doctor = Doctor.objects.select_for_update().get(pk=validated_data["doctor"].pk)
        if DoctorAvailability.objects.filter(
            doctor=doctor, date=validated_data["date"],
            start_time__lt=validated_data["end_time"], end_time__gt=validated_data["start_time"],
        ).exists():
            raise serializers.ValidationError("Schedule overlaps existing availability.")
        schedule = DoctorAvailability.objects.create(**validated_data)
        step = timedelta(minutes=schedule.slot_duration)
        start = datetime.combine(schedule.date, schedule.start_time)
        end = datetime.combine(schedule.date, schedule.end_time)
        slots = []
        while start < end:
            slots.append(DoctorAvailabilitySlot(
                doctor_availability=schedule, start_time=start.time(), end_time=(start + step).time()
            ))
            start += step
        DoctorAvailabilitySlot.objects.bulk_create(slots)
        return schedule


class DoctorAvailabilitySlotSerializer(serializers.ModelSerializer):
    doctor_name = serializers.ReadOnlyField(source="doctor_availability.doctor.user.name")

    class Meta:
        model = DoctorAvailabilitySlot
        fields = "__all__"
        validators = []  # Check uniqueness under the schedule lock.

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["doctor_availability"] = DoctorAvailabilitySerializer(instance.doctor_availability).data
        return data

    def validate(self, attrs):
        schedule = attrs["doctor_availability"]
        check_owner(self.context["request"].user, schedule.doctor)
        start, end = attrs["start_time"], attrs["end_time"]
        step = timedelta(minutes=schedule.slot_duration)
        if (
            schedule.date < timezone.localdate()
            or not schedule.start_time <= start < end <= schedule.end_time
            or interval(schedule.date, start, end) != step
            or interval(schedule.date, schedule.start_time, start) % step
        ):
            raise serializers.ValidationError("Slot must match the schedule and its duration.")
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        schedule = DoctorAvailability.objects.select_for_update().get(
            pk=validated_data["doctor_availability"].pk
        )
        if schedule.doctoravailabilityslot_set.filter(
            start_time__lt=validated_data["end_time"], end_time__gt=validated_data["start_time"]
        ).exists():
            raise serializers.ValidationError("Slot already exists.")
        return super().create(validated_data)
