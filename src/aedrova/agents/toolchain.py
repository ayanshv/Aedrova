"""What is installed on this computer, so the agent builds something that can run here.

A build that needs Node.js on a Mac without it can be written but never run, tested or looked
at. Telling the agent what exists lets it choose a stack that works, or say plainly what is
missing, instead of guessing.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

# Windows installs Python as python.exe; elsewhere the command is python3.
PYTHON = "python" if os.name == "nt" else "python3"
TOOLS = (PYTHON, "node", "npm", "pnpm", "yarn", "bun", "git", "cargo", "go", "swift")
CACHE_SECONDS = 300
_cache = {"at": 0.0, "value": None}


def build_shell_path():
    """Keep system tools first and exclude arbitrary inherited PATH entries."""
    system = ["/usr/bin", "/bin", "/usr/sbin", "/sbin", "/opt/homebrew/bin", "/usr/local/bin"]
    managed = [str(path) for path in search_dirs(inherit=False) if os.pathsep not in str(path)]
    return os.pathsep.join(dict.fromkeys(system + managed))


def search_dirs(*, inherit=True):
    """Where tools live: the usual PATH, Homebrew, and the common version managers."""
    home = Path.home()
    path = os.environ.get("PATH", "") if inherit else ""
    candidates = [Path(p) for p in path.split(os.pathsep) if p]
    candidates += [Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/usr/bin")]
    candidates += [home / ".volta" / "bin", home / ".cargo" / "bin", home / ".asdf" / "shims"]
    candidates += [
        home / ".local" / "share" / "mise" / "shims",
        home / ".local" / "bin",
        home / ".bun" / "bin",
    ]
    managed = home / ".nvm" / "versions" / "node"
    if managed.is_dir():
        candidates += [folder / "bin" for folder in sorted(managed.iterdir(), reverse=True)]
    fnm = home / ".local" / "share" / "fnm" / "node-versions"
    if fnm.is_dir():
        candidates += [folder / "installation" / "bin" for folder in sorted(fnm.iterdir())]
    candidates.append(home / ".local" / "share" / "aedrova" / "node" / "bin")
    seen, found = set(), []
    for folder in candidates:
        if folder not in seen and folder.is_dir():
            seen.add(folder)
            found.append(folder)
    return found


def version_of(path):
    """The tool's own version line, or "installed" when it will not say."""
    try:
        done = subprocess.run(
            [str(path), "--version"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=4,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return "installed"
    line = (done.stdout or done.stderr).strip().splitlines()
    return line[0][:60] if done.returncode == 0 and line else "installed"


def candidates(name, windows):
    """The file names a tool can have: Windows adds .exe, .cmd and the like."""
    if not windows:
        return [name]
    extensions = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").lower().split(";")
    return [name + extension for extension in extensions if extension]


def detect(dirs=None, tools=TOOLS, *, windows=None):
    """{tool: version, or None when it is not installed}."""
    windows = os.name == "nt" if windows is None else windows
    folders = list(dirs) if dirs is not None else search_dirs()
    found = {}
    for name in tools:
        path = next(
            (
                folder / file
                for folder in folders
                for file in candidates(name, windows)
                if (folder / file).is_file() and (windows or os.access(folder / file, os.X_OK))
            ),
            None,
        )
        found[name] = version_of(path) if path else None
    return found


def brief(found):
    """The instruction that goes to the agent."""
    here = [f"{name} {version}" for name, version in found.items() if version]
    missing = [name for name, version in found.items() if not version]
    text = (
        "\nThis computer's tools. Installed: " + (", ".join(here) or "none of the usual ones") + "."
    )
    if missing:
        text += (
            " Not installed: " + ", ".join(missing) + ". You cannot install software or "
            "download a runtime: the network is blocked while you work. Choose a stack the "
            "person can run with what is installed. For a web page or app with no stack "
            "named, use plain HTML, CSS and JavaScript, which opens straight in a browser or "
            "with `python3 -m http.server`. If they asked for something that needs a missing "
            "tool, still write the code, say plainly in your report which tool is missing and "
            "what to install, and never claim it was run or tested."
        )
    return text + "\n"


def this_computer():
    """The brief for this computer, looked up at most every few minutes."""
    now = time.monotonic()
    if _cache["value"] is None or now - _cache["at"] > CACHE_SECONDS:
        _cache["value"] = brief(detect())
        _cache["at"] = now
    return _cache["value"]
