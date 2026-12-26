import re
from datetime import datetime
from zoneinfo import ZoneInfo

from .. import config
from ..llm import groq_client
from ..nlu.dialogflow import DialogflowProvider
from ..nlu.groq_nlu import GroqNLUProvider
from ..nlu.router import NLURouter, resolve_date
from . import workflows
from .state import Turn


async def classify(turn):
    primary = DialogflowProvider()
    primary.session_id = turn["conversation_id"].replace("-", "")
    client = groq_client.create_client() if config.GROQ_API_KEY else None
    try:
        router = NLURouter(primary, GroqNLUProvider(client))
        cp = turn["checkpoint"]
        return await router.route(turn["message"], state=cp)
    finally:
        if client is not None:
            await client.close()


def choice(cp, text):
    match = re.fullmatch(r"(?:(doctor|slot|appointment)\s+)?(first|second|third|fourth|fifth|\d{1,5})", text)
    if not match:
        return None
    kind, number = match.groups()
    kind = kind or cp.get("step")
    words = ["first", "second", "third", "fourth", "fifth"]
    index = int(number) - 1 if number.isdigit() else words.index(number)
    keys = {"doctor": "candidate_doctors", "slot": "available_slots", "appointment": "choices"}
    items = cp.get(keys.get(kind), [])
    if not 0 <= index < len(items):
        return {"route": "clarify"}
    if kind == "appointment":
        return {"route": "existing", "event": {"index": index}}
    return {"route": "booking", "event": {"entities": {kind + "_id": items[index]["id"]}}}


async def interpret(turn: Turn):
    cp = turn["checkpoint"]
    text = turn["message"].strip().casefold()
    if text in {"hi", "hello", "hey", "help", "resume", "status", "state"}:
        prefix = "Hello! " if text in {"hi", "hello", "hey"} else ""
        return {"route": "simple", "reply": prefix + workflows.prompt(cp)}
    if text in {"cancel", "stop", "no", "reset", "start over", "never mind", "nevermind"}:
        return {"route": "simple", **workflows.stop("Flow stopped. No appointment was changed.")}
    if text in {"yes", "confirm"}:
        if cp.get("step") == "confirm" and cp.get("confirmation") == "pending":
            return {"route": "execute"}
        return {"route": "simple", "reply": "Nothing is awaiting confirmation. " + workflows.prompt(cp)}
    if re.search(r"\b(chest pain|can't breathe|cannot breathe|severe bleeding|unconscious)\b", text):
        return {"route": "simple", **workflows.stop(
            "This may need urgent medical evaluation. Contact local emergency services now."
        )}
    actions = {"cancel appointment": "cancel", "reschedule appointment": "reschedule",
               "reschedule": "reschedule", "cancel my appointment": "cancel",
               "reschedule my appointment": "reschedule"}
    if text in actions:
        action = actions[text]
        return {"route": "existing", "event": {
            "action": action, "intent": action.upper() + "_APPOINTMENT",
        }}
    if text in {"book", "book appointment", "book an appointment", "doctors", "find doctor",
                "find doctors", "show doctors"}:
        intent = "BOOK_APPOINTMENT" if text.startswith("book") else "FIND_DOCTOR"
        return {"route": "booking", "event": {"search": True, "intent": intent}}
    if text in {"change doctor", "change date", "change slot"}:
        return {"route": "booking", "event": {"change": text.split()[1]}}
    selected = choice(cp, text)
    if selected:
        return selected
    if text.startswith("change date to "):
        text = text.removeprefix("change date to ")
    try:
        day = resolve_date(text, datetime.now(ZoneInfo(config.USER_TIMEZONE)).date())
    except (ValueError, OverflowError):
        day = None
    if day:
        return {"route": "booking", "event": {"entities": {"date": day}}}

    match = await classify(turn)
    if match["status"] != "matched":
        return {"route": "clarify", "event": {"status": match["status"]}}
    intent, entities = match["intent"], match["entities"]
    if intent in {"CANCEL_APPOINTMENT", "RESCHEDULE_APPOINTMENT"}:
        return {"route": "existing", "event": {
            "action": intent.split("_")[0].lower(), "intent": intent,
        }}
    # Provider guesses must never authorize a write.
    if intent in {"CONFIRM", "DENY", "GENERAL_CONVERSATION", "GREETING"}:
        return {"route": "clarify"}
    search = (
        intent == "FIND_DOCTOR" or "specialty" in entities or "location" in entities
        or cp.get("step") in {"idle", "complete", "appointment"} or not cp
    )
    if not search and not entities:
        return {"route": "clarify"}
    return {"route": "booking", "event": {
        "intent": intent, "entities": entities, "search": search,
    }}


def clarify(turn: Turn):
    cp = dict(turn["checkpoint"])
    if cp.get("step") == "confirm":
        if cp.get("action") == "cancel":
            return workflows.stop("Cancellation paused. Start again with cancel appointment.")
        cp.pop("slot", None)
        cp.update(step="slot", confirmation="none")
    if turn.get("event", {}).get("status") == "unavailable":
        return workflows.answer(cp, "Language services are unavailable. Use the listed commands.")
    return workflows.answer(cp, "Please clarify your choice.")


def execute(turn: Turn):
    # Django validates the saved summary again and returns the actual result.
    return {"execute": True, "reply": ""}
