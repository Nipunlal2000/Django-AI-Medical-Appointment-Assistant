"""Interactive Groq client for the authenticated local MCP server."""

import asyncio
import json

from fastmcp import Client
from fastmcp.client.transports.sse import SSETransport

from . import config
from .chatbot_utils import format_tool_response
from .llm import groq_client
from .prompts import directory_prompt

CHAT_TOOLS = {"get_doctors", "get_available_slots"}
conversation_state = {}


def update_state(**kwargs):
    conversation_state.update(kwargs)


def reset_state():
    global conversation_state

    conversation_state = {
        "intent": None,
        "symptoms": None,
        "doctor_id": None,
        "doctor_name": None,
        "appointment_date": None,
        "slot_id": None,
        "patient_id": None,
        "patient_name": None,
        "available_slots": [],
        "candidate_doctors": [],
    }


def print_state():
    print("\n[Conversation State]")
    print(json.dumps(conversation_state, indent=2))


def detect_slot_selection(user_input: str):
    """
    Detect simple slot selection phrases.
    Returns slot index or None.
    """

    text = user_input.lower().strip()

    mappings = {
        "first": 0,
        "1": 0,
        "one": 0,

        "second": 1,
        "2": 1,
        "two": 1,

        "third": 2,
        "3": 2,
        "three": 2,

        "fourth": 3,
        "4": 3,
        "four": 3,

        "fifth": 4,
        "5": 4,
        "five": 4,
    }

    for word, index in mappings.items():
        if word in text:
            return index

    return None


def detect_doctor_selection(user_input):

    doctors = conversation_state.get("candidate_doctors", [])

    text = user_input.lower().strip()

    # Number selection
    mappings = {
        "first": 0,
        "1": 0,
        "one": 0,
        "second": 1,
        "2": 1,
        "two": 1,
        "third": 2,
        "3": 2,
        "three": 2,
    }

    for word, index in mappings.items():
        if word in text and index < len(doctors):
            return doctors[index]

    # Name selection

    for doctor in doctors:
        if doctor["name"].lower() in text:
            return doctor
    return None


def apply_result(name, data):
    if name == "get_doctors":
        reset_state()
        update_state(intent="find_doctor", candidate_doctors=data)
        if len(data) == 1:
            update_state(doctor_id=data[0]["id"], doctor_name=data[0]["name"])
    elif name == "get_available_slots":
        update_state(
            available_slots=data["slots"], appointment_date=data["resolved_date_range"], slot_id=None
        )


async def respond(client, mcp, messages, tools, user_text):
    """Keep complete tool exchanges in order, including each Groq call ID."""
    selection = {key: conversation_state.get(key) for key in ("doctor_id", "doctor_name", "slot_id")}
    context = f"Current selection: {json.dumps(selection)}\nUser: {user_text}"
    turn = [{"role": "user", "content": context}]
    remaining = config.MAX_TOOL_CALLS
    allowed = {tool["function"]["name"] for tool in tools}
    fallback = None
    while True:
        try:
            reply = await groq_client.complete(client, messages + turn, tools)
        except groq_client.ChatError:
            if fallback is None:
                raise
            reply = {"role": "assistant", "content": fallback}
        turn.append(reply)
        if not reply.get("tool_calls"):
            messages.extend(turn)
            return reply["content"]

        calls = groq_client.parse_calls(reply["tool_calls"], allowed, remaining)
        remaining -= len(calls)
        for call_id, name, args in calls:
            try:
                result = await mcp.call_tool(name, arguments=args)
                parsed = json.loads(result.content[0].text)
                if parsed["success"]:
                    apply_result(name, parsed["data"])
                fallback = format_tool_response(name, parsed)
            except Exception:
                fallback = "Directory unavailable."
                parsed = {"success": False, "message": fallback}
            turn.append({"role": "tool", "tool_call_id": call_id, "content": json.dumps(parsed)})


async def run_chatbot():
    reset_state()
    transport = SSETransport(config.MCP_SERVER_URL, auth=config.require_token())
    async with groq_client.create_client() as client, Client(
        transport, timeout=config.AI_REQUEST_TIMEOUT
    ) as mcp:
        tools = groq_client.tool_definitions(await mcp.list_tools(), CHAT_TOOLS)
        messages = [{"role": "system", "content": directory_prompt()}]
        print("Doctor directory and availability. Type 'exit' to quit.")
        while True:
            user_input = (await asyncio.to_thread(input, "\nYou: ")).strip()
            if user_input.lower() == "exit":
                break
            if user_input.lower() == "state":
                print_state()
                continue
            if not user_input:
                continue

            slots = conversation_state["available_slots"]
            slot_index = detect_slot_selection(user_input)
            doctor = detect_doctor_selection(user_input)
            if slots and slot_index is not None and slot_index < len(slots):
                update_state(slot_id=slots[slot_index]["id"])
            elif doctor:
                update_state(
                    doctor_id=doctor["id"], doctor_name=doctor["name"],
                    available_slots=[], slot_id=None, appointment_date=None,
                )
            try:
                answer = await respond(client, mcp, messages, tools, user_input)
            except groq_client.ChatError as exc:
                answer = str(exc)
            print(f"\nAI: {answer}")


if __name__ == "__main__":
    try:
        asyncio.run(run_chatbot())
    except groq_client.ChatError as exc:
        raise SystemExit(str(exc)) from None
