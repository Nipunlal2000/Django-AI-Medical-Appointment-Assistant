import asyncio
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .. import config
from ..clients.django_client import fetch_directory
from ..guardrails.output_guard import directory_rows
from ..mcp_utils import error_response, success_response, tool_error_handler
from ..retrieval import vector_store


def resolve_date_query(date_query: str | None):
    if not date_query:
        return None, None

    text = str(date_query).lower().strip()
    today = datetime.now(ZoneInfo(config.USER_TIMEZONE)).date()

    if "today" in text:
        return today, today

    if "tomorrow" in text:
        d = today + timedelta(days=1)
        return d, d

    if "next week" in text:
        start = today + timedelta(days=7)
        end = start + timedelta(days=6)
        return start, end

    if "this week" in text:
        end = today + timedelta(days=6)
        return today, end

    try:
        if "/" in text:
            start, end = (date.fromisoformat(part) for part in text.split("/"))
            if 0 <= (end - start).days <= 6:
                return start, end
            return None, None
        if len(text) == 10 and text[4] == "-":
            day = date.fromisoformat(text)
            return day, day
        d = datetime.strptime(text, "%d-%m-%Y").date()
        return d, d

    except ValueError:
        return None, None


async def get_available_doctors_by_speciality(speciality: str):
    return [
        doctor for doctor in await directory()
        if doctor["is_available"] and doctor["speciality"].casefold() == speciality.casefold()
    ]


async def directory():
    fields = ("id", "name", "speciality", "location", "is_available")
    return [{key: row[key] for key in fields} for row in await fetch_directory("doctors")]


@tool_error_handler
async def build_semantic_index() -> str:
    """Index synthetic doctor profiles from the Django directory."""
    rows = await directory()
    documents = [
        f"Doctor {row['name']} is a specialist in {row['speciality']} located at {row['location']}."
        for row in rows
    ]
    count = await asyncio.to_thread(
        vector_store.refresh, "doctors", [str(row["id"]) for row in rows], documents, rows
    )
    return success_response({"count": count}, "Doctor index refreshed.")


# Deliberately unregistered until the medical safety phase.
@tool_error_handler
async def semantic_search_doctors(user_symptom_prompt: str) -> str:
    """Resolve a candidate speciality locally, then verify availability in Django."""
    matches = await asyncio.to_thread(
        vector_store.nearest, "doctors", user_symptom_prompt, "metadatas", 1
    )
    if not matches:
        return error_response("No matching doctors found.")
    
    speciality = matches[0]["speciality"]
    doctors = await get_available_doctors_by_speciality(speciality)

    if not doctors:
        return error_response(f"No available {speciality} doctors found.")
    
    return success_response(
        {"speciality": speciality, "doctors": doctors},
        f"Found {len(doctors)} available {speciality} doctor(s).",
    )


@tool_error_handler
async def get_doctors(speciality: str | None = None, location: str | None = None) -> str:
    """Return available doctors filtered by speciality and/or location."""
    doctors = [
        doctor for doctor in await directory()
        if doctor["is_available"]
        and (not speciality or speciality.casefold() in doctor["speciality"].casefold())
        and (not location or location.casefold() in doctor["location"].casefold())
    ]
    if not doctors:
        return error_response("No doctors found")
    directory_rows("get_doctors", doctors)
    return success_response(doctors, "Doctors fetched successfully.")


@tool_error_handler
async def get_available_slots(doctor_id: int, date_query: str | None = None) -> str:
    """Return future unbooked slots for one doctor on a given date or date range."""
    if not date_query:
        return error_response("Date is required. Examples: today, tomorrow, this week, next week.", "invalid_request")
    start, end = resolve_date_query(date_query)

    if not start:
        return error_response("Please provide a valid date or date range.", "invalid_request")
    
    if not any(d["id"] == doctor_id and d["is_available"] for d in await directory()):
        return error_response("Doctor not found")

    slots = []
    for slot in await fetch_directory("availability-slots"):
        schedule = slot["doctor_availability"]
        if schedule["doctor"] == doctor_id and str(start) <= schedule["date"] <= str(end):
            slots.append({
                "id": slot["id"], 
                "date": schedule["date"],
                "start_time": slot["start_time"], 
                "end_time": slot["end_time"],
            })

    if not slots:
        return error_response("No available slots found")
    directory_rows("get_available_slots", {"slots": slots})
    return success_response(
        {
            "resolved_date_range": 
                {
                    "start": str(start), 
                    "end": str(end)
                }, 
            "slots": slots
        },
        "Available slots found",
    )
