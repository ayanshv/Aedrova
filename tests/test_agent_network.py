"""The build agent's shell reaches package registries and docs, and nothing else."""

import sys

from aedrova.agents import network, runtime


def joined(arguments):
    return " ".join(arguments)


def test_mac_and_linux_get_the_domain_proxy_with_registries_only():
    text = joined(network.codex_network(False))
    assert "features.network_proxy=true" in text
    assert "permissions.aedrova.network={" in text
    assert "enabled=true" in text
    assert "allow_local_binding=true" in text
    for host in ("registry.npmjs.org", "pypi.org", "*.pythonhosted.org", "crates.io"):
        assert f'"{host}"="allow"' in text
    assert '"*"=' not in text


def test_every_allowed_domain_is_a_plain_host_or_one_wildcard_label():
    for domain in network.ALLOWED_DOMAINS:
        assert domain == domain.lower().strip()
        assert "/" not in domain and ":" not in domain and " " not in domain
        assert domain.count("*") <= 1 and (domain.startswith("*.") or "*" not in domain)


def test_windows_keeps_codexs_sandbox_offline_because_aedrovas_proxy_enforces_the_list():
    # Codex's Windows sandbox has no domain filter; turning its network on opens everything.
    assert network.codex_network(True) == ["-c", "permissions.aedrova.network.enabled=false"]


def test_codex_permissions_carry_the_allowlist(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(runtime, "executable", lambda _name: sys.executable)
    text = joined(runtime.codex_permissions(tmp_path, plan=False))
    assert "network.enabled=false" not in text
    assert '"registry.npmjs.org"="allow"' in text


def test_build_instructions_say_what_the_network_allows():
    text = runtime.instructions("Add a feature", "/tmp/context.jsonl", plan=False)
    assert "package registries" in text
    assert "other hosts are blocked" in text


def test_the_workspace_tool_server_is_handed_to_codex(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(sys, "platform", "darwin")  # the Windows sandbox has its own tests

    def fake_run(runner, project, prompt, *, plan, command, env):
        seen["command"] = command
        return "ok"

    monkeypatch.setattr(runtime, "executable", lambda _name: sys.executable)
    monkeypatch.setattr("aedrova.agents.codex_approvals.run", fake_run)
    runner = runtime.LocalRunner(lambda _t: None)
    runner.permission_mode = "full"
    runner.workspace_tools = {"command": "aedrova", "args": ["--workspace-mcp"], "env": {"X": "1"}}
    runner.run("codex", tmp_path, "Plan", plan=True)
    text = joined(seen["command"])
    assert 'mcp_servers.aedrova_workspace.args=["--workspace-mcp"]' in text
