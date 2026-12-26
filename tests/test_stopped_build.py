"""A build that stops after its files were written and checked can still be reviewed."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from aedrova.agents.checkout import prepare
from aedrova.agents.context import WorkspaceContext
from aedrova.agents.ledger import RunLedger
from aedrova.agents.runtime import BuildCancelled, LocalRunner
from aedrova.desktop import builds
from aedrova.desktop.builds import BuildDialog, BuildJob

RECORD = json.dumps({"channel": "c", "name": "general", "private": False})
REASON = "The AI service refused this request (HTTP 403)."


@pytest.fixture
def build(tmp_path, monkeypatch, qtbot):
    source = tmp_path / "project"
    source.mkdir()
    (source / "a.txt").write_text("one\n")
    copy = prepare(source, tmp_path / "copies")
    head = subprocess.check_output(["git", "-C", str(copy), "rev-parse", "HEAD"], text=True)
    ledger = RunLedger(tmp_path / "execution")
    run_id, _ = ledger.enqueue("u", "w", "Add hello", {})
    ledger.update(run_id, "running")

    def start(turn, *, plan=False, **values):
        context = WorkspaceContext("w", "u", frozenset({"c"}), RECORD, 0, "Aedrova", "codex")
        job = BuildJob(
            context, str(source), "Add hello", "codex", plan, copy, "The plan", head.strip()
        )
        job.ledger, job.run_id = ledger, run_id
        for name, value in values.items():
            setattr(job, name, value)
        monkeypatch.setattr(job, "start_workspace_tools", lambda *_: None)
        monkeypatch.setattr(
            LocalRunner, "run", lambda self, provider, project, prompt, *, plan: turn(self, project)
        )
        done = []
        job.signals.finished.connect(done.append)
        job.run()
        return done[0]

    return SimpleNamespace(start=start, source=source, copy=copy)


def finished_work(runner, project):
    (project / "hello.py").write_text("print('hello')\n")
    runner.observe_command("pytest", "3 passed", 0)


def test_checked_work_is_kept_for_review_when_the_run_stops(build):
    def turn(runner, project):
        finished_work(runner, project)
        raise RuntimeError(REASON)

    result = build.start(turn)
    assert result["ok"] is False
    assert result["stopped_early"] is True
    assert result["verification"] == "stopped"
    assert result["text"].startswith(REASON)
    assert "hello.py" in result["changes"]
    assert result["file_summary"][0] == 1
    assert not (build.source / "hello.py").exists()  # nothing reaches the project by itself


def no_changes(runner, project):
    runner.observe_command("pytest", "3 passed", 0)


def no_checks(runner, project):
    (project / "hello.py").write_text("print('hello')\n")


def failed_checks(runner, project):
    (project / "hello.py").write_text("print('hello')\n")
    runner.observe_command("pytest", "1 failed", 1)


def edited_after_checks(runner, project):
    finished_work(runner, project)
    (project / "hello.py").write_text("print('half")


@pytest.mark.parametrize("work", [no_changes, no_checks, failed_checks, edited_after_checks])
def test_unproven_work_is_not_offered(build, work):
    def turn(runner, project):
        work(runner, project)
        raise RuntimeError(REASON)

    result = build.start(turn)
    assert "stopped_early" not in result and result.get("verification") is None


@pytest.mark.parametrize("error", [BuildCancelled(), PermissionError("Access changed.")])
def test_a_cancelled_build_or_lost_access_is_not_offered(build, error):
    def turn(runner, project):
        finished_work(runner, project)
        raise error

    assert "stopped_early" not in build.start(turn)


def test_changed_access_is_noticed_before_offering(build, monkeypatch):
    from aedrova.agents import context

    def turn(runner, project):
        finished_work(runner, project)
        raise RuntimeError(REASON)

    def refused(*_):
        raise PermissionError("Workspace access changed.")

    monkeypatch.setattr(context, "revalidate", refused)
    service = SimpleNamespace(close_context=lambda: None)
    assert "stopped_early" not in build.start(turn, context_service=service)


def test_open_assignments_are_not_offered(build):
    def turn(runner, project):
        finished_work(runner, project)
        raise RuntimeError(REASON)

    result = build.start(turn, assignments={"one": {"resolved": False}})
    assert "stopped_early" not in result


def stopped(project):
    return {
        "ok": False,
        "stopped_early": True,
        "verification": "stopped",
        "text": REASON,
        "project": project,
        "baseline": "",
        "changes": "?? hello.py",
        "file_summary": (1, 1, 0, (("hello.py", 1, 0),)),
        "commands": [{"state": "passed"}],
    }


@pytest.fixture
def dialog(qtbot, tmp_path, monkeypatch):
    from test_connected import setup

    window, _ = setup(qtbot, tmp_path)
    value = BuildDialog(window)
    qtbot.addWidget(value)
    window.build_dialog = value
    value.pending = True
    window.agent_activity("w", "Working on the project…")
    opened = []
    monkeypatch.setattr(value, "open_review_panel", lambda **k: opened.append(k))
    monkeypatch.setattr(builds, "build_finished", lambda *_: opened.append("finished"))
    value.opened = opened
    yield value
    window.build_dialog = None


def test_the_reply_offers_review_and_says_it_stopped_early(dialog, qtbot, tmp_path):
    dialog.finished(stopped(tmp_path), False)
    shown = dialog.window.agent_feed.toPlainText()
    assert shown.startswith(REASON)
    assert "Stopped early" in shown and "Nothing has been applied" in shown
    assert dialog.review_available and not dialog.successful_build
    assert dialog.window.agent_feed.reply_row.file_summary[0] == 1
    assert "Stopped early" in dialog.status.text()
    qtbot.wait(50)
    assert dialog.opened == []  # it waits for the person


def test_an_ordinary_failure_still_offers_nothing(dialog, tmp_path):
    result = {"ok": False, "text": REASON, "project": tmp_path, "baseline": ""}
    dialog.finished(result, False)
    assert dialog.window.agent_feed.toPlainText() == REASON
    assert not dialog.review_available


def test_the_queue_keeps_it_for_review_and_still_pauses_waiting_builds(dialog, tmp_path):
    queue = dialog.window.execution_queue
    updates, paused = [], []
    queue.ledger = SimpleNamespace(
        update=lambda *a, **k: updates.append(a),
        pause_user=paused.append,
        rows=lambda *_: [],
        set_problem=lambda *_: None,
        set_summary=lambda *_: None,
    )
    dialog.finished(stopped(tmp_path), False)
    queue.lease, queue.active = object(), ("run-1", dialog)
    queue.tick()
    assert updates == [("run-1", "needs_review")]
    assert paused == [dialog.user]
