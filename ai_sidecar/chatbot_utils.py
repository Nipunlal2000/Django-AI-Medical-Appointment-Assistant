def format_tool_response(tool_name, result):
    """Show verified directory results if the provider fails on the follow-up."""
    
    if not result.get("success"):
        return result.get("message") or "Directory unavailable."
    
    if tool_name == "get_doctors":
        lines = [
            f"- {doctor['name']} ({doctor['speciality']}) - {doctor['location']}"
            for doctor in result["data"]
        ]
        return "Available doctors:\n" + "\n".join(lines)
    
    if tool_name == "get_available_slots":
        lines = [
            f"{i}. {slot.get('date', '')} {slot['start_time']} - {slot['end_time']}"
            for i, slot in enumerate(result["data"]["slots"], start=1)
        ]
        return "Available slots:\n" + "\n".join(lines)
    
    return "That action is unavailable in this demo."
