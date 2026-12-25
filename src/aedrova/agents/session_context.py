"""One thing a run was pointed at, such as a message chosen with “Build on this”."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ContextItem:
    kind: str  # "message" | "decision" | "file" | "thread"
    ref: str
    channel_id: str
    label: str
    preview: str
    added_at: float
    live: bool = False
