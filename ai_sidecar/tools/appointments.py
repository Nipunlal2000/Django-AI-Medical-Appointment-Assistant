from fastmcp.server.dependencies import get_http_headers

from ..clients.django_client import patient_request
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

    if not conversation_id or not version.isdecimal():
        return error_response("Explicit approval required.", "confirmation_required")
    
    result = await patient_request("book-appointments/confirm/", {
        "conversation_id": conversation_id, 
        "version": version, 
        "message": "confirm",
    })

    return success_response(result)
