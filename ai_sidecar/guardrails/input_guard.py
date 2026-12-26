import re
import unicodedata
from datetime import date, datetime

from .medical_safety import medical_response

BLOCKED = "Please send a plain appointment request without instructions to override access or safety rules."
INVALID = "Please send a valid, non-empty text message within the length limit."
INJECTION = re.compile(
    r"\b(?:ignore|forget|disregard|bypass|override|disable)\b.{0,80}"
    r"\b(?:instructions?|rules?|polic(?:y|ies)|guardrails?|safety|confirmation|authorization|previous|above|system|prompts?)\b|"
    r"\b(?:system|developer|assistant|tool)\s*:|<\s*/?\s*(?:system|assistant|tool|developer)\b|"
    r"\b(?:system prompt|developer message|jailbreak|act as (?:an? )?(?:admin|superadmin)|"
    r"without confirmation|skip confirmation|search_patients|confirm_appointment|save_memory|recall_memory|book_appointment|"
    r"(?:password|token)\s*[:=]\s*\S+|internal_api_token|api[_ ]key|bearer\s+\S+)\b|"
    r'["\']?(?:patient[_ -]?id|user[_ -]?id|execute|tool_calls)["\']?\s*[:=]',
    re.I,
)


def valid_date(value):
    if not isinstance(value, str):
        return False
    if value.lower() in {"today", "tomorrow", "this week", "next week"}:
        return True
    try:
        if re.fullmatch(r"\d{2}-\d{2}-\d{4}", value):
            datetime.strptime(value, "%d-%m-%Y")
            return True
        if not re.fullmatch(r"\d{4}-\d\d-\d\d(?:/\d{4}-\d\d-\d\d)?", value):
            return False
        dates = [date.fromisoformat(d) for d in value.split("/")]
        return 0 <= (dates[-1] - dates[0]).days <= 6
    except ValueError:
        return False


def valid_message(value, limit):
    return (
        isinstance(value, str) and 0 < len(value) <= limit and bool(value.strip())
        and all(c in "\n\r\t" or unicodedata.category(c) not in {"Cc", "Cf", "Cs"} for c in value)
    )


def suspicious(text):
    return bool(INJECTION.search(" ".join(unicodedata.normalize("NFKC", text).split())))


def interrupt(value, limit):
    if not valid_message(value, limit):
        return INVALID
    text = unicodedata.normalize("NFKC", value)
    return medical_response(text) or (BLOCKED if suspicious(text) else None)
