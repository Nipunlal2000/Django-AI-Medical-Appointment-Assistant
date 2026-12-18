import re
from abc import ABC, abstractmethod


INTENTS = {
    "GREETING", "FIND_DOCTOR", "CHECK_AVAILABILITY", "SELECT_DOCTOR", "SELECT_SLOT",
    "BOOK_APPOINTMENT", "CANCEL_APPOINTMENT", "RESCHEDULE_APPOINTMENT",
    "CONFIRM", "DENY", "GENERAL_CONVERSATION",
}
ALIASES = {
    "DEFAULT_WELCOME_INTENT": "GREETING", "WELCOME": "GREETING",
    "FIND_DOCTORS": "FIND_DOCTOR", "GET_DOCTORS": "FIND_DOCTOR",
    "SEARCH_DOCTORS": "FIND_DOCTOR", "GET_AVAILABLE_SLOTS": "CHECK_AVAILABILITY",
    "CHECK_SLOTS": "CHECK_AVAILABILITY", "CHECK_DOCTOR_AVAILABILITY": "CHECK_AVAILABILITY",
}
ENTITY_KEYS = {
    "specialty", "location", "date", "doctor_id", "slot_id", "doctor_index", "slot_index",
}


class NLUProvider(ABC):
    @abstractmethod
    async def detect_intent(self, text, *, timezone, today):
        """Return an intent, entities, provider, confidence and status dictionary."""


def result(provider, intent="UNKNOWN", entities=None, confidence=None, status=None):
    name = re.sub(r"[^A-Z0-9]+", "_", str(intent).upper()).strip("_")
    name = ALIASES.get(name, name)
    if name == "AMBIGUOUS":
        status = "ambiguous"
    if name not in INTENTS:
        name = "UNKNOWN"
    if status is None:
        status = "unmatched" if name == "UNKNOWN" else "matched"
    return {
        "intent": name,
        "entities": dict(entities or {}),
        "provider": provider,
        "confidence": confidence,
        "status": status,
    }
