"""Interactive single-session Gemini regression client for the local MCP server."""

import asyncio
import json
import sys
from datetime import date

from fastmcp import Client
from fastmcp.client.transports.sse import SSETransport
from google import genai
from google.genai import types

from . import config
from .chatbot_utils import create_chat, format_tool_response, send_to_gemini

CHAT_TOOLS = {"get_doctors", "get_available_slots"}


def sanitize_schema(schema: dict) -> dict:
    """
    Recursively removes non-standard metadata keys like 'additional_properties'
    that cause Gemini's Function Declaration validator to throw a 400 error.
    """
    if not isinstance(schema, dict):
        return schema

    bad_keys = ["additional_properties", "additionalProperties", "$schema"]
    cleaned = {k: sanitize_schema(v) for k, v in schema.items() if k not in bad_keys}

    if "properties" in cleaned and cleaned["properties"] == {}:
        cleaned.pop("properties")

    return cleaned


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

def update_state(**kwargs):
    """
    Update only provided values.
    """
    for key, value in kwargs.items():
        if value is not None:
            conversation_state[key] = value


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

async def run_chatbot():
    reset_state()
    api_key = config.GEMINI_API_KEY

    if not api_key:
        print("Error: Please set your GEMINI_API_KEY environment variable.")
        sys.exit(1)

    ai_client = genai.Client(api_key=api_key)

    transport = SSETransport(config.MCP_SERVER_URL, auth=config.require_token())
    async with Client(transport, timeout=config.AI_REQUEST_TIMEOUT) as mcp_client:
        available_tools = await mcp_client.list_tools()
        gemini_tools = []
        for tool in available_tools:
            if tool.name not in CHAT_TOOLS:
                continue
            schema_dict = tool.inputSchema if hasattr(tool, 'inputSchema') else {}
            if hasattr(schema_dict, 'model_dump'):
                schema_dict = schema_dict.model_dump()
            gemini_tools.append(
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=tool.name,
                            description=tool.description,
                            parameters=sanitize_schema(schema_dict)
                        )
                    ]
                )
            )

        system_instruction = f"""
            You are a medical appointment directory assistant. Today is {date.today()}.
            Use the provided conversation state and the latest user message.
            Ask for missing details and keep replies concise.
            Use get_doctors for doctor names, speciality and location searches.
            Use get_available_slots with a returned doctor_id and date_query.
            Supported dates include today, tomorrow, this week, next week and DD-MM-YYYY.
            If no date is provided, ask which day to check.
            Use only verified tool results. Never invent IDs, availability or bookings.
            This demo only lists doctors and availability. Patient lookup, booking,
            symptom matching and medical advice are unavailable. Never request patient details.
        """

        chat = create_chat(
            ai_client,
            gemini_tools,
            system_instruction
        )

        if not chat:
            print("AI: Assistant is temporarily unavailable.")
            return

        print("="*60)
        print("System Live: Conceptual Semantic AI Assistant Activated.")
        print("Type 'exit' to quit.")
        print("="*60)

        while True:
            user_input = await asyncio.to_thread(input, "\nYou: ")
            if user_input.strip().lower() == "exit":
                break

            # Print current conversation state for debugging
            if user_input.strip().lower() == "state":
                print_state()
                continue

            # -----------------------------
            # DOCTOR SELECTION EXTRACTION
            # -----------------------------

            selected_doctor = detect_doctor_selection(
                user_input
            )

            if selected_doctor:

                update_state(
                    doctor_id=selected_doctor["id"],
                    doctor_name=selected_doctor["name"],
                    available_slots=[],
                    slot_id=None
                )

            # -----------------------------
            # SLOT SELECTION EXTRACTION
            # -----------------------------

            slot_index = detect_slot_selection(
                user_input
            )

            if (
                slot_index is not None
                and conversation_state["available_slots"]
            ):
                slots = conversation_state[
                    "available_slots"
                ]

                if slot_index < len(slots):

                    update_state(
                        slot_id=slots[slot_index]["id"]
                    )

            # -----------------------------------
            # SEND TO GEMINI
            # -----------------------------------

            # Send message down the native chat session lifecycle
            state_context = f"""

            Current Conversation State:
            {json.dumps(conversation_state, indent=2)}

            Latest User Message:
            {user_input}
            """

            response = await asyncio.to_thread(send_to_gemini, chat, state_context)

            if isinstance(response, dict) and not response.get("success", True):
                print(f"\nAI: {response['message']}")
                continue

            current_response = response
            remaining = config.MAX_TOOL_CALLS
            while current_response and current_response.function_calls:
                replies = []
                for call in current_response.function_calls:
                    if call.name not in CHAT_TOOLS or remaining <= 0:
                        print("AI: That action is unavailable in this demo.")
                        current_response = None
                        break
                    remaining -= 1
                    try:
                        result = await mcp_client.call_tool(call.name, arguments=call.args or {})
                        parsed = json.loads(result.content[0].text)
                    except Exception:
                        parsed = {"success": False, "message": "Directory unavailable."}

                    if parsed.get("success"):
                        data = parsed["data"]
                        if call.name == "get_doctors":
                            update_state(intent="find_doctor", candidate_doctors=data)
                            if len(data) == 1:
                                update_state(doctor_id=data[0]["id"], doctor_name=data[0]["name"])
                        elif call.name == "get_available_slots":
                            update_state(
                                available_slots=data["slots"],
                                appointment_date=data["resolved_date_range"],
                            )
                    replies.append(types.Part.from_function_response(name=call.name, response=parsed))

                if current_response is None:
                    break
                current_response = await asyncio.to_thread(send_to_gemini, chat, replies)
                if isinstance(current_response, dict):
                    print("AI:", format_tool_response(call.name, parsed))
                    current_response = None

            if current_response and current_response.text:
                print(f"\nAI: {current_response.text}")


if __name__ == "__main__":
    asyncio.run(run_chatbot())
