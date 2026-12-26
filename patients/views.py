from rest_framework.permissions import IsAuthenticated

from accounts.permissions import SuperadminOnly
from common.mixins import CollectionView

from .models import Patient
from .serializers import PatientSerializer


class PatientAPIView(CollectionView):
    serializer_class = PatientSerializer
    label = "Patient"
    plural_label = "Patients"

    def get_permissions(self):
        if self.request.method == "POST":
            return [SuperadminOnly()]
        return [IsAuthenticated()]

    def get_queryset(self):
        user = self.request.user
        profiles = Patient.objects.select_related("user")
        if user.is_superadmin:
            return profiles
        if user.role == "DOCTOR":
            return profiles.filter(bookappointment__doctor__user=user, bookappointment__cancelled_at=None).distinct()
        return profiles.filter(user=user)
