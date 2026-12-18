from secrets import compare_digest

from django.conf import settings
from rest_framework.permissions import BasePermission

from .views import AvailabilitySlotAPIView, DoctorAPIView


class IsSidecar(BasePermission):
    def has_permission(self, request, view):
        token = settings.INTERNAL_API_TOKEN
        supplied = request.headers.get("Authorization", "")
        return bool(token) and compare_digest(supplied.encode(), f"Bearer {token}".encode())


class DirectoryReadOnly:
    authentication_classes = []
    permission_classes = [IsSidecar]
    http_method_names = ["get"]


class InternalDoctorView(DirectoryReadOnly, DoctorAPIView):
    def get_queryset(self):
        return super().get_queryset().filter(user__is_active=True).order_by("user__name")


class InternalSlotView(DirectoryReadOnly, AvailabilitySlotAPIView):
    pass
