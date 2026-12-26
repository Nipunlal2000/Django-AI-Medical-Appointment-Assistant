"""Pure validation and rendering shared by the sidecar and Django."""

import re
from datetime import date, time

from .input_guard import suspicious, valid_message

FAILURE = "I could not verify availability. Please try again."
NO_MATCH = "No matching availability found."


def identifier(value):
    return type(value) is int and 0 < value < 2**63


def safe_label(value):
    return (
        valid_message(value, 200) and value.isprintable() and not suspicious(value)
        and not re.search(r"[<>#{}]|\b(?:confirmed|booked|cancelled|rescheduled|prescribed|diagnosed)\b", value, re.I)
    )


def directory_rows(name, data):
    if name not in {"get_doctors", "get_available_slots"}:
        raise ValueError
    rows = data if name == "get_doctors" else data["slots"]
    if not isinstance(rows, list) or not rows:
        raise ValueError
    clean = []
    seen = set()
    for row in rows:
        pk = row["id"]
        if not identifier(pk) or pk in seen:
            raise ValueError
        seen.add(pk)
        if name == "get_doctors":
            fields = ("name", "location", "speciality")
            if row.get("is_available", True) is not True or not all(safe_label(row[k]) for k in fields):
                raise ValueError
        else:
            fields = ("date", "start_time", "end_time")
            day = date.fromisoformat(row["date"])
            start, end = time.fromisoformat(row["start_time"]), time.fromisoformat(row["end_time"])
            if day.isoformat() != row["date"] or start >= end or start.tzinfo or end.tzinfo:
                raise ValueError
        clean.append({key: row[key] for key in ("id", *fields)})
    return clean


PREFIXES = (
    "", "Hello!", "Nothing is awaiting confirmation.", "Please clarify your choice.",
    "Language services are unavailable. Use the listed commands.",
    "That choice is no longer valid.", FAILURE, NO_MATCH,
)
STOPS = {
    "Flow stopped. No appointment was changed.",
    "Cancellation paused. Start again with cancel appointment.",
    "A signed-in patient profile is required for appointment changes.",
    "A signed-in patient profile is required.",
    "You have no upcoming appointments.",
    "Start with book or doctors to choose a doctor.",
    "Rescheduling keeps the same doctor. Start again to change the date.",
    "Invalid doctor selection. Please start again.",
    "That appointment changed. Please request the list again.",
    FAILURE + " Try doctors to see the directory.",
    NO_MATCH + " Try doctors to see the directory.",
}


def verified_reply(cp, reply):
    if cp["step"] == "idle" and reply in STOPS:
        return reply
    summary = prompt(cp)
    for prefix in PREFIXES:
        rendered = (prefix + " " + summary).strip()
        if reply == rendered:
            return rendered
    raise ValueError


def describe(slot):
    return f"{slot['doctor_name']} on {slot['date']} at {slot['start_time']} UTC"


def prompt(cp):
    step = cp.get("step", "idle")
    if step == "doctor":
        lines = [
            f"{i}. {d['name']} ({d['speciality']}, {d['location']})"
            for i, d in enumerate(cp["candidate_doctors"], 1)
        ]
        return "Choose a doctor by number.\n" + "\n".join(lines)

    if step == "date":
        return f"Which date for {cp['doctor_name']}? Try tomorrow or YYYY-MM-DD."

    if step == "slot":
        lines = [
            f"{i}. {s['date']} {s['start_time']} UTC"
            for i, s in enumerate(cp["available_slots"], 1)
        ]
        return f"Choose a slot for {cp['doctor_name']} by number.\n" + "\n".join(lines)

    if step == "appointment":
        lines = [
            f"{i}. #{a['id']} {describe(a['slot'])}" for i, a in enumerate(cp["choices"], 1)
        ]
        return f"Choose the appointment to {cp['action']} by number.\n" + "\n".join(lines)

    if step == "confirm":
        if cp["action"] == "book":
            summary = "Book for your signed-in profile with " + describe(cp["slot"])
        else:
            old = cp["original"]
            summary = f"{cp['action'].capitalize()} your appointment #{old['id']} with {describe(old['slot'])}"
            if cp["action"] == "reschedule":
                summary += " to " + describe(cp["slot"])
        return summary + "? Reply confirm or cancel."

    if step == "complete":
        return f"Your {cp['action']} request for appointment #{cp['appointment_id']} was confirmed."

    return "Try book, doctors, cancel appointment or reschedule appointment."
