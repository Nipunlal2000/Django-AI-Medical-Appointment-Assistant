import httpx
from fastmcp.server.dependencies import get_http_headers

from .. import config


class DjangoError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


async def _request(path, authorization, payload=None):
    try:
        async with httpx.AsyncClient(
            base_url=config.DJANGO_API_URL, timeout=config.AI_REQUEST_TIMEOUT,
            headers={"Authorization": authorization}, trust_env=False,
        ) as client:
            if payload is None:
                response = await client.get(path)
            else:
                response = await client.post(path, json=payload)
            response.raise_for_status()
            return response.json()["data"]
    except httpx.TimeoutException:
        raise DjangoError("timeout", "Django request timed out.") from None
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code in (401, 403):
            raise DjangoError("unauthorized", "Patient authorization required.") from None
        if code == 404:
            raise DjangoError("not_found", "Resource unavailable.") from None
        if code == 409:
            raise DjangoError("conflict", "Review the current appointment before retrying.") from None
        if code == 400:
            raise DjangoError("invalid_request", "Invalid request.") from None
        raise DjangoError("unavailable", "Django service unavailable.") from None
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        raise DjangoError("unavailable", "Could not verify Django response.") from None


async def fetch_directory(resource):
    if resource not in {"doctors", "availability-slots"}:
        raise ValueError("Unsupported directory resource")
    return await _request(f"internal/{resource}/", f"Bearer {config.require_token()}")


async def patient_request(path, payload=None):
    if payload is None:
        if path not in {"patients/me/", "book-appointments/mine/", "preferences/"}:
            raise ValueError("Unsupported patient resource")
    elif path == "preferences/":
        if set(payload) != {"period"}:
            raise ValueError("Unsupported preference")
    elif path != "book-appointments/confirm/" or set(payload) != {"message", "conversation_id", "version"}:
        raise ValueError("Unsupported patient action")
    # The service credential never grants access to a patient account.
    auth = get_http_headers().get("x-user-authorization", "")
    if not auth.startswith("Bearer ") or not auth[7:].strip():
        raise DjangoError("unauthorized", "Patient authorization required.")
    return await _request(path, auth, payload)
