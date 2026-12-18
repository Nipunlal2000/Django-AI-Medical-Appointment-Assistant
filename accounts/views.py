from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.http import JsonResponse


@staff_member_required
def internal_user_count(request):
    return JsonResponse({"count": get_user_model().objects.count()})
