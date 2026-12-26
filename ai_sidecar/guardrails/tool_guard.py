"""Only directory lookups can originate from language-model decisions."""

import asyncio
import json

from .. import config
from .input_guard import interrupt, suspicious, valid_date, valid_message
from .output_guard import FAILURE, NO_MATCH, directory_rows

DIRECTORY = {"get_doctors", "get_available_slots", "semantic_search_doctors"}
PATIENT_TOOLS = {"get_my_profile", "get_my_appointments", "confirm_appointment", "save_memory", "recall_memory"}


def allowed(name, args):
    if not isinstance(args, dict):
        return False
    if name == "semantic_search_doctors":
        return (
            args.keys() <= {"query", "speciality", "location", "date_query"}
            and not interrupt(args.get("query"), config.MAX_MESSAGE_LENGTH)
            and allowed("get_doctors", {k: args.get(k) for k in ("speciality", "location")})
            and (args.get("date_query") is None or valid_date(args["date_query"]))
        )
    if name == "get_doctors":
        return args.keys() <= {"speciality", "location"} and all(
            v is None or (valid_message(v, 100) and not suspicious(v)) for v in args.values()
        )
    if name == "get_available_slots":
        doctor = args.get("doctor_id")
        return (
            args.keys() == {"doctor_id", "date_query"} and type(doctor) is int
            and 0 < doctor < 2**63 and valid_date(args["date_query"])
        )
    if name in {"save_memory", "recall_memory"}:
        field = "query" if name == "recall_memory" else "memory_text"
        return args.keys() == {field} and not interrupt(args[field], config.MAX_MESSAGE_LENGTH)
    return name in PATIENT_TOOLS and not args


def guarded_directory(doctors, slots):
    """One budget per graph turn, shared by doctor and slot lookups."""
    remaining = config.MAX_TOOL_CALLS

    async def lookup(name, function, args):
        nonlocal remaining
        failed = {"success": False, "message": FAILURE}
        if remaining <= 0 or name not in DIRECTORY or not allowed(name, args):
            return failed
        remaining -= 1
        try:
            async with asyncio.timeout(config.AI_REQUEST_TIMEOUT):
                result = json.loads(await function(*args.values()))
            if result.get("success") is not True:
                if result.get("error_code") == "not_found":
                    return {"success": False, "message": NO_MATCH}
                return failed
            if name == "semantic_search_doctors":
                return {"success": True, "data": directory_rows("get_doctors", result["data"]["doctors"])}
            return {"success": True, "data": directory_rows(name, result["data"])}
        except Exception:
            # Neither provider diagnostics nor unverified tool prose belong in chat.
            return failed

    async def get_doctors(speciality, location, query=None, date_query=None):
        if query:
            from ..tools.doctors import semantic_search_doctors
            return await lookup("semantic_search_doctors", semantic_search_doctors, {
                "query": query, "speciality": speciality, "location": location, "date_query": date_query,
            })
        return await lookup("get_doctors", doctors, {"speciality": speciality, "location": location})

    async def get_slots(doctor_id, day):
        return await lookup("get_available_slots", slots, {"doctor_id": doctor_id, "date_query": day})

    return get_doctors, get_slots
