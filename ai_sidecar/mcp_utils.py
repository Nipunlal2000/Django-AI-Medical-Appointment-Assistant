from functools import wraps
import json
import logging

from .clients.django_client import DjangoError

logger = logging.getLogger(__name__)


def success_response(data=None, message=None):
    return json.dumps({"success": True, "message": message, "data": data, "error_code": None})


def error_response(message, code="not_found"):
    return json.dumps({"success": False, "message": message, "data": None, "error_code": code})


def tool_error_handler(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        try:
            return await func(*args, **kwargs)
        except DjangoError as exc:
            return error_response(str(exc), exc.code)
        except Exception:
            logger.error("MCP tool failed: %s", func.__name__)
            return error_response("Internal server error.", "internal_error")

    return wrapper
