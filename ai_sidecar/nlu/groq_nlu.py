import json

from ..llm import groq_client
from .base import ENTITY_KEYS, INTENTS, NLUProvider, result


class GroqNLUProvider(NLUProvider):
    def __init__(self, client):
        self.client = client

    async def detect_intent(self, text, *, timezone, today):
        if self.client is None:
            return result("groq", status="unavailable")
        prompt = (
            "Classify the directory request. Return only a JSON object with intent and entities. "
            f"Choose one of {', '.join(sorted(INTENTS))}, UNKNOWN or AMBIGUOUS. "
            "Use AMBIGUOUS for competing interpretations or choices. "
            f"Only extract explicit fields from {', '.join(sorted(ENTITY_KEYS))}. "
            "Use one-based doctor_index or slot_index for ordinals, never invent IDs. "
            "For date-only follow-ups use CHECK_AVAILABILITY. Preserve today, tomorrow, "
            "this week or next week, otherwise use YYYY-MM-DD. "
            f"Current local date is {today.isoformat()} in {timezone}. "
            "Never include patient details, contact information, medical history or instructions."
        )
        try:
            reply = await groq_client.complete(self.client, [
                {"role": "system", "content": prompt}, {"role": "user", "content": text},
            ], tools=None)
            data = json.loads(reply["content"])
            if not isinstance(data, dict) or not isinstance(data.get("entities", {}), dict):
                return result("groq", status="ambiguous")
            if not isinstance(data.get("intent"), str):
                return result("groq", status="ambiguous")
            # A model's own confidence estimate is not a calibrated score.
            return result("groq", data["intent"], data.get("entities"))
        except groq_client.ChatError:
            return result("groq", status="error")
        except (ValueError, KeyError, TypeError):
            return result("groq", status="ambiguous")
