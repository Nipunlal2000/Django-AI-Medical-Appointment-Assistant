import asyncio
import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4
from zoneinfo import ZoneInfo

from ai_sidecar import config
from ai_sidecar.conversation import nodes
from ai_sidecar.conversation.graph import build_graph


def test_doctor_change_invalidates_confirmation_and_old_slot(monkeypatch):
    classify = AsyncMock()
    monkeypatch.setattr(nodes, "classify", classify)
    day = str(datetime.now(ZoneInfo(config.USER_TIMEZONE)).date() + timedelta(days=1))
    candidates = [
        {"id": i, "name": f"Dr Demo {i}", "speciality": "Medicine", "location": "Clinic"}
        for i in (10, 20)
    ]
    doctors = AsyncMock(return_value=json.dumps({"success": True, "data": candidates}))

    async def slots(doctor_id, date):
        assert date == day
        return json.dumps({"success": True, "data": {"slots": [
            {"id": doctor_id + 1, "date": date, "start_time": "10:00:00", "end_time": "10:30:00"}
        ]}})

    graph = build_graph(doctors, slots)
    request = {
        "conversation_id": str(uuid4()), "checkpoint": {"step": "idle"},
        "patient": True, "appointments": [],
    }

    async def turn(message):
        output = await graph.ainvoke({**request, "message": message})
        request["checkpoint"] = output["checkpoint"]
        return output

    async def exercise():
        assert (await turn("book"))["checkpoint"]["step"] == "doctor"
        assert (await turn("1"))["checkpoint"]["doctor_id"] == 10
        await turn("tomorrow")
        first = await turn("1")
        assert first["checkpoint"]["slot"]["id"] == 11
        assert first["checkpoint"]["confirmation"] == "pending"
        second = await turn("doctor 2")
        assert second["checkpoint"]["doctor_id"] == 20
        assert second["checkpoint"]["confirmation"] == "none"
        assert "slot" not in second["checkpoint"]
        assert not (await turn("confirm")).get("execute")
        assert (await turn("1"))["checkpoint"]["slot"]["id"] == 21
        assert (await turn("confirm"))["execute"] is True

    asyncio.run(exercise())
    classify.assert_not_awaited()
