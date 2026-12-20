"""Read the project folder a request names, so Aedrova can create it itself.

Ambiguous requests use the model's decision in agents/decision.py.
"""

import re


def asks_for_standalone_build(text):
    """Recognize short imperative requests that name a new software artifact."""
    return bool(
        re.fullmatch(
            r"(?:please )?(?:build|make|create) (?:me )?an? (?:new |simple |premium )?"
            r"(?:calculator|app|website|web app|desktop app|mobile app|game|"
            r"landing page|dashboard|script)[.!]?",
            " ".join(text.split()),
            re.IGNORECASE,
        )
    )


FOLDER_REQUEST = re.compile(
    r"\b(?:create|make|set\s+up|start|open)\s+(?:a\s+|the\s+)?(?:new\s+)?"
    r"(?:project\s+)?(?:folder|directory|project)\s+"
    r"(?:(?:in|inside|under|on)\s+(?:my\s+)?(?P<where>documents|desktop|home)"
    r"(?:\s+(?:folder|directory))?\s+)?"
    r"(?:called|named)\s+[\"“'‘]?(?P<name>[A-Za-z0-9][\w .-]{0,58}?)[\"”'’]?"
    r"(?:\s+(?:in|inside|on)\s+(?:my\s+)?(?P<after>documents|desktop|home)"
    r"(?:\s+(?:folder|directory))?)?"
    r"(?=\s+(?:and|then|with|in|on|for)\b|\s*[,.;!?]|\s*$)",
    re.IGNORECASE,
)


def requested_project(text):
    """A request that names the project folder to create, e.g. 'create a project folder in my
    documents folder called "Soysee"'. Returns (name, location) or None."""
    match = FOLDER_REQUEST.search(" ".join(str(text or "").split()))
    if not match:
        return None
    name = re.sub(r"[^\w .-]", "", match["name"]).strip(" .-")
    if not name or ".." in name:
        return None
    return name[:60], (match["where"] or match["after"] or "documents").lower()


CONNECTORS = re.compile(r"^(?:[\s,.;:!?]|and|then|also|please|now|ok|okay|so)+", re.IGNORECASE)
OPEN_REQUEST = re.compile(
    r"\b(?:open|show|reveal|launch)\b[^.?!]*\b(?:locally|on my (?:computer|mac|machine)|"
    r"in (?:finder|vs\s*code|my editor)|folder)\b",
    re.IGNORECASE,
)


def without_folder_request(text):
    """The message with the 'create a folder called X in Documents' clause taken out."""
    value = " ".join(str(text or "").split())
    match = FOLDER_REQUEST.search(value)
    if not match:
        return value
    rest = (value[: match.start()] + " " + value[match.end() :]).strip()
    # "create a project folder ..." leaves a dangling verb or connector at the start.
    rest = re.sub(r"^(?:ok(?:ay)?[,\s]+)?(?:now[,\s]+)?", "", rest, flags=re.IGNORECASE)
    return CONNECTORS.sub("", rest).strip()


def only_makes_a_folder(text):
    """True when creating the folder (and perhaps opening it) is the whole request."""
    rest = OPEN_REQUEST.sub("", without_folder_request(text))
    rest = re.sub(
        r"[\s,.;:!?]|\b(?:and|then|also|please|it|there|for me|thanks|thank you)\b", "", rest
    )
    return not rest.strip()


def wants_folder_opened(text):
    return bool(OPEN_REQUEST.search(str(text or "")))
