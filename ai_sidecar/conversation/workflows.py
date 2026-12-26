"""Deterministic summaries and transitions. Only Django commits appointment changes."""

import json

from .state import Checkpoint, Turn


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


def answer(cp, prefix=""):
    return {"checkpoint": cp, "reply": (prefix + " " + prompt(cp)).strip()}


def stop(text):
    return {"checkpoint": {"step": "idle", "confirmation": "none"}, "reply": text}


def review(turn, cp):
    if not turn["patient"]:
        return stop("A signed-in patient profile is required for appointment changes.")
    return answer({**cp, "step": "confirm", "confirmation": "pending"})


def clear_slot(cp):
    for key in ("slot", "available_slots"):
        cp.pop(key, None)
    cp.update(step="date", confirmation="none")


async def show_slots(cp, lookup):
    clear_slot(cp)
    if not cp.get("date"):
        return answer(cp)
    response = json.loads(await lookup(cp["doctor_id"], cp["date"]))
    if not response["success"]:
        cp.pop("date", None)
        return answer(cp, response["message"])
    cp.update(step="slot", available_slots=response["data"]["slots"])
    return answer(cp)


async def book(turn: Turn, doctors, slots):
    
    cp: Checkpoint = dict(turn["checkpoint"])
    event = turn["event"]
    entities = event.get("entities", {})

    if event.get("search"):
        response = json.loads(await doctors(entities.get("specialty"), entities.get("location")))
        if not response["success"]:
            return stop(response["message"] + " Try doctors to see the directory.")
        
        candidates = response["data"]

        cp = {
            "action": "book",
            "step": "doctor", 
            "intent": event["intent"],
            "candidate_doctors": candidates, 
            "confirmation": "none",
        }

        if entities.get("date"):
            cp["date"] = entities["date"]

        if len(candidates) != 1:
            return answer(cp)
        
        entities = {**entities, "doctor_id": candidates[0]["id"]}

    if cp.get("action") not in {"book", "reschedule"} or cp.get("step") in {"complete", "appointment"}:
        return stop("Start with book or doctors to choose a doctor.")
    if event.get("change") == "doctor":
        if cp["action"] == "reschedule":
            return stop("Rescheduling keeps the same doctor. Start again to change the date.")
        return answer({"step": "doctor", "candidate_doctors": cp["candidate_doctors"],
                       "action": "book", "confirmation": "none", "intent": "BOOK_APPOINTMENT"})
    if "doctor_id" in entities and entities["doctor_id"] != cp.get("doctor_id"):
        doctor = next((d for d in cp.get("candidate_doctors", [])
                       if d["id"] == entities["doctor_id"]), None)
        if not doctor:
            return stop("Invalid doctor selection. Please start again.")
        cp.update(doctor_id=doctor["id"], doctor_name=doctor["name"])
        clear_slot(cp)

    if "date" in entities:
        cp["date"] = entities["date"]

    if not cp.get("doctor_id"):
        return answer(cp)
    if event.get("change") == "date":
        cp.pop("date", None)
    if "slot_id" in entities:
        slot = next((s for s in cp.get("available_slots", []) if s["id"] == entities["slot_id"]), None)
        if not slot:
            clear_slot(cp)
            return answer(cp, "That choice is no longer valid.")
        cp["slot"] = {**slot, "doctor_id": cp["doctor_id"], "doctor_name": cp["doctor_name"]}
        return review(turn, cp)
    return await show_slots(cp, slots)


async def existing(turn: Turn, slots):
    if not turn["patient"]:
        return stop("A signed-in patient profile is required.")
    
    event = turn["event"]
    if "action" in event:
        if not turn["appointments"]:
            return stop("You have no upcoming appointments.")
        return answer({
            "step": "appointment", "action": event["action"], "intent": event["intent"],
            "choices": turn["appointments"], "confirmation": "none",
        })
    
    cp = dict(turn["checkpoint"])
    original = cp.pop("choices")[event["index"]]

    if original not in turn["appointments"]:
        return stop("That appointment changed. Please request the list again.")
    cp["original"] = original

    if cp["action"] == "cancel":
        return review(turn, cp)
    slot = original["slot"]
    cp.update(doctor_id=slot["doctor_id"], doctor_name=slot["doctor_name"])
    return await show_slots(cp, slots)
