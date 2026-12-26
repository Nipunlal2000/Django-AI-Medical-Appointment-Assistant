from urllib.parse import urlsplit

import httpx
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from appointments.models import BookAppointment
from appointments.services import appointment_details, execute_confirmed, is_future

from .models import Conversation


class SidecarUnavailable(APIException):
    status_code = 503
    default_detail = "Chat unavailable. Resume this conversation to check its current state."


class TurnConflict(APIException):
    status_code = 409
    default_detail = "Conversation changed. Resume before submitting another choice."


def patient_context(user):
    if user.role != "PATIENT" or not hasattr(user, "patient"):
        return {"patient": False, "appointments": []}
    upcoming = BookAppointment.objects.filter(
        patient__user=user, cancelled_at=None,
        slot__doctor_availability__date__gte=timezone.localdate(),
    ).select_related("slot__doctor_availability__doctor__user").order_by(
        "slot__doctor_availability__date", "slot__start_time"
    )
    return {
        "patient": True,
        "appointments": [appointment_details(row) for row in upcoming if is_future(row.slot)],
    }


def call_sidecar(payload):
    endpoint = urlsplit(settings.MCP_SERVER_URL)
    if (
        not settings.INTERNAL_API_TOKEN or endpoint.scheme != "http"
        or endpoint.hostname not in {"localhost", "127.0.0.1"}
        or endpoint.username or endpoint.password or not endpoint.port
    ):
        raise SidecarUnavailable()
    try:
        response = httpx.post(
            f"http://{endpoint.hostname}:{endpoint.port}/internal/chat",
            headers={"Authorization": f"Bearer {settings.INTERNAL_API_TOKEN}"},
            json=payload, trust_env=False, timeout=settings.AI_REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict) or not isinstance(result.get("checkpoint"), dict):
            raise SidecarUnavailable()
        if not isinstance(result.get("reply"), str) or not result["checkpoint"].get("step"):
            raise SidecarUnavailable()
        return result
    except (httpx.HTTPError, ValueError):
        raise SidecarUnavailable() from None


def confirm(actor, message, previous):
    if (
        message.casefold() not in {"yes", "confirm"}
        or previous.get("step") != "confirm" or previous.get("confirmation") != "pending"
    ):
        raise PermissionDenied("A pending summary and explicit confirmation are required.")
    action = previous["action"]
    # Use only the previous Django checkpoint, never arguments supplied on this turn.
    try:
        appointment = execute_confirmed(
            actor=actor, action=action, target=previous.get("slot"), original=previous.get("original"),
        )
    except ValidationError:
        return {"step": "idle", "confirmation": "expired"}, (
            "The appointment or slot is no longer available. Please start again."
        )
    verb = {"book": "booked", "cancel": "cancelled", "reschedule": "rescheduled"}[action]
    return {
        "step": "complete", "confirmation": "confirmed",
        "appointment_id": appointment.pk, "action": action,
    }, f"Appointment #{appointment.pk} {verb}."


def run_turn(conversation, message, version=None):
    if version is not None and version != conversation.version:
        raise TurnConflict()
    output = call_sidecar({
        "conversation_id": str(conversation.pk),
        "checkpoint": conversation.checkpoint or {"step": "idle"},
        "message": message,
        **patient_context(conversation.owner),
    })
    # No database locks during network I/O. Commit the action and checkpoint together.
    with transaction.atomic():
        if not conversation._state.adding:
            current = Conversation.objects.select_for_update().get(
                pk=conversation.pk, owner=conversation.owner
            )
            if current.version != conversation.version:
                raise TurnConflict()
        if output.get("execute") is True:
            checkpoint, reply = confirm(conversation.owner, message, conversation.checkpoint)
        else:
            checkpoint, reply = output["checkpoint"], output["reply"]
        conversation.checkpoint = checkpoint
        conversation.version += 1
        conversation.save()
    return {
        "conversation_id": str(conversation.pk), "version": conversation.version,
        "reply": reply, "step": checkpoint["step"],
        "confirmation": checkpoint.get("confirmation", "none"),
        "appointment_id": checkpoint.get("appointment_id"),
    }
