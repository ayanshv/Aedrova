"""Find, verify and check the coding runtime that goes into the Windows build."""

import hashlib
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

CODEX_VERSION = "0.155.1"
TARGET = "x86_64-pc-windows-msvc"
# SHA-256 of each file in the published npm package @openai/codex@0.155.1-win32-x64.
FILES = {
    "bin/codex.exe": "eba0f32c976667cb9298efafd98513e823eeda7b576a03ec658bb8be8d336316",
    "bin/codex-code-mode-host.exe": (
        "480da4a9a98b5b54d6656d731fbcc00c73fd4d0fc4b9aaceafc9fbdf08a7d523"
    ),
    "codex-resources/codex-command-runner.exe": (
        "0431ee03aaf7e3c2ecda92017ef2fb9750d66221917467132c2136f078924b6c"
    ),
    "codex-resources/codex-windows-sandbox-setup.exe": (
        "a430e15894ef450ee9003459597f95b3e3db5ac1e260f662bbc5d7db4e855047"
    ),
    "codex-path/rg.exe": "14231169855ec5205cf5a1b6f1db358ff4aed4247c86b69ce8aae647c77f6680",
    "codex-package.json": "64a1994514c461a7fbf5a73367a31c21d7f328ac07ec64a920994700eae5b3b9",
}
INSTALL = f"npm install --global @openai/codex@{CODEX_VERSION}"


def candidates():
    configured = os.getenv("AEDROVA_CODEX_PACKAGE")
    if configured:
        yield Path(configured)
        return
    npm = shutil.which("npm")
    if not npm:
        return
    root = Path(
        subprocess.run(
            [npm, "root", "--global"], check=True, capture_output=True, text=True, encoding="utf-8"
        ).stdout.strip()
    )
    for modules in (root / "@openai/codex/node_modules", root):
        yield modules / "@openai/codex-win32-x64/vendor" / TARGET


def verify(folder):
    for name, expected in FILES.items():
        path = Path(folder) / name
        if not path.is_file():
            raise ValueError(f"The coding runtime is missing {name}. Run: {INSTALL}")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(
                    f"{name} is not the file from the Codex {CODEX_VERSION} release. "
                    f"Reinstall it with: {INSTALL}"
                )


def locate():
    for folder in candidates():
        if (folder / "bin/codex.exe").is_file():
            verify(folder)
            return folder
    raise ValueError(
        f"Install the coding runtime first: {INSTALL}. Or set AEDROVA_CODEX_PACKAGE to "
        f"the package's vendor/{TARGET} folder."
    )


def data_arguments(folder):
    """PyInstaller arguments that keep the package layout under aedrova/agents."""
    arguments = []
    for name in FILES:
        target = (Path("aedrova/agents") / name).parent.as_posix()
        arguments.extend(["--add-data", f"{Path(folder) / name}{os.pathsep}{target}"])
    return arguments


def check_tool_server(command, name, timeout=60):
    """The agent talks to its tool servers over pipes, so a windowed build must too."""
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "aedrova-build-check", "version": "1"},
        },
    }
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    watchdog = threading.Timer(timeout, process.kill)
    watchdog.start()
    try:
        process.stdin.write(json.dumps(request).encode() + b"\n")
        process.stdin.flush()
        reply = process.stdout.readline()
    finally:
        watchdog.cancel()
        process.kill()
        process.wait()
        process.stdin.close()
        process.stdout.close()
    try:
        answered = json.loads(reply)["result"]["serverInfo"]["name"]
    except (ValueError, KeyError, TypeError):
        answered = None
    if answered != name:
        raise RuntimeError(f"The packaged tool server {name} did not answer.")


def check_build(folder):
    """Checks on the finished Windows build, run on the machine that made it."""
    agents = Path(folder) / "_internal/aedrova/agents"
    verify(agents)
    version = subprocess.run(
        [str(agents / "bin/codex.exe"), "--version"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    ).stdout.strip()
    if version != f"codex-cli {CODEX_VERSION}":
        raise RuntimeError(f"The packaged coding runtime reported an unexpected version: {version}")
    exe = str(Path(folder) / "Aedrova.exe")
    check_tool_server([exe, "--browser-mcp"], "aedrova-browser")
    check_tool_server([exe, "--run-mcp"], "aedrova-run")
    check_tool_server([exe, "--workspace-mcp"], "aedrova-workspace")
