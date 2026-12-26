"""Groq chat completions for the local directory assistant."""

import asyncio
import json

import groq

from .. import config
from ..guardrails.tool_guard import DIRECTORY, allowed as valid_arguments


class ChatError(Exception):
    """Safe to display to the CLI. Never forward provider response bodies."""


def create_client():
    if not config.GROQ_API_KEY:
        raise ChatError("Set GROQ_API_KEY in .env to start the assistant.")
    return groq.AsyncGroq(
        api_key=config.GROQ_API_KEY, timeout=config.AI_REQUEST_TIMEOUT, max_retries=0
    )


def tool_definitions(tools, allowed):
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.inputSchema,
            },
        }
        for tool in tools if tool.name in allowed and tool.name in DIRECTORY
    ]


async def complete(client, messages, tools):
    """Use JSON mode for classification and function calling for directory replies."""
    options = (
        {"response_format": {"type": "json_object"}, "temperature": 0}
        if tools is None
        else {"tools": tools, "tool_choice": "auto", "parallel_tool_calls": False}
    )
    try:
        async with asyncio.timeout(config.AI_REQUEST_TIMEOUT):
            result = await client.chat.completions.create(
                model=config.GROQ_MODEL,
                messages=messages,
                **options,
            )
    except (TimeoutError, groq.APITimeoutError):
        raise ChatError("Groq timed out. Please try again.") from None
    except groq.RateLimitError:
        raise ChatError("Groq rate limit reached. Please try again later.") from None
    except (groq.AuthenticationError, groq.PermissionDeniedError):
        raise ChatError("Check GROQ_API_KEY and model access.") from None
    except groq.APIError:
        raise ChatError("Groq request failed. Check the connection and GROQ_MODEL.") from None

    try:
        choice = result.choices[0]
        if choice.finish_reason in {"length", "content_filter"}:
            raise ChatError("Groq could not complete this response.")
        message = choice.message
        if message.tool_calls:
            calls = [
                {
                    "id": call.id, "type": "function",
                    "function": {"name": call.function.name, "arguments": call.function.arguments},
                }
                for call in message.tool_calls
            ]
            return {"role": "assistant", "content": message.content, "tool_calls": calls}
        if isinstance(message.content, str) and message.content.strip():
            return {"role": "assistant", "content": message.content}
    except (IndexError, AttributeError, TypeError):
        pass
    raise ChatError("Invalid response from Groq.")


def parse_calls(calls, allowed, remaining):
    if not isinstance(calls, list) or len(calls) > min(remaining, config.MAX_TOOL_CALLS):
        raise ChatError("Tool call limit reached. Please narrow your request.")
    parsed = []
    seen = set()
    for call in calls:
        if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
            raise ChatError("Invalid tool request from Groq.")
        name = call["function"].get("name")
        if not isinstance(name, str) or name not in allowed or name not in DIRECTORY:
            raise ChatError("That action is unavailable in this demo.")
        try:
            args = json.loads(call["function"]["arguments"])
        except (TypeError, ValueError, KeyError, RecursionError):
            raise ChatError("Invalid tool arguments from Groq.") from None
        if (
            not valid_arguments(name, args) or not isinstance(call.get("id"), str)
            or not call["id"] or call["id"] in seen
        ):
            raise ChatError("Invalid tool request from Groq.")
        seen.add(call["id"])
        parsed.append((call["id"], name, args))
    return parsed
