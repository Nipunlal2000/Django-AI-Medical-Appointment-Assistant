import re

from django.db import transaction
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from common.mixins import CollectionView

from .models import BookAppointment, BookingReceipt
from .serializers import BookAppointmentSerializer
from .services import patient_context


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

    def create_validated(self, serializer):
        user = self.request.user
        key = self.request.headers.get("Idempotency-Key")
        if key is None:
            return super().create_validated(serializer)
        if not re.fullmatch(r"[!-~]{1,128}", key):
            return Response({"detail": "Invalid Idempotency-Key."}, status=400)

        payload = serializer.validated_data
        patient = payload.get("patient") or getattr(user, "patient", None)
        with transaction.atomic():
            # The unique insert waits for a competing transaction with the same key.
            receipt, created = BookingReceipt.objects.get_or_create(actor=user, key=key)
            if not created:
                original = receipt.response["data"]
                if (
                    not patient or original["patient"] != patient.pk
                    or original["doctor"] != payload["doctor"].pk
                    or original["slot"] != payload["slot"].pk
                ):
                    return Response({"detail": "Idempotency key already used."}, status=409)
                return Response(receipt.response, status=201)
            response = super().create_validated(serializer)
            receipt.response = response.data
            receipt.save(update_fields=["response"])
            return response


class MyAppointmentsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        context = patient_context(request.user)
        if not context["patient"]:
            raise PermissionDenied()
        return Response({"data": context["appointments"]})
