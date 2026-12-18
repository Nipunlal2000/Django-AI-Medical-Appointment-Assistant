"""Run the existing FastMCP tools as a local SSE server."""

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
from functools import cache
from urllib.parse import urlsplit

from fastmcp import FastMCP
from fastmcp.server.auth import StaticTokenVerifier

from . import config
from .clients.django_client import fetch_directory
from .mcp_utils import error_response, success_response, tool_error_handler


@cache
def gemini():
    from google import genai

    if not config.GEMINI_API_KEY:
        raise ValueError("Gemini is unavailable")
    return genai.Client(api_key=config.GEMINI_API_KEY)


@cache
def chroma():
    import chromadb

    return chromadb.PersistentClient(path=str(config.CHROMA_DB_PATH))


@cache
def collection(name):
    return chroma().get_or_create_collection(name=name)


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

    # DD-MM-YYYY
    try:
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
    if not rows:
        return "No records found in Django database to seed vectors."

    for row in rows:
        doc_id = str(row["id"])
        text_context = f"Doctor {row['name']} is a specialist in {row['speciality']} located at {row['location']}."

        embedding_response = gemini().models.embed_content(
            model="models/gemini-embedding-2",
            contents=text_context
        )
        vector = embedding_response.embeddings[0].values

        collection("doctor_specialties").upsert(
            ids=[doc_id],
            embeddings=[vector],
            documents=[text_context],
            metadatas=[{
                "id": row["id"],
                "name": row["name"],
                "speciality": row["speciality"],
                "location": row["location"],
                "is_available": row["is_available"]
            }]

        )
    return f"Successfully vectorized and indexed {len(rows)} doctors into ChromaDB."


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

    for idx, (intent, text) in enumerate(INTENTS):

        embedding_response = gemini().models.embed_content(
            model="models/gemini-embedding-2",
            contents=text
        )

        vector = embedding_response.embeddings[0].values

        collection("intent_collection").upsert(
            ids=[str(idx)],
            embeddings=[vector],
            documents=[text],
            metadatas=[{
                "intent": intent
            }]
        )

    return success_response(
        message="Intent index built successfully."
    )


# --- MEMORY MANAGEMENT ---

@tool_error_handler
async def save_memory(
    memory_text: str
) -> str:
    """
    Stores important conversation facts.
    """

    try:

        embedding_response = gemini().models.embed_content(
            model="models/gemini-embedding-2",
            contents=memory_text
        )

        vector = embedding_response.embeddings[0].values

        memory_id = str(
            int(datetime.now().timestamp() * 1000)
        )

        collection("conversation_memory").upsert(
            ids=[memory_id],
            embeddings=[vector],
            documents=[memory_text]
        )

        return success_response(
            message="Memory saved."
        )

    except Exception:
        return error_response("Memory service unavailable.")

# --- MEMORY RETRIEVAL ---

@tool_error_handler
async def recall_memory(
    query: str
) -> str:
    """
    Retrieves relevant memories.
    """

    try:

        embedding_response = gemini().models.embed_content(
            model="models/gemini-embedding-2",
            contents=query
        )

        query_vector = embedding_response.embeddings[0].values

        results = collection("conversation_memory").query(
            query_embeddings=[query_vector],
            n_results=5
        )

        docs = results.get(
            "documents",
            [[]]
        )[0]

        return success_response(
            docs
        )

    except Exception:
        return error_response("Memory service unavailable.")


# --- SEMANTIC VECTOR SEARCH ---

# MCP exposure disabled pending safety and patient ownership checks.
@tool_error_handler
async def semantic_search_doctors(
    user_symptom_prompt: str
) -> str:
    """
    Performs semantic similarity search against ChromaDB
    to find doctors relevant to a patient's symptoms.
    """

    try:
        embedding_response = gemini().models.embed_content(
            model="models/gemini-embedding-2",
            contents=user_symptom_prompt
        )

        query_vector = embedding_response.embeddings[0].values

        results = collection("doctor_specialties").query(
            query_embeddings=[query_vector],
            n_results=5,
            include=["metadatas", "distances"]
        )

        if (
            not results
            or not results.get("metadatas")
            or not results["metadatas"][0]
        ):
            return error_response(
                "No matching doctors found."
            )

        matches = []

        metadatas = results["metadatas"][0]
        distances = results["distances"][0]
        best_speciality = metadatas[0]["speciality"]

        # print(
        #     f"[Semantic Match] "
        #     f"{user_symptom_prompt} "
        #     f"â†’ {best_speciality}"
        # )

        available_doctors = (
            await get_available_doctors_by_speciality(
                best_speciality
            )
        )

        if not available_doctors:

            return error_response(
                f"No available {best_speciality} doctors found."
            )

        return success_response(
            data={
                "speciality": best_speciality,
                "doctors": available_doctors
            },
            message=(
                f"Found "
                f"{len(available_doctors)} "
                f"available "
                f"{best_speciality} doctor(s)."
            )
        )

    except Exception:

        return error_response(
            "Semantic search failed."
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


async def auto_seed_if_empty():
    """Explicit regression setup only. Normal startup never contacts Gemini."""
    if not collection("doctor_specialties").count():
        print(await build_semantic_index())
    if not collection("intent_collection").count():
        print(await build_intent_index())


def create_server():
    auth = StaticTokenVerifier(tokens={config.require_token(): {"client_id": "local-assistant"}})
    server = FastMCP("Medical Semantic Core Engine", auth=auth)
    for tool in (get_doctors, get_available_slots, build_semantic_index, build_intent_index,
                 save_memory, recall_memory):
        server.tool(tool)
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="store_true", help="Seed empty legacy vector collections")
    args = parser.parse_args()
    server = create_server()
    if args.seed:
        asyncio.run(auto_seed_if_empty())
    endpoint = urlsplit(config.MCP_SERVER_URL)
    server.run(transport="sse", host=endpoint.hostname, port=endpoint.port, path=endpoint.path)


if __name__ == "__main__":
    main()
