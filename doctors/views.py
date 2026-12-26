from django.db.models import Q
from django.utils import timezone

from appointments.models import BookAppointment
from accounts.permissions import PublicReadSuperadminWrite, ScheduleAccess
from common.mixins import CollectionView

from .models import Doctor, DoctorAvailability, DoctorAvailabilitySlot
from .serializers import (
    DoctorAvailabilitySerializer, DoctorAvailabilitySlotSerializer, DoctorSerializer,
)


class DoctorAPIView(CollectionView):
    permission_classes = [PublicReadSuperadminWrite]
    serializer_class = DoctorSerializer
    queryset = Doctor.objects.select_related("user")
    label = "Doctor"
    plural_label = "Doctors"


class DoctorAvailabilityAPIView(CollectionView):
    permission_classes = [ScheduleAccess]
    serializer_class = DoctorAvailabilitySerializer
    queryset = DoctorAvailability.objects.all()
    label = "Availability"
    plural_label = "Availabilities"

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "actor": self.request.user}


class AvailabilitySlotAPIView(CollectionView):
    permission_classes = [ScheduleAccess]
    serializer_class = DoctorAvailabilitySlotSerializer
    queryset = DoctorAvailabilitySlot.objects.filter(
        doctor_availability__doctor__is_available=True,
        doctor_availability__doctor__user__is_active=True,
    ).exclude(
        pk__in=BookAppointment.objects.filter(cancelled_at=None).values("slot_id")
    ).select_related("doctor_availability__doctor__user")
    label = "Slot"
    plural_label = "Slots"

    def get_queryset(self):
        now = timezone.localtime()
        return super().get_queryset().filter(
            Q(doctor_availability__date__gt=now.date())
            | Q(doctor_availability__date=now.date(), start_time__gt=now.time())
        ).order_by("doctor_availability__date", "start_time", "pk")
