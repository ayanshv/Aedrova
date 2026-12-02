"""Rules for running the agent's app. Pure functions, so every rule can be tested without a window.

The agent never gets a shell outside its own sandbox. It asks Aedrova to start one command in
the project folder, and Aedrova starts it inside an operating system sandbox that keeps
credentials unreadable, writes inside the project and temporary folders, and the network on this
computer only. Where no such sandbox exists (Windows today), running the app is refused.
"""

import os
import re
import shlex
import sys
from pathlib import Path

ACTIONS = {"start", "stop", "status", "logs", "screenshot"}
MAX_COMMAND = 400
MAX_LOG_LINES = 200
START_WAIT = 8  # seconds to let a server or window come up before reporting
SANDBOX = "/usr/bin/sandbox-exec"

# Commands that are not "run my app": they download, install, escalate or touch other programs.
FORBIDDEN_PROGRAMS = {
    "sudo",
    "su",
    "doas",
    "curl",
    "wget",
    "ssh",
    "scp",
    "sftp",
    "nc",
    "ncat",
    "telnet",
    "ftp",
    "rm",
    "rmdir",
    "dd",
    "mkfs",
    "chmod",
    "chown",
    "kill",
    "killall",
    "pkill",
    "launchctl",
    "osascript",
    "defaults",
    "security",
    "git",
    "gh",
    "sh",
    "bash",
    "zsh",
    "fish",
    "eval",
    "exec",
}
SHELL_SYNTAX = re.compile(r"[;&|`$<>\n\r(){}]")


class Refusal(Exception):
    """Something the runner will not do in any access mode. The message is for the person."""


def available():
    """True where the app can be run inside a sandbox. Windows has none yet."""
    return sys.platform == "darwin" and os.access(SANDBOX, os.X_OK)


def unavailable_reason():
    if sys.platform == "win32":
        return "Running your app from the agent is not available on Windows yet."
    return "Running your app from the agent needs the macOS sandbox, which is not available here."


def check_command(command, project):
    """Return the command as a list of arguments, or raise Refusal."""
    if not isinstance(command, str) or not command.strip() or len(command) > MAX_COMMAND:
        raise Refusal("Give one short command that starts your app, such as `npm run dev`.")
    if SHELL_SYNTAX.search(command):
        raise Refusal("Run one command at a time, without pipes, chains or redirects.")
    try:
        args = shlex.split(command)
    except ValueError:
        raise Refusal("That command has an unclosed quote.") from None
    program = Path(args[0]).name.lower().removesuffix(".exe")
    if program in FORBIDDEN_PROGRAMS:
        raise Refusal(f"`{program}` cannot be used to start your app.")
    root = Path(project).resolve()
    for arg in args[1:]:
        if arg.startswith("-"):
            continue
        candidate = Path(arg)
        if candidate.is_absolute() and not candidate.resolve().is_relative_to(root):
            raise Refusal("Paths in the command must be inside your project folder.")
        if ".." in candidate.parts:
            raise Refusal("Paths in the command must stay inside your project folder.")
    return args


def scrubbed_environment(base):
    """Only the variables an app needs to start. No tokens, keys or session variables."""
    keep = {"HOME", "USER", "LOGNAME", "PATH", "LANG", "LC_ALL", "TMPDIR", "SHELL"}
    env = {key: value for key, value in base.items() if key in keep}
    env["NO_COLOR"] = "1"
    env["CI"] = "1"  # dev servers that would open a browser or ask a question stay quiet
    env["BROWSER"] = "none"
    return env


def _quote(path):
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def sandbox_profile(project, home, private_paths, writable_extra=()):
    """A macOS sandbox profile: everything allowed except what an agent's app must not touch."""
    home = Path(home)
    write_roots = [
        Path(project).resolve(),
        Path("/private/tmp"),
        Path("/private/var/folders"),
        home / "Library/Caches",
        home / "Library/Logs",
        home / ".npm",
        home / ".cache",
        *map(Path, writable_extra),
    ]
    project_root = Path(project).resolve()
    allowed_writes = " ".join(f"(subpath {_quote(path)})" for path in write_roots)
    lines = [
        "(version 1)",
        "(allow default)",
        "(deny network*)",
        '(allow network* (local ip "localhost:*"))',
        '(allow network* (remote ip "localhost:*"))',
        "(deny file-write*)",
        '(allow file-write* (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))',
        f"(allow file-write* {allowed_writes})",
        f"(deny file-write* (subpath {_quote(project_root / '.git')}))",
    ]
    private = [home / name for name in private_paths if not name.startswith("*")]
    if private:  # an empty filter list is not valid profile syntax
        lines.append(
            "(deny file-read* " + " ".join(f"(subpath {_quote(p)})" for p in private) + ")"
        )
    lines.append(
        '(deny file-read* (regex #"/\\.env[^/]*$") (regex #"\\.(pem|p12|pfx)$") '
        '(regex #"/id_(rsa|ed25519)[^/]*$"))'
    )
    return "\n".join(lines)


def decide(mode):
    """Whether starting the app needs the person's approval, by agent allowance.

    "full" and "auto" start it directly: the allowance is the person's consent, and the
    sandbox keeps credentials and the wider network out of reach. "ask" shows the command.
    """
    return "allow" if mode in {"full", "auto"} else "ask"
