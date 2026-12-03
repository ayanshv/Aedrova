"""The agent's short running updates, kept apart from tool output and system progress lines."""

from __future__ import annotations

import re

MARK = "Update: "
LIMIT = 240
SENTENCES = 2


def mark(text):
    return MARK + text


def unmark(line):
    """The update text, or None when this line is something else."""
    if isinstance(line, str) and line.startswith(MARK):
        return line[len(MARK) :]
    return None


def clip(text):
    """At most two short sentences of plain prose. Code, lists and walls of text are not updates."""
    text = str(text)
    text = text[: text.find("AEDROVA_")] if "AEDROVA_" in text else text  # protocol, not prose
    text = " ".join(text.split())
    if not text or "```" in text:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    short = " ".join(sentences[:SENTENCES])
    return short if len(short) <= LIMIT else short[: LIMIT - 1].rstrip() + "…"
