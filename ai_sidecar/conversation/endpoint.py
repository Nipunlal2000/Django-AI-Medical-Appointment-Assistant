import secrets
from uuid import UUID

from starlette.responses import JSONResponse

from .. import config
from ..guardrails.input_guard import valid_message
from ..memory.service import TIMES
from .graph import build_graph


def register_chat(server, doctors, slots):
    graph = build_graph(doctors, slots)

    @server.custom_route("/internal/chat", methods=["POST"])
    async def chat(request):
        supplied = request.headers.get("authorization", "")
        if not secrets.compare_digest(supplied.encode(), f"Bearer {config.require_token()}".encode()):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        try:
            payload = await request.json()
            UUID(payload["conversation_id"])
            required = {"conversation_id", "message", "checkpoint", "patient", "appointments"}
            if (
                set(payload) - {"preferred_time"} != required
                or not valid_message(payload["message"], config.MAX_MESSAGE_LENGTH)
                or payload.get("preferred_time") not in (*TIMES, None)
                or type(payload["patient"]) is not bool
                or not isinstance(payload["appointments"], list)
                or not isinstance(payload["checkpoint"], dict)
            ):
                raise ValueError
        except (TypeError, AttributeError, ValueError, KeyError, RecursionError):
            return JSONResponse({"error": "Invalid turn"}, status_code=400)
        try:
            outcome = await graph.ainvoke(payload)
        except Exception:
            return JSONResponse({"error": "Turn unavailable"}, status_code=503)
        return JSONResponse({
            "checkpoint": outcome["checkpoint"], "reply": outcome["reply"],
            "execute": outcome.get("execute", False),
            **({"source_id": outcome["source_id"]} if "source_id" in outcome else {}),
        })
