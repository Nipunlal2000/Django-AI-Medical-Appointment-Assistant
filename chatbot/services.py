import logging
from urllib.parse import urlsplit

import httpx
from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from ai_sidecar.guardrails.input_guard import interrupt
from ai_sidecar.guardrails.medical_safety import URGENT
from ai_sidecar.memory.service import preference_command
from ai_sidecar.retrieval import knowledge
from appointments.services import execute_confirmed, patient_context

from .memory import history_input, preferences, preferred_time
from .models import Conversation
from .verification import verify_output


logger = logging.getLogger(__name__)


class SidecarUnavailable(APIException):
    status_code = 503
    default_detail = "Chat unavailable. Resume this conversation to check its current state."


class TurnConflict(APIException):
    status_code = 409
    default_detail = "Conversation changed. Resume before submitting another choice."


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
    reason = interrupt(message, settings.MAX_MESSAGE_LENGTH)
    if reason:
        try:
            return commit_turn(conversation, message, version, {
                "checkpoint": {"step": "idle", "confirmation": "none"}, "reply": reason,
            })
        except TurnConflict:
            if reason == URGENT:
                raise TurnConflict(URGENT) from None
            raise
    if version is not None and version != conversation.version:
        return replay_confirmation(conversation, message, version)
    command = preference_command(message)
    if command:
        return commit_turn(conversation, message, version, {}, command=command)
    context = patient_context(conversation.owner)
    output = call_sidecar({
        "conversation_id": str(conversation.pk),
        "checkpoint": conversation.checkpoint or {"step": "idle"},
        "message": message,
        **context,
        "preferred_time": preferred_time(conversation.owner),
    })
    try:
        if "source_id" in output:
            if (
                output.keys() - {"reply", "checkpoint", "source_id", "execute"}
                or not knowledge.administrative(message) or output.get("execute", False) is not False
                or output["checkpoint"] != (conversation.checkpoint or {"step": "idle"})
            ):
                raise ValueError
            output["reply"] = knowledge.render(message, output["source_id"])
        elif output.get("execute") is not True:
            output["reply"] = verify_output(output, conversation.checkpoint, context)
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration, OverflowError, OSError):
        logger.warning("Rejected unverified chat output")
        raise SidecarUnavailable() from None
    return commit_turn(conversation, message, version, output)


def replay_confirmation(conversation, message, version):
    checkpoint = conversation.checkpoint
    if (
        version is None or version + 1 != conversation.version
        or message.casefold() not in {"confirm", "yes"}
        or checkpoint.get("confirmation") != "confirmed"
        or "confirmed_reply" not in checkpoint
    ):
        raise TurnConflict()
    return turn_result(conversation, checkpoint["confirmed_reply"])


@transaction.atomic
def commit_turn(conversation, message, version, output, *, command=None):
    # No database locks during network I/O. Commit the action and checkpoint together.
    if not conversation._state.adding:
        current = Conversation.objects.select_for_update().get(
            pk=conversation.pk, owner=conversation.owner
        )
        if current.version != conversation.version or (version is not None and current.version != version):
            return replay_confirmation(current, message, version)
        conversation = current
    if command:
        _, reply = preferences(conversation.owner, *command)
        checkpoint = dict(conversation.checkpoint or {"step": "idle"})
        checkpoint.pop("confirmed_reply", None)
    elif output.get("execute") is True:
        checkpoint, reply = confirm(conversation.owner, message, conversation.checkpoint)
        if checkpoint["confirmation"] == "confirmed":
            checkpoint["confirmed_reply"] = reply
    else:
        checkpoint, reply = output["checkpoint"].copy(), output["reply"]
        # Only Django can issue a receipt, valid for exactly the previous turn.
        checkpoint.pop("confirmed_reply", None)
    conversation.checkpoint = checkpoint
    conversation.version += 1
    conversation.save()
    conversation.turns.create(version=conversation.version, request=history_input(message), reply=reply)
    return turn_result(conversation, reply)


def turn_result(conversation, reply):
    checkpoint = conversation.checkpoint
    return {
        "conversation_id": str(conversation.pk), "version": conversation.version,
        "reply": reply, "step": checkpoint["step"],
        "confirmation": checkpoint.get("confirmation", "none"),
        "appointment_id": checkpoint.get("appointment_id"),
    }
