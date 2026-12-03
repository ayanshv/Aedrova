"""Starting the person's own project once the agent has decided that is what they asked for.

Working out the start command is plain rules over the project's files, so it is fast, the
same every time, and honest about what is missing (such as Node.js on a Mac without it)
instead of asking questions the project already answers.
"""

from __future__ import annotations

import importlib.util
import json
import re
import socket
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class RunPlan:
    command: str | None = None
    problem: str | None = None
    name: str = ""
    port: int | None = None


def on_windows():
    return sys.platform == "win32"


def terminal_steps(folder, command):
    """How to run one command in the project folder, in the words of this computer's shell."""
    if on_windows():
        return f'In PowerShell, run `cd "{folder}"`, then `{command}`'
    return f'In Terminal, run `cd "{folder}" && {command}`'


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def read_package(folder):
    try:
        data = json.loads((Path(folder) / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def project_name(folder):
    folder = Path(folder)
    package = read_package(folder) if folder.is_dir() else None
    if package and isinstance(package.get("name"), str) and package["name"].strip():
        return package["name"].strip()
    return re.sub(r"[-_]+", " ", folder.name).strip() or "your app"


def importable(module):
    return importlib.util.find_spec(module) is not None


def plan_run(folder, found, *, port, importable=importable):
    """How to start the project in `folder`, or a plain sentence about what stops it."""
    folder = Path(folder)
    name = project_name(folder)
    if not folder.is_dir():
        return RunPlan(
            problem="The project folder is missing, so there is nothing to open.", name=name
        )
    if not any(not entry.name.startswith(".") for entry in folder.iterdir()):
        return RunPlan(
            problem=f"{name}'s folder is empty, so there is nothing to open yet. If a build "
            "finished but you haven't applied it, choose Review changes, then Apply to project.",
            name=name,
        )
    if (folder / "package.json").is_file():
        return plan_node(folder, found, name)
    if (folder / "app.py").is_file() and "streamlit" in (
        (folder / "requirements.txt").read_text(encoding="utf-8", errors="replace")
        if (folder / "requirements.txt").is_file()
        else (folder / "app.py").read_text(encoding="utf-8", errors="replace")
    ).lower():
        if not importable("streamlit"):
            return RunPlan(
                problem=f"{name} needs Streamlit, which isn't installed. "
                + terminal_steps(folder, "pip install -r requirements.txt")
                + ", then ask me to open it again.",
                name=name,
            )
        python = "python" if on_windows() else "python3"
        command = (
            f"{python} -m streamlit run app.py --server.headless true "
            f"--server.address 127.0.0.1 --server.port {port}"
        )
        return RunPlan(command=command, name=name, port=port)
    if (folder / "index.html").is_file():
        python = "python" if on_windows() else "python3"
        if not found.get(python):
            return RunPlan(
                problem=f"{name} is a web page, but Python 3 isn't installed to show it.", name=name
            )
        return RunPlan(
            command=f"{python} -m http.server {port} --bind 127.0.0.1", name=name, port=port
        )
    return RunPlan(
        problem=f"I couldn't tell how to start {name}. Tell me the command, for example "
        "“run npm start”.",
        name=name,
    )


def plan_node(folder, found, name):
    package = read_package(folder)
    if package is None:
        return RunPlan(problem=f"{name}'s package.json can't be read.", name=name)
    scripts = package.get("scripts") if isinstance(package.get("scripts"), dict) else {}
    script = next((key for key in ("dev", "start") if key in scripts), None)
    if script is None:
        return RunPlan(problem=f"{name} has no dev or start script in package.json.", name=name)
    runner = next((tool for tool in ("bun", "pnpm", "yarn", "npm") if found.get(tool)), None)
    if runner is None or (runner == "npm" and not found.get("node")):
        where = (
            "this PC. Install it from nodejs.org"
            if on_windows()
            else "this Mac. Install it from nodejs.org (or run `brew install node` in Terminal)"
        )
        return RunPlan(
            problem=f"{name} needs Node.js, which isn't installed on {where}, then ask me to "
            f"open {name} again.",
            name=name,
        )
    if not (folder / "node_modules").is_dir():
        install = {"bun": "bun install", "pnpm": "pnpm install", "yarn": "yarn"}.get(
            runner, "npm install"
        )
        return RunPlan(
            problem=f"{name}'s packages aren't installed yet, and I can't download them. "
            + terminal_steps(folder, install)
            + f", then ask me to open {name} again.",
            name=name,
        )
    command = f"{runner} run {script}" if runner != "yarn" else f"yarn {script}"
    return RunPlan(command=command, name=name)
