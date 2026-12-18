from django.contrib import admin

from common.admin import ReadOnlyAdmin

from .models import Doctor, DoctorAvailability, DoctorAvailabilitySlot

admin.site.register([Doctor, DoctorAvailability, DoctorAvailabilitySlot], ReadOnlyAdmin)
