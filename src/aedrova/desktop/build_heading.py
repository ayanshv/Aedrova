"""The line above the Build composer: about this person and their project, new each session."""

import re
from pathlib import Path

BOTH = (
    "What’s next for {project}, {name}?",
    "Where should we take {project}, {name}?",
    "Ready to pick up {project}, {name}?",
)
PROJECT = (
    "What should {project} do next?",
    "What’s missing from {project}?",
    "Let’s move {project} forward.",
)
NAME = (
    "What are we building, {name}?",
    "Where do we start, {name}?",
    "What’s the idea, {name}?",
)
PLAIN = ("What are we building?", "Where do we start?", "What’s the idea?")
KEY = "build/heading"


def first_name(window):
    words = str(window.display_name() or "").split()
    if not words or "@" in words[0]:  # an email address is not a name
        return ""
    return words[0][:16]


def project_title(folder):
    """premium-calculator-5 reads as Premium calculator. An unnamed folder has no title."""
    if not folder:
        return ""
    name = re.sub(r"[-_\s]+", " ", re.sub(r"[-_]\d+$", "", Path(folder).name)).strip()
    if not name or name.lower() == "new project":
        return ""
    name = name[:1].upper() + name[1:]
    return name if len(name) <= 24 else name[:23].rstrip() + "…"


def lines(name, project):
    """Everything that can be said with what is known, mixed so neighbours differ in kind."""
    if name and project:
        groups = (BOTH, PROJECT, NAME)
    elif name or project:
        groups = (NAME if name else PROJECT,)
    else:
        groups = (PLAIN,)
    return [
        line.format(name=name, project=project) for row in zip(*groups, strict=True) for line in row
    ]


def turn(window):
    """Move to the next line, remembered so the next session opens on a different one."""
    try:
        value = int(window.settings.value(KEY, -1)) + 1
    except (TypeError, ValueError):
        value = 0
    window.settings.setValue(KEY, value)
    return value


def heading(window, value):
    from aedrova.desktop.projects import binding

    choices = lines(first_name(window), project_title(binding(window).get("folder")))
    return choices[value % len(choices)]
