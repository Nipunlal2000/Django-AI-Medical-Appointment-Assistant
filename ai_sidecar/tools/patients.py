from ..clients.django_client import patient_request
from ..mcp_utils import success_response, tool_error_handler


@tool_error_handler
async def get_my_profile() -> str:
    """Get the signed-in patient's own profile."""
    return success_response(await patient_request("patients/me/"))
