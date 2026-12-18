"""Interactive Groq client for the authenticated local MCP server."""

import asyncio
import json

from fastmcp import Client
from fastmcp.client.transports.sse import SSETransport

from . import config
from .chatbot_utils import format_tool_response
from .llm import groq_client
from .nlu.dialogflow import DialogflowProvider
from .nlu.groq_nlu import GroqNLUProvider
from .nlu.router import NLURouter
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


def apply_selection(match):
    entities = match["entities"]
    update_state(intent=match["intent"])
    if "doctor_id" in entities and entities["doctor_id"] != conversation_state["doctor_id"]:
        doctor = next(
            row for row in conversation_state["candidate_doctors"]
            if row["id"] == entities["doctor_id"]
        )
        update_state(
            doctor_id=doctor["id"], doctor_name=doctor["name"],
            available_slots=[], slot_id=None, appointment_date=None,
        )
    if "date" in entities and "slot_id" not in entities:
        update_state(available_slots=[], slot_id=None, appointment_date=None)
    if "slot_id" in entities:
        update_state(slot_id=entities["slot_id"])


def apply_result(name, data):
    if name == "get_doctors":
        reset_state()
        update_state(intent="FIND_DOCTOR", candidate_doctors=data)
        if len(data) == 1:
            update_state(doctor_id=data[0]["id"], doctor_name=data[0]["name"])
    elif name == "get_available_slots":
        update_state(
            available_slots=data["slots"], appointment_date=data["resolved_date_range"], slot_id=None
        )


async def respond(client, mcp, messages, tools, match):
    """Keep complete tool exchanges in order, including each Groq call ID."""
    selection = {key: conversation_state.get(key) for key in ("doctor_id", "doctor_name", "slot_id")}
    context = json.dumps({
        "selection": selection, "intent": match["intent"], "entities": match["entities"],
    })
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
            if name == "get_available_slots":
                doctor_id = args.get("doctor_id")
                candidates = conversation_state.get("candidate_doctors", [])
                if (
                    type(doctor_id) is not int
                    or doctor_id not in {row["id"] for row in candidates}
                    or conversation_state.get("doctor_id") not in (None, doctor_id)
                ):
                    return "Which listed doctor would you like to check?"
                if not match["entities"].get("date"):
                    return "Which date would you like to check?"
                args["date_query"] = match["entities"]["date"]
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
        router = NLURouter(DialogflowProvider(), GroqNLUProvider(client))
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

            match = await router.route(user_input, state=conversation_state)
            if match["status"] == "unavailable":
                print("AI: Intent detection is unavailable. Check provider settings or try again later.")
                continue
            if match["status"] != "matched":
                print("AI: Please clarify the specialty, date or choice from the current list.")
                continue
            if match["intent"] in {"BOOK_APPOINTMENT", "CANCEL_APPOINTMENT", "RESCHEDULE_APPOINTMENT"}:
                print("AI: Appointment changes are unavailable. I can check doctors and slots.")
                continue

            apply_selection(match)
            try:
                answer = await respond(client, mcp, messages, tools, match)
            except groq_client.ChatError as exc:
                answer = str(exc)
            print(f"\nAI: {answer}")


if __name__ == "__main__":
    try:
        asyncio.run(run_chatbot())
    except groq_client.ChatError as exc:
        raise SystemExit(str(exc)) from None
