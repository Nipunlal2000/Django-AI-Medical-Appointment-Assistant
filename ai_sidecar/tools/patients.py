from ..clients.django_client import patient_request
from ..mcp_utils import success_response, tool_error_handler


@tool_error_handler
async def get_my_profile() -> str:
    """Get the signed-in patient's own profile."""
    profile = await patient_request("patients/me/")
    return success_response({k: profile[k] for k in ("name", "preferred_doctor")})
