from django.urls import path

from .views import ChatView, ConfirmAppointmentView

urlpatterns = [
    path("chat/", ChatView.as_view(), name="chat"),
    path("book-appointments/confirm/", ConfirmAppointmentView.as_view(), name="confirm-appointment"),
]
