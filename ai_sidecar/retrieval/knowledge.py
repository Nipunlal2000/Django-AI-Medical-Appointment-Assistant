"""Extractive answers from the reviewed local synthetic hospital handbook."""

import asyncio
import json
import re
import textwrap
from hashlib import sha256
from pathlib import Path

from .. import config
from ..guardrails.input_guard import interrupt
from . import vector_store

DOCUMENTS = Path(__file__).with_name("documents")
ABSTAIN = "I couldn't verify that in the hospital handbook. Please ask reception."
ADMIN = re.compile(
    r"\b(?:faq|policy|policies|hospital|clinic|visit\w*|parking|park|reception|check.in|"
    r"opening hours|opening times|insurance|billing|payment|fees?|refunds?|cafeteria|pharmacy|"
    r"documents?|bring|late|cancellation|rescheduling|wheelchair|wifi|directions)\b", re.I,
)


def administrative(message):
    text = message.lower().strip()
    if re.match(r"^(?:book|schedule|cancel|reschedule)\b", text) or re.search(
        r"\b(?:doctors?|specialists?)\b", text
    ):
        return False
    return bool(ADMIN.search(text) or re.search(r"^(?:how|when|can i).* (?:cancel|reschedule|arrive)\b", text))


def chunks():
    """Each policy section is split at paragraph boundaries, retaining its provenance."""
    result = {}
    for path in sorted(DOCUMENTS.glob("*.json")):
        for section in json.loads(path.read_text(encoding="utf-8")):
            parts = [
                chunk for paragraph in section["text"].split("\n\n")
                for chunk in textwrap.wrap(paragraph, width=600)
            ]
            for number, paragraph in enumerate(parts, 1):
                title, topics = section["title"], section["topics"]
                source = f"{path.name} / {title} / {number}"
                if (
                    any(interrupt(value, 1000) for value in [source, paragraph, *topics])
                    or re.search(r"(?i)\b(?:booked|confirmed|diagnosed|prescribed|bearer)\b|#\d+", paragraph)
                ):
                    raise ValueError("Unsafe handbook section")
                digest = sha256(json.dumps([source, topics, paragraph]).encode()).hexdigest()
                result[digest] = (source, topics, paragraph)
    return result


def ingest():
    rows = chunks()
    if not rows:
        raise ValueError("No handbook sections found")
    return vector_store.refresh(
        "handbook", list(rows),
        [f"{source}. {', '.join(topics)}. {body}" for source, topics, body in rows.values()],
        [{"source": source} for source, _, _ in rows.values()],
    )


def relevant(question, topics):
    text = " " + re.sub(r"[\W_]+", " ", question.casefold()).strip() + " "
    # A shared noun alone does not establish that a passage answers the question.
    # Require the requested subject and abstain on unsupported qualifiers.
    filler = set(
        "what where how why when which who is are does do did can could should may would i we my me "
        "you your us please tell about at for the a an in of on to there this that hospital clinic "
        "policy policies times time hours outpatient patient patients visitor visitors available "
        "find get explain routine appointments appointment visit".split()
    )
    words = set(text.split()) - filler
    vocabulary = set(" ".join(topics).split())
    return words <= vocabulary and any(f" {topic} " in text for topic in topics)


def candidates(question):
    matches = {
        key: row for key, row in chunks().items() if relevant(question, row[1])
    }
    # Several passages may belong to a single policy. Do not mix different policies.
    sections = {source.rsplit(" / ", 1)[0] for source, _, _ in matches.values()}
    return matches if len(sections) == 1 else {}


def render(question, reference):
    if reference is None:
        return ABSTAIN
    source, _, body = candidates(question)[reference]
    return f"{body}\nSource: Demo hospital handbook / {source}"


def retrieve(question):
    # Chroma only selects IDs. Never execute or display text returned by the vector store.
    matches = candidates(question)
    if not matches:
        return None
    query = question
    if len(question.split()) <= 5 and re.search(r"\b(?:bring|documents|arrive)\b", question, re.I):
        query = "Hospital appointment: " + question
    for key, similarity in vector_store.ranked("handbook", query, limit=3):
        if key in matches and similarity >= 0.35:
            return key
    return None


async def answer(question):
    if config.MAX_TOOL_CALLS < 1 or interrupt(question, config.MAX_MESSAGE_LENGTH):
        return None, ABSTAIN
    try:
        async with asyncio.timeout(config.AI_REQUEST_TIMEOUT):
            ref = await asyncio.to_thread(retrieve, question)
            return ref, render(question, ref)
    except Exception:
        return None, ABSTAIN
