import asyncio
from functools import wraps
from inspect import signature
import json
import logging

from . import config
from .clients.django_client import DjangoError
from .guardrails.tool_guard import DIRECTORY, PATIENT_TOOLS, allowed

logger = logging.getLogger(__name__)


def success_response(data=None, message=None):
    return json.dumps({"success": True, "message": message, "data": data, "error_code": None})


def error_response(message, code="not_found"):
    return json.dumps({"success": False, "message": message, "data": None, "error_code": code})


def tool_error_handler(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        try:
            if func.__name__ in DIRECTORY | PATIENT_TOOLS:
                try:
                    arguments = signature(func).bind(*args, **kwargs).arguments
                except TypeError:
                    return error_response("Invalid tool arguments.", "invalid_request")
                if not allowed(func.__name__, arguments):
                    return error_response("Invalid tool arguments.", "invalid_request")
                if config.MAX_TOOL_CALLS < 1:
                    return error_response("Tool limit reached.", "limit")
                async with asyncio.timeout(config.AI_REQUEST_TIMEOUT):
                    return await func(*args, **kwargs)
            # Local maintenance helpers are never registered with FastMCP.
            if func.__name__ in {"build_semantic_index", "build_intent_index", "semantic_search_doctors"}:
                return await func(*args, **kwargs)
            return error_response("Tool not allowed.", "forbidden")
        except TimeoutError:
            return error_response("Tool timed out.", "timeout")
        except DjangoError as exc:
            return error_response(str(exc), exc.code)
        except Exception:
            logger.error("MCP tool failed: %s", func.__name__)
            return error_response("Internal server error.", "internal_error")

    return wrapper
