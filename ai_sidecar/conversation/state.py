from typing import TypedDict


class Checkpoint(TypedDict, total=False):
    step: str
    intent: str
    action: str
    confirmation: str
    candidate_doctors: list[dict]
    doctor_id: int
    doctor_name: str
    date: str
    available_slots: list[dict]
    slot: dict
    original: dict
    choices: list[dict]
    appointment_id: int


class Turn(TypedDict, total=False):
    # Only checkpoint is persisted, keyed by the Django conversation UUID.
    conversation_id: str
    checkpoint: Checkpoint
    message: str
    patient: bool
    preferred_time: str | None
    appointments: list[dict]
    event: dict
    route: str
    reply: str
    execute: bool
    source_id: str | None
