from django.contrib import admin

from common.admin import ReadOnlyAdmin

from .models import Patient

admin.site.register([Patient], ReadOnlyAdmin)
