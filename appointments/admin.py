from django.contrib import admin

from common.admin import ReadOnlyAdmin

from .models import BookAppointment

admin.site.register([BookAppointment], ReadOnlyAdmin)
