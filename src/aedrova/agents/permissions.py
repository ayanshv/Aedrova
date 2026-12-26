"""Local execution authority. Never grants connector or workspace membership."""

import re
import shlex
from pathlib import Path

MODES = {
    "ask": (
        "Ask for approval",
        "Allow edits, reading and routine checks. Ask before destructive or unfamiliar actions.",
    ),
    "auto": (
        "Approve for me",
        "Work without stopping. Ask only before something destructive, such as deleting files, "
        "discarding Git changes or opening a private file.",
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


# What a person should decide. The build's sandbox is the real boundary: it blocks writes
# outside the project, private files and unlisted network hosts whatever is approved here.
AT_START = r"(?:^|[\s;&|(`'\"/{])"
DESTRUCTIVE = tuple(
    (reason, re.compile(pattern, re.IGNORECASE if "DROP" in pattern else 0))
    for reason, pattern in (
        ("Delete files", AT_START + r"(?:rm|rmdir|unlink|shred|srm|trash)(?=\s|$)"),
        ("Delete files", r"\s-delete\b|\bgit\s[^;&|]*\b(?:rm|clean)\b"),
        (
            "Delete files",
            r"\brmtree\b|\bos\.(?:remove|unlink|rmdir)\b|\.unlink\(|\brm(?:dir)?Sync\b",
        ),
        ("Delete files", r"\bfs(?:\.promises)?\.(?:rm|rmdir|unlink)\b|\brimraf\b|\bRemove-Item\b"),
        ("Erase data", AT_START + r"(?:dd|mkfs\S*|truncate|diskutil|wipefs)(?=\s|$)"),
        ("Erase data", r"\b(?:DROP\s+(?:TABLE|DATABASE|SCHEMA)|TRUNCATE\s+TABLE|DELETE\s+FROM)\b"),
        (
            "Discard Git changes",
            r"\bgit\s[^;&|]*\b(?:reset|restore|checkout|switch|rebase|filter-branch|update-ref)\b"
            r"|\bgit\s[^;&|]*\b(?:stash\s+(?:drop|clear)|branch\s+-[dD]|worktree\s+remove)\b",
        ),
        ("Publish your work", r"\bgit\s[^;&|]*\bpush\b"),
        (
            "Publish your work",
            r"\b(?:npm|pnpm|yarn|bun|cargo|twine|gem)\s+(?:publish|upload|push)\b",
        ),
        ("Use administrator rights", AT_START + r"(?:sudo|su|doas)(?=\s|$)"),
        ("Stop other programs", AT_START + r"(?:kill|pkill|killall|shutdown|reboot)(?=\s|$)"),
        (
            "Change this computer",
            AT_START + r"(?:launchctl|osascript|crontab|defaults|security|chown|csrutil)(?=\s|$)",
        ),
        ("Run a hidden command", AT_START + r"eval(?=\s)|\|\s*(?:\S*/)?(?:ba|z|da)?sh\b"),
    )
)


def destructive(tool, data, project):
    """Why this needs a person, as a short title, or "" when it can simply go ahead."""
    if tool in {"Edit", "Write"}:
        if not automatic(tool, data, project):
            return "Change protected files"
        for change in data.get("changes") or []:
            kind = change.get("kind") if isinstance(change, dict) else None
            if (kind.get("type") if isinstance(kind, dict) else kind) == "delete":
                return "Delete files"
        return ""
    if tool == "RunApp":
        return "" if automatic(tool, data, project) else "Run your app"
    if tool != "Bash":
        return f"Use {tool}"
    if data.get("dangerouslyDisableSandbox") or data.get("reason"):
        return "Run without the usual protection"  # the agent asked to go beyond the sandbox
    from aedrova.agents.allow_rules import SECRET_NAME, unwrap

    command = unwrap(data.get("command"))
    if not command:
        return "Run an unclear command"
    for reason, pattern in DESTRUCTIVE:
        if pattern.search(command):
            return reason
    if "*** Delete File:" in command:
        return "Delete files"
    if any(SECRET_NAME.search(word) for word in re.split(r"[\s'\"=<>;&|()]+", command) if word):
        return "Open a private file"
    return ""


READ_ONLY_GIT = {"status", "diff", "log", "show", "rev-parse", "ls-files"}


def only_reads(command, project):
    """Whether every step just lists or reads the project or this run's own evidence file."""
    from aedrova.agents.allow_rules import READERS, safe_paths, segments_of
    from aedrova.agents.runtime import context_path

    evidence = context_path(Path(project).resolve())
    steps = segments_of(command)
    if not steps:
        return False
    for words in steps:
        program = Path(words[0]).name
        git = program == "git" and len(words) > 1 and words[1] in READ_ONLY_GIT
        if program not in READERS and not git:
            return False
        if any(re.match(r"-o|--output|--pre\b|--hostname-bin", word) for word in words[1:]):
            return False  # the few reader options that write a file or start a program
        # Match the run's own file on both drive-letter and POSIX paths.
        rest = [
            w for w in words
            if not (Path(w) == evidence and Path(w).resolve() == evidence)
        ]
        if not safe_paths(rest, project):
            return False
    return True


def goes_ahead(mode, tool, data, project):
    """Whether the access the person chose lets this happen without asking."""
    if tool == "DelegateBud":
        return False
    if mode == "full":
        return True
    if not project:
        return False
    if mode == "auto":
        return not destructive(tool, data, project)
    return (Path(project).parent / "snapshot-info.json").is_file() and routine_in_copy(
        tool, data, project
    )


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
    if only_reads(command, root):
        return True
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
