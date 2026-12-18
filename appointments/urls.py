from django.urls import path

from .views import BookAppointmentAPIView

urlpatterns = [
    path("book-appointments/", BookAppointmentAPIView.as_view(), name="book-appointments"),
]
