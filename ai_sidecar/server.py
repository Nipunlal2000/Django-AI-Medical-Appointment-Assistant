"""Run the FastMCP tools as a local Streamable HTTP server."""

import argparse
import asyncio
import json
import re
from urllib.parse import urlsplit

from fastmcp import FastMCP
from fastmcp.server.auth import StaticTokenVerifier

from . import config
from .clients.django_client import patient_request
from .guardrails.input_guard import interrupt
from .conversation.endpoint import register_chat
from .mcp_utils import success_response, tool_error_handler
from .retrieval import vector_store
from .tools.appointments import confirm_appointment, get_my_appointments
from .tools.doctors import build_semantic_index, get_available_slots, get_doctors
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


async def memory_collection():
    profile = await patient_request("patients/me/")
    scope = profile["memory_scope"]
    if not re.fullmatch(r"[0-9a-f]{32}", scope):
        raise ValueError
    return "memory_" + scope


@tool_error_handler
async def save_memory(memory_text: str) -> str:
    """Store a synthetic preference in the local demo collection."""
    await asyncio.to_thread(vector_store.save_memory, await memory_collection(), memory_text)
    return success_response(message="Memory saved.")


@tool_error_handler
async def recall_memory(query: str) -> str:
    """Look up synthetic memories using the local embedding model."""
    docs = await asyncio.to_thread(vector_store.nearest, await memory_collection(), query, "documents")
    return success_response([d for d in docs if not interrupt(d, config.MAX_MESSAGE_LENGTH)])


async def reindex():
    for build in (build_semantic_index, build_intent_index):
        result = json.loads(await build())
        if not result["success"]:
            raise SystemExit(f"{build.__name__} failed. Check Django, the model cache and Chroma.")
        print(result["message"], result["data"]["count"])


def create_server():
    auth = StaticTokenVerifier(tokens={config.require_token(): {"client_id": "local-assistant"}})
    server = FastMCP("Medical Semantic Core Engine", auth=auth, strict_input_validation=True, mask_error_details=True)
    for tool in (get_doctors, get_available_slots,
                 save_memory, recall_memory, get_my_profile, get_my_appointments, confirm_appointment):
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
    server.run(
        transport="streamable-http", stateless_http=True,
        host=endpoint.hostname, port=endpoint.port, path=endpoint.path,
    )


if __name__ == "__main__":
    main()
