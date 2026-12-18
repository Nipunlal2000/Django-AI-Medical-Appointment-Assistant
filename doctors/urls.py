from django.urls import path

from . import views

urlpatterns = [
    path("doctors/", views.DoctorAPIView.as_view(), name="doctors"),
    path("availability/", views.DoctorAvailabilityAPIView.as_view(), name="availability"),
    path("availability-slots/", views.AvailabilitySlotAPIView.as_view(), name="availability-slots"),
]
