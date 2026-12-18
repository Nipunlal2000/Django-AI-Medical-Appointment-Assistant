from rest_framework.permissions import SAFE_METHODS, BasePermission


class SuperadminOnly(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_superadmin


class PublicReadSuperadminWrite(SuperadminOnly):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or super().has_permission(request, view)


class ScheduleAccess(PublicReadSuperadminWrite):
    def has_permission(self, request, view):
        return super().has_permission(request, view) or (
            request.user.is_authenticated and request.user.role == "DOCTOR"
        )
