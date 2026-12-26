"""Check proposed display state against Django-owned data before persisting it."""

from ai_sidecar.guardrails.input_guard import valid_date
from ai_sidecar.guardrails.output_guard import directory_rows, identifier, safe_label, verified_reply
from ai_sidecar.nlu.base import INTENTS
from appointments.services import is_future, slot_details
from appointments.models import BookAppointment
from doctors.models import Doctor, DoctorAvailabilitySlot

FIELDS = {
    "step", "action", "intent", "confirmation", "candidate_doctors", "doctor_id",
    "doctor_name", "date", "available_slots", "slot", "original", "choices",
}


def verify_directory(cp):
    if ("doctor_id" in cp) != ("doctor_name" in cp):
        raise ValueError
    if "candidate_doctors" in cp:
        rows = directory_rows("get_doctors", cp["candidate_doctors"])
        doctors = Doctor.objects.filter(
            user__is_active=True, is_available=True,
        ).select_related("user").in_bulk([row["id"] for row in rows])
        for row in rows:
            doctor = doctors[row["id"]]
            if (row["name"], row["speciality"], row["location"]) != (
                doctor.user.name, doctor.speciality, doctor.location
            ):
                raise ValueError
        cp["candidate_doctors"] = rows
    if "doctor_id" in cp:
        if not identifier(cp["doctor_id"]) or not safe_label(cp["doctor_name"]):
            raise ValueError
        if cp["action"] == "book":
            if not any(
                d["id"] == cp["doctor_id"] and d["name"] == cp["doctor_name"]
                for d in cp["candidate_doctors"]
            ):
                raise ValueError
        else:
            original = cp["original"]["slot"]
            if any(cp[k] != original[k] for k in ("doctor_id", "doctor_name")):
                raise ValueError
    if "available_slots" in cp:
        slots = directory_rows("get_available_slots", {"slots": cp["available_slots"]})
        available = DoctorAvailabilitySlot.objects.filter(
            doctor_availability__doctor_id=cp["doctor_id"],
            doctor_availability__doctor__is_available=True,
            doctor_availability__doctor__user__is_active=True,
        ).exclude(pk__in=BookAppointment.objects.filter(cancelled_at=None).values("slot_id"))
        records = available.select_related("doctor_availability__doctor__user").in_bulk(
            [row["id"] for row in slots]
        )
        bounds = cp["date"].split("/")
        for row in slots:
            if not bounds[0] <= row["date"] <= bounds[-1]:
                raise ValueError
            record = records[row["id"]]
            actual = slot_details(record)
            if not is_future(record) or any(row[k] != actual[k] for k in row):
                raise ValueError
        cp["available_slots"] = slots
    if "slot" in cp:
        selected = cp["slot"]
        if not identifier(selected["id"]) or not identifier(selected["doctor_id"]) or not any(
            selected == dict(row, doctor_id=cp["doctor_id"], doctor_name=cp["doctor_name"])
            for row in cp["available_slots"]
        ):
            raise ValueError


def verify_output(output, previous, context):
    if output.keys() - {"checkpoint", "reply", "execute"} or output.get("execute", False) is not False:
        raise ValueError
    cp = output["checkpoint"].copy()
    step = cp["step"]
    if step == "complete":
        # Resume only an existing Django receipt. Never accept a new ID from the sidecar.
        if cp != previous or previous.get("confirmation") != "confirmed":
            raise ValueError
        return verified_reply(previous, output["reply"])
    if step not in {"idle", "doctor", "date", "slot", "appointment", "confirm"} or cp.keys() - FIELDS:
        raise ValueError
    if step == "idle":
        if cp.keys() - {"step", "confirmation"} or cp.get("confirmation") not in {None, "none", "expired"}:
            raise ValueError
    else:
        if cp["action"] not in {"book", "reschedule", "cancel"} or cp["intent"] not in INTENTS:
            raise ValueError
        if cp["confirmation"] != ("pending" if step == "confirm" else "none"):
            raise ValueError
        if ("choices" in cp) != (step == "appointment"):
            raise ValueError
        if ("slot" in cp) != (step == "confirm" and cp["action"] != "cancel"):
            raise ValueError
        if cp["action"] == "cancel" and step not in {"appointment", "confirm"}:
            raise ValueError
        if "date" in cp and not valid_date(cp["date"]):
            raise ValueError
        if step == "confirm" and not context["patient"]:
            raise ValueError
        if step == "appointment":
            if cp["action"] == "book" or not context["appointments"] or cp["choices"] != context["appointments"]:
                raise ValueError
            cp["choices"] = context["appointments"]
        elif cp["action"] != "book":
            cp["original"] = next(a for a in context["appointments"] if a == cp["original"])
        elif "original" in cp:
            raise ValueError
        if any(not safe_label(a["slot"]["doctor_name"]) for a in cp.get("choices", [])):
            raise ValueError
        if "original" in cp and not safe_label(cp["original"]["slot"]["doctor_name"]):
            raise ValueError
        verify_directory(cp)
    if output["reply"] == "You have no upcoming appointments." and (
        not context["patient"] or context["appointments"]
    ):
        raise ValueError
    reply = verified_reply(cp, output["reply"])
    output["checkpoint"] = cp
    return reply
