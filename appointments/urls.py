from django.urls import path

from .views import BookAppointmentAPIView, MyAppointmentsView

urlpatterns = [
    path("book-appointments/mine/", MyAppointmentsView.as_view(), name="my-appointments"),
    path("book-appointments/", BookAppointmentAPIView.as_view(), name="book-appointments"),
]
