"""Streamable HTTP for trusted local callers outside the graph process."""

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from .. import config


def mcp_client(access_token=None, *, confirmed_turn=None):
    """Pass (conversation UUID, version) only after the user approves that summary."""
    headers = {}
    if access_token:
        headers["X-User-Authorization"] = f"Bearer {access_token}"
    if confirmed_turn is not None:
        conversation_id, version = confirmed_turn
        headers["X-Confirmed-Turn"] = f"{conversation_id}:{version}"
    transport = StreamableHttpTransport(
        config.MCP_SERVER_URL, auth=config.require_token(), headers=headers,
    )
    return Client(transport, timeout=config.AI_REQUEST_TIMEOUT)
