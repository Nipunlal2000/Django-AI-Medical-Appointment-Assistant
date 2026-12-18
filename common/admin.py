from django.contrib import admin


class ReadOnlyAdmin(admin.ModelAdmin):
    """Use the provisioning, scheduling and booking paths for mutations."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
