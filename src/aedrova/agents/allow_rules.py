"""Always allow: remembering a kind of action for one project, never a blank cheque.

A rule is a shape, not the exact text: the program (and for build tools its subcommand) of
each step in a command, or "edits inside the build copy". It only ever covers a short list of
ordinary programs, never one that can reach the network, delete, escalate or run arbitrary
code, and a remembered file reader still cannot look outside the project or at secrets.
Anything that does not fit still asks.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path, PureWindowsPath

SHELLS = {"zsh", "bash", "sh"}

# Programs that read or list. They need no subcommand, but every path they are given is checked.
READERS = {
    "rg", "grep", "ls", "pwd", "cat", "head", "tail", "wc", "sort", "uniq", "stat", "file",
    "tree", "diff", "echo", "printf", "test", "which",
}  # fmt: skip

# Build and test tools, with the subcommands that may be remembered. "run" keeps its script.
SUBCOMMANDS = {
    "git": {"status", "diff", "log", "show", "branch", "rev-parse", "ls-files"},
    "npm": {"test", "run", "ls", "list", "ci"},
    "pnpm": {"test", "run", "ls", "list"},
    "yarn": {"test", "run", "list"},
    "bun": {"test", "run"},
    "cargo": {"test", "build", "check", "clippy", "fmt"},
    "go": {"test", "build", "vet"},
    "swift": {"build", "test"},
    "make": None,
    "pytest": None,
    "ruff": None,
    "tsc": None,
    "eslint": None,
    "vitest": None,
    "jest": None,
}  # fmt: skip

SECRET_NAME = re.compile(
    r"(^|/)(\.env[^/]*|id_[a-z0-9]+|[^/]*\.pem|credentials|\.netrc)$|\.ssh|\.aws"
)
SEGMENT_BREAK = re.compile(r"&&|\|\||;|\|")
FORBIDDEN_CHARACTERS = re.compile(r"[`$<>\n\r]")


def unwrap(command):
    """The command the shell would run, from the `/bin/zsh -c '…'` Codex wraps it in."""
    if not isinstance(command, str) or not command.strip():
        return None
    try:
        args = shlex.split(command)
    except ValueError:
        return None
    if len(args) >= 3 and Path(args[0]).name in SHELLS and args[1] in {"-c", "-lc"}:
        return args[2]
    return command


def segments_of(command):
    """Each step of a command as a list of words, or None when any step is unclear or risky."""
    inner = unwrap(command)
    if not inner or FORBIDDEN_CHARACTERS.search(inner):
        return None
    steps = []
    for part in SEGMENT_BREAK.split(inner):
        try:
            words = shlex.split(part)
        except ValueError:
            return None
        if not words:
            return None
        steps.append(words)
    return steps


def shape(words):
    """{"program", "sub"} for one step, or None when that step cannot be remembered."""
    program = Path(words[0]).name
    if program in READERS:
        return {"program": program, "sub": ""}
    if program in {"python", "python3"}:
        if len(words) >= 3 and words[1] == "-m" and re.fullmatch(r"[\w.]+", words[2]):
            return {"program": program, "sub": "-m " + words[2]}
        if len(words) >= 2 and re.fullmatch(r"[\w./-]+\.py", words[1]) and ".." not in words[1]:
            return {"program": program, "sub": words[1]}
        return None
    if program == "node":
        if len(words) >= 2 and re.fullmatch(r"[\w./-]+\.(?:c|m)?js", words[1]):
            return {"program": program, "sub": words[1]}
        return None
    if program in SUBCOMMANDS:
        allowed = SUBCOMMANDS[program]
        if allowed is None:
            return {"program": program, "sub": ""}
        first = next((word for word in words[1:] if not word.startswith("-")), None)
        if first not in allowed:
            return None
        if first == "run":
            script = [word for word in words[1:] if not word.startswith("-")][1:2]
            return {"program": program, "sub": "run " + script[0]} if script else None
        return {"program": program, "sub": first}
    return None


def looks_absolute(value):
    """True for a path that starts outside the project on any system, not just this one.

    On Windows "/etc/passwd" has no drive, so Path calls it relative; it still points at the
    root of the drive, outside the project.
    """
    return (
        value.startswith(("/", "\\"))
        or PureWindowsPath(value).drive != ""
        or Path(value).is_absolute()
    )


def safe_paths(words, project=None):
    """Whether no argument points outside the project or at a secret."""
    root = Path(project).resolve() if project is not None else None
    for word in words[1:]:
        if word.startswith("-") and "=" not in word:
            continue
        value = word.split("=", 1)[1] if word.startswith("-") else word
        if SECRET_NAME.search(value):
            return False
        if value.startswith("~") or ".." in Path(value).parts:
            return False
        if looks_absolute(value):
            if root is None or not Path(value).resolve().is_relative_to(root):
                return False
    return True


def rule_for(tool, data):
    """The rule a click on Always allow would remember, or None when this cannot be."""
    if tool in {"Edit", "Write"}:
        return {"kind": "edit"}
    if tool != "Bash":
        return None
    steps = segments_of((data or {}).get("command"))
    if not steps:
        return None
    shapes = [shape(words) for words in steps]
    if any(item is None for item in shapes) or not all(safe_paths(w) for w in steps):
        return None
    return {"kind": "command", "segments": shapes}


def matches(stored, tool, data, project=None):
    """Whether a remembered rule already covers this action. Anything doubtful says no."""
    if not isinstance(stored, list):
        return False
    rules = [rule for rule in stored if isinstance(rule, dict)]
    if tool in {"Edit", "Write"}:
        if project is None or not any(rule.get("kind") == "edit" for rule in rules):
            return False
        from aedrova.agents.permissions import automatic

        return automatic("Edit", data or {}, project)
    if tool != "Bash":
        return False
    steps = segments_of((data or {}).get("command"))
    if not steps:
        return False
    known = []
    for rule in rules:
        if rule.get("kind") == "command" and isinstance(rule.get("segments"), list):
            known += [item for item in rule["segments"] if isinstance(item, dict)]
    for words in steps:
        current = shape(words)
        if current is None or current not in known or not safe_paths(words, project):
            return False
    return True


def describe_rules(stored):
    """One plain line for each remembered rule, for the person to read and revoke."""
    lines = []
    for rule in stored if isinstance(stored, list) else []:
        if not isinstance(rule, dict):
            continue
        if rule.get("kind") == "edit":
            lines.append("Edit files in the build copy")
        elif rule.get("kind") == "command" and isinstance(rule.get("segments"), list):
            items = [s for s in rule["segments"] if isinstance(s, dict) and s.get("program")]
            subs = [s for s in items if s.get("sub")]
            if len(items) == 1 and subs:
                lines.append(f"Run {items[0]['program']} {items[0]['sub']}")
            elif items:
                lines.append("Run " + ", ".join(dict.fromkeys(s["program"] for s in items)))
    return lines
