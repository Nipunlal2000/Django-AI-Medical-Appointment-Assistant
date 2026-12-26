from django.urls import path

from .views import MyProfileView, PatientAPIView

urlpatterns = [
    path("patients/", PatientAPIView.as_view(), name="patients"),
    path("patients/me/", MyProfileView.as_view(), name="my-profile"),
]
