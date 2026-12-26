from django.urls import path

from .views import ChatView, ConfirmAppointmentView, HistoryView, PreferenceView

urlpatterns = [
    path("chat/<uuid:conversation_id>/history/", HistoryView.as_view(), name="chat-history"),
    path("preferences/", PreferenceView.as_view(), name="preferences"),
    path("chat/", ChatView.as_view(), name="chat"),
    path("book-appointments/confirm/", ConfirmAppointmentView.as_view(), name="confirm-appointment"),
]
