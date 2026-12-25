"""Machinery messages, said in words a person can act on."""

import re

GENERIC = "Something went wrong on our side. Try again in a moment."
NO_TOOLS = "This model can’t use tools here. Pick a different model, then send again."

# Exact sentences that have reached chat as replies. Only these are rewritten in messages.
KNOWN = {"Only local function tools are qualified on this route.": NO_TOOLS}

MACHINERY = re.compile(
    r"Traceback|\b\w+(Error|Exception)\b|\bHTTP \d{3}\b|status code \d|\berrno\b|^\s*[\[{]",
    re.IGNORECASE,
)


def plain_error(text):
    """A failure reason for the screen. Sentences written for people pass through."""
    words = str(text or "").strip()
    if words in KNOWN:
        return KNOWN[words]
    return GENERIC if MACHINERY.search(words) else words


def shown_body(message):
    """A chat message's text. What people typed is never rewritten."""
    if message.agent:
        return KNOWN.get(message.body.strip(), message.body)
    return message.body
