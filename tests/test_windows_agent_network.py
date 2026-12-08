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
import os, socket, urllib.request
proxies = {k: v for k, v in os.environ.items() if "proxy" in k.lower()}
print("DIAG proxy-variables", sorted(proxies.items()), flush=True)
print("DIAG urllib-proxies", urllib.request.getproxies(), flush=True)
out = []
for name, url in (("pypi", "https://pypi.org/simple/"), ("npm", "https://registry.npmjs.org/"),
                  ("other", "https://example.com/")):
    try:
        urllib.request.urlopen(url, timeout=20).read(64); out.append(name + "-ok")
    except Exception as error:
        print("DIAG", name, type(error).__name__, str(error)[:200], flush=True)
        out.append(name + "-blocked")
direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    direct.open("https://example.com/", timeout=20).read(64); out.append("direct-ALLOWED")
except Exception as error:
    print("DIAG direct", type(error).__name__, str(error)[:200], flush=True)
    out.append("direct-blocked")
try:
    socket.create_connection(("1.1.1.1", 443), timeout=10); out.append("raw-ALLOWED")
except OSError as error:
    print("DIAG raw", type(error).__name__, str(error)[:200], flush=True)
    out.append("raw-blocked")
print(",".join(out), flush=True)
"""


@pytest.mark.skipif(not real_windows_sandbox(), reason="needs Windows and the coding runtime")
def test_the_agents_shell_reaches_registries_and_nothing_else(tmp_path):
    from aedrova.agents.egress_proxy import EgressProxy, proxy_environment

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
    egress = EgressProxy(network.ALLOWED_DOMAINS)
    port = egress.start()
    try:
        result = subprocess.run(
            command,
            cwd=project,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
            env={**os.environ, **proxy_environment(port)},
        )
    finally:
        egress.stop()
    print(result.stdout, result.stderr, "refused:", egress.refused)
    assert result.stdout.strip().splitlines()[-1] == (
        "pypi-ok,npm-ok,other-blocked,direct-blocked,raw-blocked"
    )
    assert "example.com" in egress.refused
