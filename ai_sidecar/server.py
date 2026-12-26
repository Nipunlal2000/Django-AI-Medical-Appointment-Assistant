"""Run the FastMCP tools as a local Streamable HTTP server."""

import argparse
import asyncio
import json
from urllib.parse import urlsplit

from fastmcp import FastMCP
from fastmcp.server.auth import StaticTokenVerifier

from . import config
from .clients.django_client import patient_request
from .memory.service import preference_command
from .conversation.endpoint import register_chat
from .mcp_utils import error_response, success_response, tool_error_handler
from .retrieval import knowledge, vector_store
from .tools.appointments import confirm_appointment, get_my_appointments
from .tools.doctors import build_semantic_index, get_available_slots, get_doctors, semantic_search_doctors
from .tools.patients import get_my_profile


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
    """Save an explicit morning, afternoon or evening scheduling preference."""
    command = preference_command(memory_text) or preference_command("remember " + memory_text)
    if not command or command[0] not in {"set", "clear"}:
        return error_response("Unsupported scheduling preference.", "invalid_request")
    await patient_request("preferences/", {"period": command[1]})
    return success_response(message="Preference updated.")


@tool_error_handler
async def recall_memory(query: str) -> str:
    """Return the authenticated patient's current scheduling preference."""
    period = (await patient_request("preferences/"))["period"]
    return success_response([f"{period.capitalize()} slots"] if period else [])


async def reindex():
    print("Handbook passages indexed", await asyncio.to_thread(knowledge.ingest))
    for build in (build_semantic_index, build_intent_index):
        result = json.loads(await build())
        if not result["success"]:
            raise SystemExit(f"{build.__name__} failed. Check Django, the model cache and Chroma.")
        print(result["message"], result["data"]["count"])


def create_server():
    auth = StaticTokenVerifier(tokens={config.require_token(): {"client_id": "local-assistant"}})
    server = FastMCP("Medical Semantic Core Engine", auth=auth, strict_input_validation=True, mask_error_details=True)
    for tool in (get_doctors, get_available_slots, semantic_search_doctors,
                 save_memory, recall_memory, get_my_profile, get_my_appointments, confirm_appointment):
        server.tool(tool)
    register_chat(server, get_doctors, get_available_slots)
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="store_true", help="Refresh local vectors before serving")
    parser.add_argument("--reindex", action="store_true", help="Refresh local vectors and exit")
    parser.add_argument("--ingest", action="store_true", help="Index the local handbook and exit")
    args = parser.parse_args()
    if args.ingest:
        print("Handbook passages indexed", knowledge.ingest())
        return
    server = create_server()
    if args.seed or args.reindex:
        asyncio.run(reindex())
    if args.reindex:
        return
    endpoint = urlsplit(config.MCP_SERVER_URL)
    server.run(
        transport="streamable-http", stateless_http=True,
        host=endpoint.hostname, port=endpoint.port, path=endpoint.path,
    )


if __name__ == "__main__":
    main()
