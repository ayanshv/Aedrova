"""Resumable build sessions on Windows, where the sandbox setup shares the one Codex home."""

import os
import sys
import time

import pytest

from aedrova.agents import runtime, windows_sandbox


def kept_home(tmp_path):
    home = tmp_path / "codex-runtime"
    (home / ".sandbox").mkdir(parents=True)
    (home / ".sandbox" / "setup.json").write_text("{}")
    (home / "cap_sid").write_text("sid")
    day = home / "sessions" / "2026" / "12" / "03"
    day.mkdir(parents=True)
    (day / "rollout-2026-12-03T10-00-00-thread-a.jsonl").write_text("a")
    (day / "rollout-2026-12-03T11-00-00-thread-b.jsonl").write_text("b")
    (home / "auth.json").write_text("{}")
    (home / "log").mkdir()
    return home, day


def test_after_a_run_windows_keeps_sessions_and_its_sandbox_setup(tmp_path):
    home, day = kept_home(tmp_path)
    windows_sandbox.discard_run_state(home, keep_sessions=True)
    assert (home / ".sandbox" / "setup.json").exists() and (home / "cap_sid").exists()
    assert (day / "rollout-2026-12-03T10-00-00-thread-a.jsonl").exists()
    assert not (home / "auth.json").exists() and not (home / "log").exists()


def test_old_kept_sessions_are_pruned(tmp_path):
    home, day = kept_home(tmp_path)
    old = day / "rollout-2026-12-03T10-00-00-thread-a.jsonl"
    stale = time.time() - (windows_sandbox.SESSION_DAYS + 1) * 86400
    os.utime(old, (stale, stale))
    windows_sandbox.discard_run_state(home, keep_sessions=True)
    assert not old.exists()
    assert (day / "rollout-2026-12-03T11-00-00-thread-b.jsonl").exists()


def test_without_kept_sessions_windows_still_clears_everything_but_the_setup(tmp_path):
    home, _day = kept_home(tmp_path)
    windows_sandbox.discard_run_state(home)
    assert not (home / "sessions").exists()
    assert (home / ".sandbox").exists()


def test_a_finished_windows_run_forgets_only_its_own_thread(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    home, day = kept_home(tmp_path)
    runtime.forget_session(home, "thread-a")
    assert not (day / "rollout-2026-12-03T10-00-00-thread-a.jsonl").exists()
    assert (day / "rollout-2026-12-03T11-00-00-thread-b.jsonl").exists()
    assert (home / ".sandbox").exists()


def test_a_finished_mac_run_removes_its_whole_session_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    home = tmp_path / "session"
    home.mkdir()
    (home / "x").write_text("x")
    runtime.forget_session(home, "thread-a")
    assert not home.exists()


def test_forgetting_never_matches_a_wildcard_thread(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    home, day = kept_home(tmp_path)
    with pytest.raises(ValueError):
        runtime.forget_session(home, "*")
    assert len(list(day.iterdir())) == 2


def test_a_windows_build_keeps_its_session_in_the_lasting_codex_home(tmp_path, monkeypatch):
    from aedrova.agents.branch import BranchRun
    from aedrova.agents.ledger import RunLedger
    from aedrova.desktop.builds import BuildJob

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(windows_sandbox, "state_folder", lambda: tmp_path / "codex-runtime")
    ledger = RunLedger(tmp_path / "ledger")
    run_id, _ = ledger.enqueue("u", "w", "Add login", {"p": 1})
    job = BuildJob(None, str(tmp_path), "Add login", "codex", False)
    job.ledger, job.run_id = ledger, run_id
    job.keep_session(BranchRun(tmp_path, "aedrova/add-login", "main", "abc"))
    assert job.runner.session_home == tmp_path / "codex-runtime"
    job.runner.on_session("thread-9")
    assert ledger.session(run_id)["home"] == str(tmp_path / "codex-runtime")


def test_an_ephemeral_windows_run_leaves_other_builds_sessions_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    home, day = kept_home(tmp_path)
    monkeypatch.setattr(windows_sandbox, "state_folder", lambda: home)
    with runtime.codex_home("aedrova-plan-"):
        pass
    assert (day / "rollout-2026-12-03T10-00-00-thread-a.jsonl").exists()
    assert not (home / "auth.json").exists()
