"""Run the authenticated CLI with python -m ai_sidecar.assistant [--conversation UUID]."""

import argparse
import asyncio
from getpass import getpass
from uuid import UUID

import httpx

from . import config
from .guardrails.input_guard import interrupt
from .guardrails.medical_safety import URGENT


async def run_chatbot(conversation_id=None):
    token = getpass("Django access token: ").strip()
    if not token:
        raise SystemExit("A Django JWT access token is required.")
    version = None
    print("Try visiting hours, search doctors for skin, remember morning appointments or show preferences.")
    print("Type book, doctors, cancel appointment, reschedule appointment or exit.")
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"}, timeout=config.AI_REQUEST_TIMEOUT + 10,
        trust_env=False,
    ) as client:
        while True:
            message = (await asyncio.to_thread(input, "You: ")).strip()
            if message.lower() == "exit":
                break
            if not message:
                continue
            # Always display urgent guidance even if the server is down or the turn is stale.
            urgent = interrupt(message, config.MAX_MESSAGE_LENGTH) == URGENT
            if urgent:
                print("Assistant:", URGENT)
            payload = {"message": message}
            if conversation_id:
                payload["conversation_id"] = str(conversation_id)
            if version is not None:
                payload["version"] = version
            try:
                response = await client.post(config.DJANGO_API_URL + "chat/", json=payload)
                if response.status_code == 409:
                    version = None
                    print("Conversation changed. Type resume to review it.")
                    continue
                if response.status_code in {401, 403, 404}:
                    print("Check your access token and conversation ID.")
                    return
                response.raise_for_status()
                turn = response.json()
            except (httpx.HTTPError, ValueError):
                print("Could not verify this turn. Type resume to check before retrying.")
                continue
            if not conversation_id:
                conversation_id = turn["conversation_id"]
                print(f"Conversation ID: {conversation_id}")
            version = turn["version"]
            if not urgent:
                print("Assistant:", turn["reply"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--conversation", type=UUID)
    asyncio.run(run_chatbot(parser.parse_args().conversation))
