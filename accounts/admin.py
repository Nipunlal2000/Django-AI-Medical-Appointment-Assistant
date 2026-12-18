from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class AccountAdmin(UserAdmin):
    list_display = ("email", "name", "role", "is_active")
    ordering = ("email",)
    list_filter = ("role", "is_active")
    search_fields = ("email", "name")
    readonly_fields = ("role", "is_staff", "is_superuser", "date_joined", "last_login")
    fieldsets = (
        (None, {"fields": ("email", "password", "name", "role")}),
        ("Access", {"fields": ("is_active", "is_email_verified", "is_staff", "is_superuser")}),
        ("Dates", {"fields": ("date_joined", "last_login")}),
    )

    def has_add_permission(self, request):
        # Provision through the manager so a matching profile is always created.
        return False
