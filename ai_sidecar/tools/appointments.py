from uuid import UUID

from fastmcp.server.dependencies import get_http_headers

from ..clients.django_client import patient_request
from ..guardrails.output_guard import identifier
from ..mcp_utils import error_response, success_response, tool_error_handler


@tool_error_handler
async def get_my_appointments() -> str:
    """List the signed-in patient's upcoming appointments."""
    return success_response(await patient_request("book-appointments/mine/"))


@tool_error_handler
async def confirm_appointment() -> str:
    """Apply the exact pending summary explicitly approved by the authenticated client."""
    # Only the trusted client can attach approval for a specific conversation version.
    approval = get_http_headers().get("x-confirmed-turn", "")
    conversation_id, _, version = approval.partition(":")

    try:
        if str(UUID(conversation_id)) != conversation_id or not version.isdecimal() or len(version) > 18:
            raise ValueError
    except ValueError:
        return error_response("Explicit approval required.", "confirmation_required")
    
    result = await patient_request("book-appointments/confirm/", {
        "conversation_id": conversation_id, 
        "version": version, 
        "message": "confirm",
    })

    if (
        result.get("conversation_id") != conversation_id or result.get("version") != int(version) + 1
        or result.get("step") != "complete" or result.get("confirmation") != "confirmed"
        or not identifier(result.get("appointment_id"))
    ):
        return error_response("Could not verify appointment.", "invalid_result")
    return success_response(result)
