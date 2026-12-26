"""Parse explicit scheduling preferences. Never derive personal facts from prose."""

import re

TIMES = ("morning", "afternoon", "evening")
HELP = "I can remember only a preferred appointment time. Try 'remember morning appointments'."


def preference_command(message):
    text = " ".join(message.lower().strip(" .?!").split())
    if text in {"show preferences", "my preferences", "what are my preferences",
                "what do you remember about me", "show my preferences"}:
        return "read", None
    if text in {"forget preferences", "forget my preferences", "clear preferences",
                "forget my preferred time", "forget my preference"}:
        return "clear", None
    match = re.fullmatch(
        r"(?:(?:remember|save) (?:that )?)?(?:i prefer |my preferred time is )?"
        r"(morning|afternoon|evening)s?(?: slots?| appointments?| times?)?", text,
    )
    if text.startswith(("remember ", "save ", "i prefer ", "my preferred time is ")):
        return ("set", match[1]) if match else ("reject", None)
    return None


def order_slots(slots, preferred):
    if preferred not in TIMES:
        return slots

    def order(slot):
        hour = int(slot["start_time"][:2])
        period = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
        return slot["date"], period != preferred, slot["start_time"]

    return sorted(slots, key=order)
