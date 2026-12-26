"""Run the existing FastMCP tools as a local SSE server."""

import argparse
import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

from fastmcp import FastMCP
from fastmcp.server.auth import StaticTokenVerifier

from . import config
from .clients.django_client import fetch_directory
from .conversation.endpoint import register_chat
from .mcp_utils import error_response, success_response, tool_error_handler
from .retrieval import vector_store


def resolve_date_query(date_query: str | None):
    if not date_query:
        return None, None

    text = str(date_query).lower().strip()
    today = datetime.now(timezone.utc).date()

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


@tool_error_handler
async def build_intent_index() -> str:
    """
    Creates semantic intent vectors for routing user requests.
    """

    INTENTS = [
        ("find_doctor", "I have chest pain"),
        ("find_doctor", "My heart hurts"),
        ("find_doctor", "I have a skin rash"),
        ("find_doctor", "I need a doctor"),

        ("book_appointment", "Book an appointment"),
        ("book_appointment", "Schedule a consultation"),
        ("book_appointment", "I need an appointment tomorrow"),

        ("cancel_appointment", "Cancel my booking"),
        ("cancel_appointment", "I no longer need my appointment"),

        ("general_conversation", "Hello"),
        ("general_conversation", "How are you")
    ]

    count = await asyncio.to_thread(
        vector_store.refresh, "intents",
        [str(idx) for idx in range(len(INTENTS))],
        [text for _, text in INTENTS],
        [{"intent": intent} for intent, _ in INTENTS],
    )
    return success_response({"count": count}, "Intent index refreshed.")


@tool_error_handler
async def save_memory(memory_text: str) -> str:
    """Store a synthetic preference in the local demo collection."""
    await asyncio.to_thread(vector_store.save_memory, memory_text)
    return success_response(message="Memory saved.")


@tool_error_handler
async def recall_memory(query: str) -> str:
    """Look up synthetic memories using the local embedding model."""
    docs = await asyncio.to_thread(vector_store.nearest, "memory", query, "documents")
    return success_response(docs)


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
    return success_response(doctors, "Doctors fetched successfully.")


@tool_error_handler
async def get_available_slots(doctor_id: int, date_query: str | None = None) -> str:
    """Return future unbooked slots for one doctor on a given date or date range."""
    if not date_query:
        return error_response("Date is required. Examples: today, tomorrow, this week, next week.")
    start, end = resolve_date_query(date_query)
    if not start:
        return error_response("Please provide a valid date or date range.")
    if not any(d["id"] == doctor_id and d["is_available"] for d in await directory()):
        return error_response("Doctor not found")

    slots = []
    for slot in await fetch_directory("availability-slots"):
        schedule = slot["doctor_availability"]
        if schedule["doctor"] == doctor_id and str(start) <= schedule["date"] <= str(end):
            slots.append({
                "id": slot["id"], "date": schedule["date"],
                "start_time": slot["start_time"], "end_time": slot["end_time"],
            })
    if not slots:
        return error_response("No available slots found")
    return success_response(
        {"resolved_date_range": {"start": str(start), "end": str(end)}, "slots": slots},
        "Available slots found",
    )


async def reindex():
    for build in (build_semantic_index, build_intent_index):
        result = json.loads(await build())
        if not result["success"]:
            raise SystemExit(f"{build.__name__} failed. Check Django, the model cache and Chroma.")
        print(result["message"], result["data"]["count"])


def create_server():
    auth = StaticTokenVerifier(tokens={config.require_token(): {"client_id": "local-assistant"}})
    server = FastMCP("Medical Semantic Core Engine", auth=auth)
    for tool in (get_doctors, get_available_slots, build_semantic_index, build_intent_index,
                 save_memory, recall_memory):
        server.tool(tool)
    register_chat(server, get_doctors, get_available_slots)
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="store_true", help="Refresh local vectors before serving")
    parser.add_argument("--reindex", action="store_true", help="Refresh local vectors and exit")
    args = parser.parse_args()
    server = create_server()
    if args.seed or args.reindex:
        asyncio.run(reindex())
    if args.reindex:
        return
    endpoint = urlsplit(config.MCP_SERVER_URL)
    server.run(transport="sse", host=endpoint.hostname, port=endpoint.port, path=endpoint.path)


if __name__ == "__main__":
    main()
