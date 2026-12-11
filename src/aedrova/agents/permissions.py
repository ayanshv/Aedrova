"""Local execution authority. Never grants connector or workspace membership."""

import re
import shlex
from pathlib import Path

MODES = {
    "ask": (
        "Ask for approval",
        "Allow routine edits and checks in the build copy. "
        "Ask for destructive or unfamiliar actions.",
    ),
    "auto": (
        "Approve for me",
        "Automatically approve project edits and bounded test commands; ask for other actions.",
    ),
    "full": (
        "Full access",
        "Run project edits and commands without prompts in the isolated build copy. "
        "Applying or publishing still requires review. Network and secret protections remain.",
    ),
}


def normalize(mode):
    return mode if isinstance(mode, str) and mode in MODES else "ask"


def automatic(tool, data, project):
    """Conservative allowlist, not an LLM's claim that its own action is safe."""
    root = Path(project).resolve()
    if tool in {"Edit", "Write"}:
        paths = data.get("paths") or [data.get("file_path", "")]
        if not paths or not all(isinstance(p, str) and p for p in paths):
            return False
        from aedrova.agents.checkout import excluded

        for name in paths:
            path = Path(name)
            path = (root / path).resolve() if not path.is_absolute() else path.resolve()
            if not path.is_relative_to(root) or excluded(path.relative_to(root)):
                return False
        return True
    if tool == "RunApp":
        # The runner has already refused anything but one plain command inside the project,
        # and it starts it inside the operating system sandbox.
        return isinstance(data.get("command"), str)
    if tool != "Bash" or data.get("dangerouslyDisableSandbox"):
        return False

    command = data.get("command", "")
    if not isinstance(command, str) or re.search(r"[;&|`$<>\n\r]", command):
        return False
    try:
        args = shlex.split(command)
    except ValueError:
        return False
    if not args:
        return False
    prefix = args[:3] == ["python", "-m", "pytest"] or args[:3] == ["python3", "-m", "pytest"]
    if not prefix and args[0] != "pytest":
        return False

    flags = {"-q", "-v", "-vv", "-x", "--disable-warnings", "--strict-markers"}
    for arg in args[3:] if prefix else args[1:]:
        if arg in flags:
            continue
        if arg.startswith("-") or "=" in arg:
            return False
        path = (root / arg.split("::", 1)[0]).resolve()
        if not path.is_relative_to(root):
            return False
    return True


def routine_in_copy(tool, data, project):
    """Recognize bounded operations in the disposable checkout for Ask mode."""
    if tool in {"Edit", "Write"}:
        changes = data.get("changes", [])
        for change in changes:
            kind = change.get("kind", {})
            if not isinstance(kind, dict) or kind.get("type") not in {"add", "update"}:
                return False
            if kind.get("movePath") or kind.get("move_path"):
                return False
        return automatic(tool, data, project)
    if tool == "RunApp":
        return automatic(tool, data, project)
    if tool != "Bash" or data.get("dangerouslyDisableSandbox"):
        return False
    root = Path(project).resolve()
    cwd = data.get("cwd")
    if cwd and (not isinstance(cwd, str) or not Path(cwd).resolve().is_relative_to(root)):
        return False
    command = data.get("command")
    if not isinstance(command, str):
        return False
    try:
        args = shlex.split(command)
        if len(args) == 3 and args[0] in {"/bin/zsh", "/bin/bash", "/bin/sh"} and args[1] == "-c":
            command = args[2]
            args = shlex.split(command)
    except ValueError:
        return False
    patch = re.fullmatch(r"""apply_patch\s+(?:"(?:[^"\\$`]|\\["\\])*"|'[^']*')\s*""", command)
    if patch and len(args) == 2:
        lines = args[1].splitlines()
        if not lines or lines[0] != "*** Begin Patch" or lines[-1] != "*** End Patch":
            return False
        headers = [line for line in lines[1:-1] if line.startswith("*** ")]
        paths = [
            line.split(": ", 1)[1]
            for line in headers
            if re.match(r"^\*\*\* (?:Add|Update) File: ", line)
        ]
        if len(paths) != len([line for line in headers if line != "*** End of File"]):
            return False
        return bool(paths) and automatic("Edit", {"paths": paths}, root)
    if not args or re.search(r"[;&|`$<>\n\r*?~]", command):
        return False
    if automatic("Bash", {"command": command}, root):
        return True
    if args in (["pwd"], ["ls"], ["ls", "-la"], ["ls", "-l"], ["git", "status"], ["git", "diff"]):
        return True
    if args[:2] not in (["node", "--check"], ["node", "--test"], ["bun", "test"]):
        return False
    return bool(args[2:]) and all(
        not arg.startswith("-")
        and Path(arg).suffix in {".js", ".cjs", ".mjs", ".ts"}
        and (root / arg).resolve().is_relative_to(root)
        for arg in args[2:]
    )
