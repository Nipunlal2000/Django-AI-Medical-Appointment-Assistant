from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from common.mixins import CollectionView

from .models import BookAppointment
from .serializers import BookAppointmentSerializer


class BookAppointmentAPIView(CollectionView):
    permission_classes = [IsAuthenticated]
    serializer_class = BookAppointmentSerializer
    label = "Appointment"
    plural_label = "Appointments"

    def get_queryset(self):
        user = self.request.user
        if user.is_superadmin:
            return BookAppointment.objects.all()
        if user.role == "DOCTOR":
            return BookAppointment.objects.filter(doctor__user=user)
        return BookAppointment.objects.filter(patient__user=user)

    def create(self, request, *args, **kwargs):
        user = request.user
        if not user.is_superadmin:
            if user.role != "PATIENT" or not hasattr(user, "patient"):
                raise PermissionDenied()
            if "patient" in request.data and str(request.data["patient"]) != str(user.patient.pk):
                raise PermissionDenied("You may only book for yourself.")
        return super().create(request, *args, **kwargs)
