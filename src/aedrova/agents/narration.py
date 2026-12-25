"""The agent's short running updates, kept apart from tool output and system progress lines."""

from __future__ import annotations

import html
import re

MARK = "Update: "
LIMIT = 240
SENTENCES = 2
# Source tags the agent cites for Aedrova's checks, such as (message:<id>) or [meeting:<id>].
# They prove the plan; a person reading along has no use for them. A tag cut off by the
# length limit runs to the end of the line, so it goes too.
CITATION = re.compile(
    r"\s*[(\[]\s*(?:message|meeting|file|chat|channel|thread|doc|document|project|source)"
    r"\s*[:#][^)\]]*(?:[)\]]|$)",
    re.IGNORECASE,
)
CODE = re.compile(r"`([^`\n]+)`")
# The same faces the review panel sets code in, slightly smaller so it sits in the line.
CODE_HTML = (
    "<code style=\"font-family:'SF Mono','Menlo','Cascadia Mono','Consolas',monospace;"
    ' font-size:92%">\\1</code>'
)


def typed(text):
    """Words still arriving, without source tags or the start of one."""
    text = CITATION.sub("", text)
    start = max(text.rfind("["), text.rfind("("))
    return text[:start].rstrip() if start >= 0 and not re.search(r"[)\]]", text[start:]) else text


def mark(text):
    return MARK + text


def unmark(line):
    """The update text, or None when this line is something else."""
    if isinstance(line, str) and line.startswith(MARK):
        return line[len(MARK) :]
    return None


def acknowledgement(project=""):
    """The first line, shown the moment a request is accepted, before any model has answered.

    It says what is genuinely about to happen, so it is never a guess about the answer.
    """
    where = f" and the connected project “{project}”" if project else ""
    return f"Got it. I'm reading your request{where}, then I'll decide how to help."


def clip(text):
    """At most two short sentences of plain prose. Code, lists and walls of text are not updates."""
    text = str(text)
    text = text[: text.find("AEDROVA_")] if "AEDROVA_" in text else text  # protocol, not prose
    text = " ".join(CITATION.sub("", text).split())
    if not text or "```" in text:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    short = " ".join(sentences[:SENTENCES])
    return short if len(short) <= LIMIT else short[: LIMIT - 1].rstrip() + "…"


def story(updates):
    """What the agent said as it went, each thing once, in the order it was said."""
    told, seen = [], set()
    for update in updates:
        line = " ".join(str(update).split())
        if line and line.casefold() not in seen:
            seen.add(line.casefold())
            told.append(line)
    return told


def rich(text):
    """An update as safe rich text: file names and commands in `backticks` read as code."""
    return CODE.sub(CODE_HTML, html.escape(str(text), quote=False))
