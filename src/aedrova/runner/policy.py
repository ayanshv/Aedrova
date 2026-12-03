"""Rules for running the agent's app. Pure functions, so every rule can be tested without a window.

The agent never gets a shell outside its own sandbox. It asks Aedrova to start one command in
the project folder, and Aedrova starts it inside an operating system sandbox that keeps
credentials unreadable, writes inside the project and temporary folders, and the network on this
computer only. On a Mac that sandbox is `sandbox-exec`. On Windows it is the same elevated
Codex sandbox that builds run in, reached through the bundled runtime's `codex sandbox`. Where
neither can be set up, running the app is refused.
"""

import json
import os
import re
import shlex
import sys
from pathlib import Path

from aedrova.agents.allow_rules import looks_absolute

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


WINDOWS_PROFILE = "aedrova_run"
WINDOWS_SETUP_FAILED = (
    "Windows could not start the sandbox your app runs in. The first time, Windows asks for "
    "administrator approval to set it up. Ask again and choose Yes when Windows asks. If you "
    "cannot approve it, ask whoever manages this computer. Your app was not started."
)


def windows_sandbox_refusal(output):
    """What to tell the person when Codex's Windows sandbox did not start the app, or None.

    A failed first-time setup needs the administrator's Yes. Anything else is said as Codex
    said it, so a wrong profile is never presented as a missing approval.
    """
    if sys.platform != "win32":
        return None
    lines = [line.strip() for line in str(output or "").splitlines() if line.strip()]
    failure = next((line for line in lines if "sandbox" in line.lower()), None)
    if failure is None:
        return None
    lowered = failure.lower()
    if "setup" in lowered or "elevation" in lowered or "cancel" in lowered:
        return WINDOWS_SETUP_FAILED
    return (
        "Windows could not start the sandbox your app runs in. Codex said: "
        + failure[:300].rstrip(".")
        + ". Your app was not started."
    )


def windows_runtime():
    """The coding runtime whose sandbox runs the app on Windows, or None when it is missing."""
    from aedrova.agents.runtime import executable

    try:
        return executable("codex")
    except ValueError:
        return None


def available():
    """True where the app can be run inside a sandbox."""
    if sys.platform == "win32":
        return windows_runtime() is not None
    return sys.platform == "darwin" and os.access(SANDBOX, os.X_OK)


def unavailable_reason():
    if sys.platform == "win32":
        return (
            "Running your app needs Aedrova's coding runtime, which is missing from this "
            "installation. Reinstall Aedrova, then try again."
        )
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
        # The same rule as remembered allow rules: "/etc/passwd" has no drive on Windows, so
        # Path calls it relative, yet it points outside the project.
        if looks_absolute(arg) and not candidate.resolve().is_relative_to(root):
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


def windows_environment(base, *, scratch, codex_home):
    """What a Windows app needs to start, with its temporary files kept in the scratch folder.

    No tokens, keys or profile folders. CODEX_HOME is where the sandbox setup is recorded.
    """
    from aedrova.agents.windows_sandbox import SHELL_VARIABLES

    host = {key.upper(): value for key, value in base.items()}
    env = {key: host[key] for key in (*SHELL_VARIABLES, "PATH") if key in host}
    env["TEMP"] = env["TMP"] = str(scratch)
    env["CODEX_HOME"] = str(codex_home)
    env["NO_COLOR"] = "1"
    env["CI"] = "1"
    env["BROWSER"] = "none"
    return env


def windows_private_paths(home_paths):
    from aedrova.agents.windows_sandbox import private_paths

    return private_paths(home_paths)


def windows_command(codex, project, args, scratch, readable=(), *, home=None, private_paths=()):
    """`codex sandbox` in the elevated Windows sandbox: writes in the project and scratch folder
    only, `.git` read-only, secrets out of reach, and no network.

    Codex's elevated Windows sandbox refuses to start unless it may read the whole disk, so
    reading is narrowed by denying credential folders in the home folder, not by allowing.
    `readable` names folders the app's own program needs, such as where Node.js is installed.
    """
    root = Path(project).resolve()
    paths = {":root": "read", str(root): "write", str(Path(scratch).resolve()): "write"}
    for folder in readable:
        paths.setdefault(str(Path(folder).resolve()), "read")
    if home is not None:
        for name in windows_private_paths(private_paths):
            if not name.startswith("*"):  # file patterns are covered by the project rules below
                paths[str(Path(home) / name)] = "deny"
    paths[str(root / ".git")] = "read"
    for private in (".claude", ".codex", ".agents"):
        paths[str(root / private)] = "deny"
    paths[str(root / "**/.env*")] = "deny"
    table = "{" + ",".join(json.dumps(k) + "=" + json.dumps(v) for k, v in paths.items()) + "}"
    from aedrova.agents.windows_sandbox import SANDBOX_ARGUMENTS

    return [
        str(codex),
        "sandbox",
        *SANDBOX_ARGUMENTS,
        "-c",
        f"permissions.{WINDOWS_PROFILE}.filesystem=" + table,
        "-c",
        f"permissions.{WINDOWS_PROFILE}.network.enabled=false",
        "-P",
        WINDOWS_PROFILE,
        "-C",
        str(root),
        "--",
        *args,
    ]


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
