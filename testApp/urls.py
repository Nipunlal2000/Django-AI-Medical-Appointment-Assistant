from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

urlpatterns = [
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('doctors/', views.DoctorAPIView.as_view()),
    path('availability/', views.DoctorAvailabilityAPIView.as_view()),
    path('availability-slots/', views.AvailabilitySlotAPIView.as_view()),
    path('patients/', views.PatientAPIView.as_view()),
    path('book-appointments/', views.BookAppointmentAPIView.as_view()),
]
