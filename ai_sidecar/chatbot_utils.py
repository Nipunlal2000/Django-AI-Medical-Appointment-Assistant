import json
from google.genai.errors import ClientError
from google.genai import types
import logging

logger = logging.getLogger(__name__)

def create_chat(ai_client, gemini_tools, system_instruction):
    try:
        return ai_client.chats.create(
            model="gemini-2.5-flash",
            config=types.GenerateContentConfig(
                tools=gemini_tools,
                system_instruction=system_instruction
            )
        )

    except Exception:
        logger.error("Chat creation failed")
        return None


def send_to_gemini(chat, message):
    try:
        return chat.send_message(message)

    except ClientError as e:
        logger.error("Gemini ClientError")

        error_text = str(e)

        if "RESOURCE_EXHAUSTED" in error_text:
            return {
                "success": False,
                "message": "The AI service is currently busy. Please try again in a minute."
            }

        elif "UNAVAILABLE" in error_text:
            return {
                "success": False,
                "message": "AI service is temporarily unavailable."
            }

        elif "DEADLINE_EXCEEDED" in error_text:
            return {
                "success": False,
                "message": "The request took too long to complete."
            }

        elif "NOT_FOUND" in error_text:
            return {
                "success": False,
                "message": "AI model configuration error."
            }

        elif "UNAUTHENTICATED" in error_text:
            return {
                "success": False,
                "message": "AI service authentication failed."
            }

        elif "PERMISSION_DENIED" in error_text:
            return {
                "success": False,
                "message": "AI service access is unavailable."
            }

        return {
            "success": False,
            "message": "Unable to process your request right now."
        }

    except Exception:
        logger.error("Unexpected Gemini error")

        return {
            "success": False,
            "message": "Something went wrong while processing your request."
        }


def format_tool_response(tool_name: str, parsed_response: dict) -> str:

    if not parsed_response.get("success"):
        return (
            parsed_response.get("message")
            or "Operation failed."
        )

    data = parsed_response.get("data")

    # ----------------------------
    # SEMANTIC SEARCH
    # ----------------------------
    if tool_name == "semantic_search_doctors":

        speciality = data["speciality"]
        doctors = data["doctors"]

        response = (
            f"I found the following available "
            f"{speciality} doctor(s):\n\n"
        )

        for idx, doctor in enumerate(doctors, start=1):

            response += (
                # f"{idx}. "
                f"{doctor['name']} "
                f"({doctor['location']})\n"
            )

        response += (
            "\nWould you like to book an appointment "
            "with one of them?"
        )

        return response

    # ----------------------------
    # GET DOCTORS
    # ----------------------------
    if tool_name == "get_doctors":

        response = "Available doctors:\n\n"

        for doctor in data:

            response += (
                f"- {doctor['name']} "
                f"({doctor['speciality']}) "
                f"- {doctor['location']}\n"
            )

        return response

    # ----------------------------
    # SEARCH PATIENTS
    # ----------------------------
    if tool_name == "search_patients":

        if len(data) == 1:

            return (
                f"Patient found: "
                f"{data[0]['name']} "
                f"(ID: {data[0]['id']})"
            )

        response = "Multiple patients found:\n\n"

        for patient in data:

            response += (
                f"- {patient['id']} - "
                f"{patient['name']}\n"
            )

        response += (
            "\nPlease specify which patient."
        )

        return response

    # ----------------------------
    # AVAILABLE SLOTS
    # ----------------------------
    if tool_name == "get_available_slots":

        response = "Available slots:\n\n"

        for idx, slot in enumerate(data["slots"], start=1):

            response += (
                f"{idx}. "
                f"{slot['start_time']} - "
                f"{slot['end_time']}\n"
            )

        response += (
            "\nPlease choose a slot."
        )

        return response

    # ----------------------------
    # BOOK APPOINTMENT
    # ----------------------------
    if tool_name == "book_appointment":

        return (
            f"Appointment booked successfully.\n\n"
            f"Appointment ID: "
            f"{data['appointment_id']}"
        )

    # ----------------------------
    # MEMORY
    # ----------------------------
    if tool_name == "save_memory":
        return parsed_response["message"]

    if tool_name == "recall_memory":

        if not data:
            return "No relevant memories found."

        response = "Relevant memories:\n\n"

        for item in data:
            response += f"- {item}\n"

        return response

    return json.dumps(
        parsed_response,
        indent=2
    )
