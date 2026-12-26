from django.utils.crypto import salted_hmac
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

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


class MyProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if user.role != "PATIENT" or not hasattr(user, "patient"):
            raise PermissionDenied()
        profile = user.patient
        scope = salted_hmac(
            "patient-memory", f"{profile.pk}:{profile.created_at.isoformat()}", algorithm="sha256",
        ).hexdigest()[:32]
        return Response({"data": {
            "name": user.name, "preferred_doctor": profile.doctor_id, "memory_scope": scope,
        }})
