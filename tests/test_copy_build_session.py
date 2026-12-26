"""A build in a project copy keeps one conversation from its first edit to its last repair."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from aedrova.agents import repair, windows_sandbox
from aedrova.agents.checkout import prepare
from aedrova.agents.context import WorkspaceContext
from aedrova.agents.ledger import RunLedger
from aedrova.agents.runtime import CONTINUE_TURN, BuildCancelled, Incomplete, LocalRunner
from aedrova.desktop.builds import BuildJob

RECORD = json.dumps({"channel": "c", "name": "general", "private": False})
THREAD = "thread-12345678"
ROLLOUT = Path("sessions") / "2026" / "12" / "03" / f"rollout-{THREAD}.jsonl"


@pytest.fixture
def copy_build(tmp_path, monkeypatch, qtbot):
    """A build phase in a copy, with only the agent process replaced."""
    monkeypatch.setattr(windows_sandbox, "state_folder", lambda: tmp_path / "codex-runtime")
    source = tmp_path / "project"
    source.mkdir()
    (source / "a.txt").write_text("one\n")
    copy = prepare(source, tmp_path / "copies")
    head = subprocess.check_output(["git", "-C", str(copy), "rev-parse", "HEAD"], text=True)
    ledger = RunLedger(tmp_path / "execution")
    run_id, _ = ledger.enqueue("u", "w", "Add hello", {})
    ledger.update(run_id, "running")

    def start(turns, **flags):
        context = WorkspaceContext("w", "u", frozenset({"c"}), RECORD, 0, "Aedrova", "codex")
        job = BuildJob(
            context, str(source), "Add hello", "codex", False, copy, "The plan", head.strip()
        )
        job.ledger, job.run_id = ledger, run_id
        for name, value in flags.items():
            setattr(job, name, value)
        monkeypatch.setattr(job, "start_workspace_tools", lambda *_: None)
        seen = []

        def run(self, provider, project, prompt, *, plan):
            home = self.session_home
            seen.append(SimpleNamespace(prompt=prompt, home=home, resume=self.resume_thread))
            if home is not None:
                (home / ROLLOUT).parent.mkdir(parents=True, exist_ok=True)
                (home / ROLLOUT).write_text("private")
                self.started_thread(THREAD)
            return turns[len(seen) - 1](self, project)

        monkeypatch.setattr(LocalRunner, "run", run)
        done = []
        job.signals.finished.connect(done.append)
        job.run()
        return seen, done[0]

    return SimpleNamespace(start=start, ledger=ledger, run_id=run_id)


def failing(runner, project):
    (project / "hello.py").write_text("hello = False\n")
    runner.observe_command("pytest", "failed", 1)
    return "Done"


def fixed(runner, project):
    (project / "hello.py").write_text("hello = True\n")
    runner.observe_command("pytest", "1 passed", 0)
    return "Fixed"


def test_a_repair_in_a_copy_continues_the_builds_own_conversation(copy_build):
    seen, result = copy_build.start([failing, fixed])
    assert result["ok"] and result["verification"] == "passed"
    assert len(seen) == 2
    assert seen[0].home is not None and seen[0].resume is None
    assert seen[1].home == seen[0].home and seen[1].resume == THREAD


def test_a_repair_that_continues_does_not_send_the_whole_brief_again(copy_build):
    seen, _result = copy_build.start([failing, fixed])
    assert "The plan" in seen[0].prompt
    assert "failed (exit 1)" in seen[1].prompt
    assert "The plan" not in seen[1].prompt
    assert len(seen[1].prompt) < 2000


@pytest.mark.parametrize("ending", ["passed", "unverified", "failed", "cancelled"])
def test_a_copys_conversation_is_deleted_however_the_build_ends(copy_build, ending):
    def unverified(runner, project):
        (project / "hello.py").write_text("hello = True\n")
        return "BLOCKED: needs an account"

    def broken(runner, project):
        raise RuntimeError("The service stopped.")

    def cancelled(runner, project):
        runner.cancelled.set()
        raise BuildCancelled()

    turns = {"passed": fixed, "unverified": unverified, "failed": broken, "cancelled": cancelled}
    seen, result = copy_build.start([turns[ending]])
    assert result["ok"] is (ending in {"passed", "unverified"})
    assert seen[0].home is not None and not (seen[0].home / ROLLOUT).exists()


def test_retry_after_a_copy_build_still_starts_afresh(copy_build):
    """Work history offers to resume a branch. A copy has none, so nothing is recorded for it."""

    def broken(runner, project):
        raise RuntimeError("The service stopped.")

    copy_build.start([broken])
    assert copy_build.ledger.session(copy_build.run_id) == {}


@pytest.mark.parametrize("who", ["bud", "teammate"])
def test_buds_and_teammates_keep_their_separate_throwaway_sessions(copy_build, who, monkeypatch):
    monkeypatch.setattr("aedrova.connectors.service.evidence", lambda *a, **k: "")
    monkeypatch.setattr("aedrova.teammates.model.prompt", lambda _config: "")
    profile = {
        "bud": {"id": "b", "name": "Ada", "role": "", "instructions": ""},
        "teammate": {"config": {"effort": "balanced", "role": "engineering"}},
    }[who]
    monkeypatch.setattr("aedrova.teammates.model.EFFORT", {"balanced": 60})
    monkeypatch.setattr("aedrova.dots.personality.guidance", lambda _bud: "")
    seen, _result = copy_build.start([fixed], **{who: profile})
    assert seen[0].home is None


def test_a_repair_without_a_kept_conversation_still_gets_the_whole_brief(tmp_path, monkeypatch):
    runner = LocalRunner(lambda _: None)
    runner.evidence_project = tmp_path
    runner.thread_id = THREAD  # an ephemeral thread is gone once its process ends
    monkeypatch.setattr(repair, "changes", lambda _: "M app.py")
    runner.observe_command("pytest", "failed", 1)
    job = SimpleNamespace(
        project=tmp_path,
        runner=runner,
        provider="codex",
        ledger=None,
        signals=SimpleNamespace(progress=SimpleNamespace(emit=lambda _: None)),
    )
    prompts = []
    repair.repair(
        job, "The whole brief", "Done", lambda _p, text, **_k: prompts.append(text) or "x", 1e12
    )
    assert prompts and prompts[0].startswith("The whole brief") and runner.resume_thread is None


@pytest.mark.parametrize("started", [True, False])
def test_an_early_stop_in_a_copy_still_gets_one_more_try(copy_build, monkeypatch, started):
    """Copies had one relaunch before they kept a conversation. They must not lose it."""
    tries = []

    def attempt(self, project, prompt, *, plan):
        tries.append((prompt, self.resume_thread))
        if started:
            self.started_thread(THREAD)
        raise Incomplete("no result")

    def through_the_real_retry_rules(runner, project):
        monkeypatch.setattr(LocalRunner, "_run_codex", attempt)
        runner.thread_id = None
        return runner.codex(project, "The whole brief", plan=False)

    _seen, result = copy_build.start([through_the_real_retry_rules])
    assert not result["ok"] and len(tries) == 2
    if started:
        assert tries[1] == (CONTINUE_TURN, THREAD)
    else:
        assert tries[1][0].startswith("The whole brief") and tries[1][1] is None
