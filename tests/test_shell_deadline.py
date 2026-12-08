import asyncio
import sys

import pytest

from aedrova.agents.runtime import LocalRunner, network_command


@pytest.mark.parametrize(
    "command",
    [
        "curl https://example.com",
        "/usr/bin/curl --max-time 2 x",
        "echo x; wget x",
        "env NAME=x ssh x",
        "nc 127.0.0.1 123",
    ],
)
def test_direct_network_clients_rejected(command):
    assert network_command(command)


@pytest.mark.parametrize(
    "command", ["python3 -m pytest", "git diff", "echo 'curling'", "cat curl.txt"]
)
def test_normal_offline_commands_still_available(command):
    assert not network_command(command)


def test_unrecognized_stalled_shell_cancels_without_waiting_whole_build(tmp_path, monkeypatch):
    import claude_agent_sdk as sdk

    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic")
    stopped = []

    class Client:
        def __init__(self, options):
            self.options = options

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            stopped.append(True)

        async def query(self, prompt):
            hook = self.options.hooks["PreToolUse"][0].hooks[0]
            result = await hook(
                {
                    "tool_name": "Bash",
                    "tool_input": {"command": "python3 local_task.py", "timeout": 1},
                },
                None,
                None,
            )
            assert result["hookSpecificOutput"]["permissionDecision"] == "allow"

        async def receive_response(self):
            await asyncio.sleep(20)
            yield None

    monkeypatch.setattr(sdk, "ClaudeSDKClient", Client)
    runner = LocalRunner(lambda _: None, lambda *args: True, timeout=10)
    with pytest.raises(TimeoutError, match="shell command exceeded"):
        runner.run("claude_code", tmp_path, "synthetic request", plan=False)
    assert stopped == [True]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows builds read the project only")
def test_agent_can_search_the_web_and_read_the_users_files_but_not_secrets(tmp_path, monkeypatch):
    import json
    from pathlib import Path

    from aedrova.agents import runtime

    home = tmp_path / "home"
    project = home / "project"
    project.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(runtime, "executable", lambda _: str(tmp_path / "codex"))
    args = runtime.codex_permissions(project, plan=False)
    table = args[3]
    root = str(home.resolve())
    assert json.dumps(root) + '="read"' in table
    assert json.dumps(str(project.resolve())) + '="write"' in table
    assert json.dumps(root + "/.ssh") + '="deny"' in table
    assert json.dumps(root + "/**/.env*") + '="deny"' in table
    # Owner decision 2026-12-03: registries and docs only, through Codex's domain proxy.
    assert "features.network_proxy=true" in args
    assert any('"pypi.org"="allow"' in a for a in args)
