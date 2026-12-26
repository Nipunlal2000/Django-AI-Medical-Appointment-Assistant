"""PostgreSQL is authoritative for personal preferences and conversation history."""

import re

from rest_framework.exceptions import PermissionDenied

from ai_sidecar.memory.service import HELP, TIMES
from .models import AppointmentPreference


def preferred_time(owner):
    return AppointmentPreference.objects.filter(owner=owner).values_list("period", flat=True).first()


def preferences(owner, action, period=None):
    if owner.role != "PATIENT" or not hasattr(owner, "patient"):
        raise PermissionDenied("Patient profile required.")
    if action == "set" and period in TIMES:
        AppointmentPreference.objects.update_or_create(owner=owner, defaults={"period": period})
        return period, f"Saved your preference for {period} appointments."
    if action == "clear":
        AppointmentPreference.objects.filter(owner=owner).delete()
        return None, "Your appointment time preference has been cleared."
    if action == "read":
        current = preferred_time(owner)
        return current, f"You prefer {current} appointments." if current else "No time preference saved."
    return None, HELP


def history_input(message):
    # Preserve only routine commands and selections. Free text may contain health data.
    text = message.casefold()
    if re.fullmatch(
        r"book(?: an appointment)?|doctors|tomorrow|today|yes|confirm|cancel|resume|"
        r"cancel appointment|reschedule(?: appointment)?|change (?:doctor|date|slot)|"
        r"hello|help|first|second|third|[1-9][0-9]{0,2}", text,
    ):
        return text
    return "[private request]"
