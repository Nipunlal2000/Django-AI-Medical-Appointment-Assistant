import secrets

from starlette.responses import JSONResponse

from .. import config
from .graph import build_graph


def register_chat(server, doctors, slots):
    graph = build_graph(doctors, slots)

    @server.custom_route("/internal/chat", methods=["POST"])
    async def chat(request):
        supplied = request.headers.get("authorization", "")
        if not secrets.compare_digest(supplied.encode(), f"Bearer {config.require_token()}".encode()):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        payload = await request.json()
        # Do not accept graph routing or execution flags in the transport contract.
        turn = {key: payload[key] for key in (
            "conversation_id", "message", "checkpoint", "patient", "appointments"
        )}
        outcome = await graph.ainvoke(turn)
        return JSONResponse({
            "checkpoint": outcome["checkpoint"], "reply": outcome["reply"],
            "execute": outcome.get("execute", False),
        })
