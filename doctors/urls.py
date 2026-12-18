from django.urls import path

from . import internal, views

urlpatterns = [
    path("internal/doctors/", internal.InternalDoctorView.as_view()),
    path("internal/availability-slots/", internal.InternalSlotView.as_view()),
    path("doctors/", views.DoctorAPIView.as_view(), name="doctors"),
    path("availability/", views.DoctorAvailabilityAPIView.as_view(), name="availability"),
    path("availability-slots/", views.AvailabilitySlotAPIView.as_view(), name="availability-slots"),
]
