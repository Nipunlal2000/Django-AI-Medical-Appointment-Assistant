import asyncio
import re
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .. import config
from ..guardrails.input_guard import interrupt
from .base import ENTITY_KEYS, INTENTS, result


def redact(text):
    """Minimize common identifying fields before either provider sees the turn."""
    text = re.sub(r"(?i)\b(?:bearer\s+|(?:password|token|api[_ -]?key)\s*[:=]\s*)\S+", "[private]", text)
    text = re.sub(r"\S+@\S+", "[email]", text)
    text = re.sub(r"(?i)\b(?:patient[ _-]?id|mrn|dob|date of birth)\s*[:=#-]?\s*[\w./-]+",
                  "[private]", text)
    text = re.sub(r"(?i)\b(?:my name is|patient name[: ]+)\s*[^,;.\n]+", "[name]", text)
    return re.sub(r"(?<!\w)\+?\d(?:[\s().-]*\d){9,14}(?!\w)", "[phone]", text).strip()


def resolve_date(value, today):
    text = str(value).strip().lower()
    if text in {"today", "tomorrow", "this week", "next week"}:
        offset = {"today": 0, "tomorrow": 1, "this week": 0, "next week": 7}[text]
        day = today + timedelta(days=offset)
        if text.endswith("week"):
            return f"{day.isoformat()}/{(day + timedelta(days=6)).isoformat()}"
    elif re.fullmatch(r"\d{2}-\d{2}-\d{4}", text):
        day = datetime.strptime(text, "%d-%m-%Y").date()
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        day = date.fromisoformat(text)
    elif re.match(r"^\d{4}-\d{2}-\d{2}t", text):
        # ES @sys.date encodes the chosen local calendar day as a timestamp.
        day = datetime.fromisoformat(text.upper()).date()
    else:
        raise ValueError("Invalid date")
    if day < today:
        raise ValueError("Past date")
    return day.isoformat()


def selected_id(value, choices, by_index):
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # Dialogflow Struct represents numbers as doubles.
    if not re.fullmatch(r"[1-9][0-9]{0,17}", str(value)):
        raise ValueError("Invalid identifier")
    number = int(value)
    if by_index and number <= len(choices):
        return choices[number - 1]["id"]
    if not by_index and any(item["id"] == number for item in choices):
        return number
    raise ValueError("Selection was not offered")


def normalize_entities(raw, state, today):
    entities = {}
    for key, value in raw.items():
        key = key.strip().lower().replace("-", "_")
        key = {"speciality": "specialty", "date_query": "date", "appointment_date": "date"}.get(key, key)
        if key not in ENTITY_KEYS or value is None or value == "":
            continue
        if isinstance(value, Sequence) and not isinstance(value, str):
            if not value:
                continue
            if len(value) != 1:
                raise ValueError("Multiple choices")
            value = value[0]
        if key == "date":
            value = resolve_date(value, today)
        elif key in {"specialty", "location"}:
            if (
                not isinstance(value, str) or not value.strip() or len(value) > 100
                or redact(value) != value.strip()
            ):
                raise ValueError("Invalid directory filter")
            value = value.strip()
        else:
            kind = key.split("_")[0]
            choices = state.get("candidate_doctors" if kind == "doctor" else "available_slots", [])
            value = selected_id(value, choices, key.endswith("_index"))
            key = kind + "_id"
        if key in entities and entities[key] != value:
            raise ValueError("Conflicting choices")
        entities[key] = value
    if "slot_id" in entities:
        doctor_id = state.get("doctor_id")
        if entities.get("doctor_id", doctor_id) != doctor_id:
            raise ValueError("Slot belongs to previous selection")
        if "date" in entities:
            slot = next(row for row in state["available_slots"] if row["id"] == entities["slot_id"])
            bounds = entities["date"].split("/")
            if not bounds[0] <= slot.get("date", "") <= bounds[-1]:
                raise ValueError("Slot does not match the requested date")
    return entities


class NLURouter:
    def __init__(self, primary, fallback, min_confidence=config.NLU_MIN_CONFIDENCE):
        if not 0 <= min_confidence <= 1:
            raise ValueError("NLU_MIN_CONFIDENCE must be between 0 and 1")
        self.primary = primary
        self.fallback = fallback
        self.min_confidence = min_confidence

    async def route(self, text, *, state=None, timezone=config.USER_TIMEZONE, now=None):
        zone = ZoneInfo(timezone)
        today = (now.astimezone(zone) if now else datetime.now(zone)).date()
        if interrupt(text, config.MAX_MESSAGE_LENGTH):
            return result("router", status="clarify")
        text = redact(text)
        if not text:
            return result("router", status="clarify")
        final_status = "unavailable"
        for provider in (self.primary, self.fallback):
            try:
                async with asyncio.timeout(config.AI_REQUEST_TIMEOUT):
                    match = await provider.detect_intent(text, timezone=timezone, today=today)
            except Exception:
                continue
            if not isinstance(match, dict):
                continue
            source = match.get("provider", "router")
            if match.get("status") == "ambiguous":
                return result(source, status="clarify")
            if match.get("status") == "unmatched":
                final_status = "clarify"
                continue
            if match.get("status") != "matched":
                continue
            final_status = "clarify"
            if not isinstance(match.get("intent"), str) or match["intent"] not in INTENTS:
                continue
            score = match.get("confidence")
            if provider is self.primary and (
                type(score) not in (float, int) or not self.min_confidence <= score <= 1
            ):
                continue
            try:
                entities = normalize_entities(match["entities"], state or {}, today)
            except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                return result(source, status="clarify")
            if (
                (match["intent"] == "SELECT_DOCTOR" and "doctor_id" not in entities)
                or (match["intent"] == "SELECT_SLOT" and "slot_id" not in entities)
            ):
                return result(source, status="clarify")
            return result(source, match["intent"], entities, score if provider is self.primary else None)
        return result("router", status=final_status)
