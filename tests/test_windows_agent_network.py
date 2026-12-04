"""The agent's network on Windows, inside Codex's real elevated sandbox.

Runs only on Windows with the coding runtime (the CI "Windows app sandbox (real)" job).
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aedrova.agents import network
from aedrova.agents.windows_sandbox import SANDBOX_ARGUMENTS
from aedrova.runner import policy


def real_windows_sandbox():
    return (
        sys.platform == "win32"
        and bool(os.environ.get("AEDROVA_REAL_WINDOWS_SANDBOX"))
        and policy.available()
    )


PROBE = """
import socket, urllib.request
out = []
for name, url in (("pypi", "https://pypi.org/simple/"), ("npm", "https://registry.npmjs.org/"),
                  ("other", "https://example.com/")):
    try:
        urllib.request.urlopen(url, timeout=20).read(64); out.append(name + "-ok")
    except Exception as error:
        out.append(name + "-blocked")
try:
    socket.create_connection(("93.184.216.34", 443), timeout=5); out.append("raw-ALLOWED")
except OSError:
    out.append("raw-blocked")
print(",".join(out), flush=True)
"""


@pytest.mark.skipif(not real_windows_sandbox(), reason="needs Windows and the coding runtime")
def test_the_agents_shell_reaches_registries_and_nothing_else(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "probe.py").write_text(PROBE)
    table = {":root": "read", str(project.resolve()): "write"}
    command = [
        str(policy.windows_runtime()),
        "sandbox",
        *SANDBOX_ARGUMENTS,
        "-c",
        "permissions.aedrova.filesystem="
        + "{"
        + ",".join(json.dumps(k) + "=" + json.dumps(v) for k, v in table.items())
        + "}",
        *network.codex_network(True),
        "-P",
        "aedrova",
        "-C",
        str(project),
        "--",
        Path(sys.executable).name,
        "probe.py",
    ]
    result = subprocess.run(
        command, cwd=project, capture_output=True, text=True, encoding="utf-8", timeout=300
    )
    print(result.stdout, result.stderr)
    assert result.stdout.strip().splitlines()[-1] == "pypi-ok,npm-ok,other-blocked,raw-blocked"
