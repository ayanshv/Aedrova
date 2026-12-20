"""A build must keep Codex's agent instructions, write approved work and report honestly."""

import json
import subprocess
import sys
import threading

import pytest
from test_agent_permissions import fake_server
from test_background_builds import configured

from aedrova.agents.managed import BuildAccess
from aedrova.agents.runtime import LocalRunner, instructions
from aedrova.desktop.builds import start_background_build
from aedrova.desktop.projects import binding, save_binding

PROTOCOL = """
import sys,json
def read(): return json.loads(sys.stdin.readline())
def send(v): print(json.dumps(v),flush=True)
def event(method, **p): send({'method':method,'params':{'threadId':'thread','turnId':'turn',**p}})
x=read(); send({'id':x['id'],'result':{}}); read()
x=read(); started=x['params']; send({'id':x['id'],'result':{'thread':{'id':'thread'}}})
x=read(); send({'id':x['id'],'result':{'turn':{'id':'turn'}}})
event('item/completed', item={'id':'c','type':'commandExecution','command':'mkdir app',
      'aggregatedOutput':None,'exitCode':None})
event('item/completed', item={'id':'m','type':'agentMessage','text':json.dumps(
      {'params':started,'argv':sys.argv})})
send({'method':'turn/completed','params':{'threadId':'thread','turn':{'id':'turn','status':'completed'}}})
sys.stdin.read()
"""


def run_protocol(tmp_path, monkeypatch, mode, *, plan, managed=None):
    fake_server(tmp_path, monkeypatch)
    (tmp_path / "fake-server").write_text(f"#!{sys.executable}\n{PROTOCOL}")
    # Not tmp_path itself: the fake Codex binary lives there and is mounted read-only.
    project = tmp_path / "copy"
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    runner = LocalRunner(lambda _: None, timeout=10)
    runner.permission_mode = mode
    runner.evidence_project = project
    runner.managed = managed
    return json.loads(runner.run("codex", project, "build", plan=plan)), runner


def test_build_keeps_codex_agent_instructions_and_survives_silent_commands(tmp_path, monkeypatch):
    seen, runner = run_protocol(tmp_path, monkeypatch, "full", plan=False)
    # baseInstructions replaces Codex's own agent prompt, so the model announced a plan and quit.
    assert "baseInstructions" not in seen["params"]
    assert "publish" in seen["params"]["developerInstructions"]
    assert [r["state"] for r in runner.command_results] == ["unverified"]
    assert runner.command_results[0]["output"] == ""


@pytest.mark.parametrize("mode", ["ask", "auto", "full"])
@pytest.mark.parametrize("plan", [True, False])
def test_only_the_build_phase_can_write_the_project_copy(tmp_path, monkeypatch, mode, plan):
    seen, _ = run_protocol(tmp_path, monkeypatch, mode, plan=plan)
    table = next(a for a in seen["argv"] if a.startswith("permissions.aedrova.filesystem="))
    access = "read" if plan else "write"
    assert f'{json.dumps(str((tmp_path / "copy").resolve()))}="{access}"' in table
    # Every mode asks Aedrova, so a change of access mid-build applies at once.
    assert seen["params"]["approvalPolicy"] == "untrusted"


@pytest.mark.usefixtures("agent_decides_to_build")
def test_a_build_that_did_nothing_is_not_reported_ready(qtbot, tmp_path, monkeypatch):
    window, _, _ = configured(qtbot, tmp_path, monkeypatch)

    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Implement hello.py. [message:requirement]"
        return "Got it. I will now inspect the repo."

    monkeypatch.setattr(LocalRunner, "run", run)
    replies = []
    finish = window.finish_agent_response
    monkeypatch.setattr(
        window,
        "finish_agent_response",
        lambda *a, **k: replies.append((a[1], k)) or finish(*a, **k),
    )
    assert start_background_build(window, "Build hello.py")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: bool(replies), timeout=10000)
    text, options = replies[-1]
    assert "Nothing was built" in text
    assert not options["file_summary"] and not options["open_changes"]
    assert not dialog.successful_build
    assert "Build ready" not in window.build_activity.text()
    assert "Needs attention" in window.build_activity.text()
    queue = window.execution_queue
    qtbot.waitUntil(lambda: queue.ledger.rows("u", "w")[0]["state"] == "failed", timeout=10000)
    assert "Nothing was built" in queue.ledger.rows("u", "w")[0]["problem"]


@pytest.mark.parametrize("provider", ["auto", "claude_code", "codex"])
def test_starting_a_build_does_not_revoke_its_own_permission(
    qtbot, tmp_path, monkeypatch, provider
):
    # New projects save provider "auto". start() rewrote it to "codex", so the permission
    # check no longer matched and the app cancelled the run it had just started.
    window, _, root = configured(qtbot, tmp_path, monkeypatch)
    save_binding(window, {"folder": str(root), "provider": provider, "background_build": True})
    gate = threading.Event()

    def run(self, used, project, prompt, *, plan):
        assert used == "codex"
        if plan:
            gate.wait(10)
            return "Implement hello.py. [message:requirement]"
        (project / "hello.py").write_text(f"hello = {len(list(project.iterdir()))}\n# {id(prompt)}")
        self.observe_command("pytest", "1 passed", 0)
        return "Built it."

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Build hello.py")
    assert start_background_build(window, "Then build it again")
    dialog, queue = window.build_dialog, window.execution_queue
    try:
        assert dialog.background_authorized()
        # A queued request is paused when the saved project scope drifts from its own.
        assert binding(window)["provider"] == provider
    finally:
        gate.set()
    try:
        qtbot.waitUntil(
            lambda: [r["state"] for r in queue.ledger.rows("u", "w")] == ["completed"] * 2,
            timeout=15000,
        )
    except Exception:
        print(
            {
                "rows": queue.ledger.rows("u", "w"),
                "status": window.build_dialog.status.text(),
                "response": window.build_dialog.response.toPlainText(),
                "output": window.build_dialog.output.toPlainText(),
                "pending": window.build_dialog.pending,
                "authorized": window.build_dialog.background_authorized(),
            }
        )
        raise


def test_the_build_prompt_demands_tool_calls_before_any_report(tmp_path):
    text = instructions("x", tmp_path / "c.jsonl", plan=False, approved_plan="1. x")
    # Measured on the included model: without this it often reported work it never did.
    assert "IMPLEMENT the approved plan now, using your tools." in text
    assert "Begin with a tool call, not a message" in text
    assert "Never describe a change or a check that you did not perform with a tool." in text
    assert "using your tools" not in instructions("x", tmp_path / "c.jsonl", plan=True)


@pytest.mark.parametrize("plan", [True, False])
def test_included_ai_thinks_harder_on_builds(tmp_path, monkeypatch, plan):
    seen, _ = run_protocol(
        tmp_path,
        monkeypatch,
        "ask",
        plan=plan,
        managed=BuildAccess(
            "run", "codex", "test-model", "https://staging.example/gateway/codex", "t" * 40, {}
        ),
    )
    effort = "medium" if plan else "high"
    assert f'model_reasoning_effort="{effort}"' in seen["argv"]


@pytest.mark.usefixtures("agent_decides_to_build")
def test_a_finished_build_opens_its_changes_in_the_review_panel(qtbot, tmp_path, monkeypatch):
    window, _, _ = configured(qtbot, tmp_path, monkeypatch)

    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Implement hello.py. [message:requirement]"
        (project / "hello.py").write_text("print('hello')\n")
        self.observe_command("pytest", "1 passed", 0)
        return "Built it."

    monkeypatch.setattr(LocalRunner, "run", run)
    from aedrova.desktop.window_browser import set_browser_visible

    set_browser_visible(window, True)  # a browser the agent left open and empty
    assert start_background_build(window, "Build hello.py")

    qtbot.waitUntil(lambda: window.review_panel.isVisible(), timeout=15000)
    assert not window.browser_panel.isVisible()
