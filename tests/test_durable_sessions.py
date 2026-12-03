"""Build sessions survive a quit, a crash or a time limit, and can be resumed."""

import json
import subprocess
import sys
import time

import pytest

from aedrova.agents import runtime
from aedrova.agents.ledger import RunLedger
from aedrova.agents.runtime import LocalRunner

SERVER = """
import sys, json, time
LOG = LOGPATH
def read(): return json.loads(sys.stdin.readline())
def send(v): print(json.dumps(v), flush=True)
def log(v):
    with open(LOG, 'a') as f: f.write(json.dumps(v) + '\\n')
log({'argv': sys.argv})
x = read(); send({'id': x['id'], 'result': {}})
read()
x = read(); log(x)
send({'id': x['id'], 'result': {'thread': {'id': 'thread-123'}}})
x = read(); log(x); send({'id': x['id'], 'result': {'turn': {'id': 'turn'}}})
time.sleep(SLEEP)
if APPROVAL:
    send({'method': 'item/started', 'params': {'threadId': 'thread-123', 'turnId': 'turn',
          'item': {'id': 'c', 'type': 'commandExecution', 'command': 'npm test'}}})
    send({'id': 91, 'method': 'item/commandExecution/requestApproval', 'params': {
          'threadId': 'thread-123', 'turnId': 'turn', 'itemId': 'c', 'command': 'npm test'}})
    read()
if FINISH:
    send({'method': 'item/completed', 'params': {'threadId': 'thread-123', 'turnId': 'turn',
          'item': {'id': 'm', 'type': 'agentMessage', 'text': 'Done'}}})
    send({'method': 'turn/completed', 'params': {'threadId': 'thread-123',
          'turn': {'id': 'turn', 'status': 'completed'}}})
else:
    send({'method': 'turn/completed', 'params': {'threadId': 'thread-123',
          'turn': {'id': 'turn', 'status': 'failed', 'error': 'stream ended'}}})
sys.stdin.read()
"""


def fake(tmp_path, monkeypatch, *, sleep=0, finish=True, approval=False):
    log = tmp_path / "calls.jsonl"
    binary = tmp_path / "fake-codex"
    body = (
        SERVER.replace("LOGPATH", repr(str(log)))
        .replace("SLEEP", str(sleep))
        .replace("FINISH", str(finish))
        .replace("APPROVAL", str(approval))
    )
    binary.write_text(f"#!{sys.executable}\n" + body)
    binary.chmod(0o700)
    monkeypatch.setattr(runtime, "executable", lambda _name: str(binary))
    original = subprocess.Popen

    def launch(command, *args, **kwargs):
        if command[0] == str(binary):
            command = [sys.executable, *command]
        return original(command, *args, **kwargs)

    monkeypatch.setattr("aedrova.agents.codex_approvals.subprocess.Popen", launch)
    return log


def calls(log):
    return [json.loads(line) for line in log.read_text().splitlines()]


def runner_for(tmp_path, **kwargs):
    runner = LocalRunner(lambda _text: None, lambda *_: True, **kwargs)
    runner.permission_mode = "full"
    return runner


def test_a_build_keeps_its_session_and_reports_the_thread(tmp_path, monkeypatch):
    log = fake(tmp_path, monkeypatch)
    project = tmp_path / "project"
    project.mkdir()
    seen = []
    runner = runner_for(tmp_path, timeout=10)
    runner.session_home = tmp_path / "session"
    runner.on_session = seen.append
    assert runner.run("codex", project, "Build it", plan=False) == "Done"
    start = calls(log)[1]
    assert start["method"] == "thread/start"
    assert start["params"]["ephemeral"] is False
    assert runner.thread_id == "thread-123"
    assert seen == ["thread-123"]
    assert (tmp_path / "session").is_dir()
    if sys.platform != "win32":  # Windows has no POSIX modes
        assert oct((tmp_path / "session").stat().st_mode & 0o777) == "0o700"


def test_without_a_session_home_the_run_stays_ephemeral(tmp_path, monkeypatch):
    log = fake(tmp_path, monkeypatch)
    runner = runner_for(tmp_path, timeout=10)
    assert runner.run("codex", tmp_path, "Plan it", plan=True) == "Done"
    assert calls(log)[1]["params"]["ephemeral"] is True


def test_resuming_continues_the_same_thread(tmp_path, monkeypatch):
    log = fake(tmp_path, monkeypatch)
    runner = runner_for(tmp_path, timeout=10)
    runner.session_home = tmp_path / "session"
    runner.resume_thread = "thread-123"
    assert runner.run("codex", tmp_path, "Carry on", plan=False) == "Done"
    resume = calls(log)[1]
    assert resume["method"] == "thread/resume"
    assert resume["params"]["threadId"] == "thread-123"
    assert resume["params"]["cwd"] == str(tmp_path)
    turn = calls(log)[2]
    assert turn["params"]["threadId"] == "thread-123"
    assert turn["params"]["input"][0]["text"] == "Carry on"


def test_a_silent_provider_stops_at_the_idle_limit(tmp_path, monkeypatch):
    fake(tmp_path, monkeypatch, sleep=5)
    runner = runner_for(tmp_path, timeout=60)
    runner.idle_timeout = 1
    began = time.monotonic()
    with pytest.raises(TimeoutError, match="no activity"):
        runner.run("codex", tmp_path, "Build", plan=False)
    assert time.monotonic() - began < 4


def test_an_early_stop_continues_the_thread_up_to_three_times(tmp_path, monkeypatch):
    log = fake(tmp_path, monkeypatch, finish=False)
    runner = runner_for(tmp_path, timeout=30)
    runner.session_home = tmp_path / "session"
    attempts = []
    monkeypatch.setattr(runner, "made_progress", lambda before: attempts.append(before) or True)
    with pytest.raises(RuntimeError):
        runner.run("codex", tmp_path, "Build", plan=False)
    methods = [c.get("method") for c in calls(log) if "method" in c]
    assert methods.count("thread/start") == 1
    assert methods.count("thread/resume") == runtime.MAX_CONTINUES


def test_an_early_stop_without_progress_is_not_retried(tmp_path, monkeypatch):
    log = fake(tmp_path, monkeypatch, finish=False)
    runner = runner_for(tmp_path, timeout=30)
    runner.session_home = tmp_path / "session"
    monkeypatch.setattr(runner, "made_progress", lambda before: False)
    with pytest.raises(RuntimeError):
        runner.run("codex", tmp_path, "Build", plan=False)
    methods = [c.get("method") for c in calls(log) if "method" in c]
    assert methods.count("thread/resume") == 0


def test_the_ledger_keeps_a_session_and_hands_it_to_a_resumed_run(tmp_path):
    ledger = RunLedger(tmp_path / "ledger")
    run_id, _ = ledger.enqueue("u", "w", "Add login", {"project": "/p"})
    session = {"thread": "thread-123", "branch": "aedrova/add-login", "project": "/p"}
    ledger.set_session(run_id, session)
    assert ledger.session(run_id) == session
    ledger.update(run_id, "interrupted")
    again, created = ledger.enqueue("u", "w", "Add login", {"project": "/p"}, resume=session)
    assert created and again != run_id
    row = next(r for r in ledger.rows("u", "w") if r["id"] == again)
    assert json.loads(row["resume"]) == session
    assert ledger.session(run_id) == session


def git_repo(tmp_path):
    folder = tmp_path / "repo"
    folder.mkdir()
    for command in (
        ["git", "init", "-q", "-b", "main"],
        [
            "git",
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "start",
        ],
        ["git", "checkout", "-q", "-b", "aedrova/add-login"],
    ):
        subprocess.run(command, cwd=folder, check=True)
    return folder


def test_a_saved_session_resumes_on_its_own_branch(tmp_path):
    from aedrova.desktop.builds import resumed_branch

    folder = git_repo(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    session = {
        "thread": "t",
        "home": str(home),
        "project": str(folder),
        "branch": "aedrova/add-login",
        "base_branch": "main",
        "base_commit": "abc",
    }
    run = resumed_branch(session)
    assert run.branch == "aedrova/add-login" and run.base_branch == "main"
    assert run.folder == folder.resolve()


def test_a_session_whose_branch_was_switched_away_is_refused(tmp_path):
    from aedrova.desktop.builds import resumed_branch

    folder = git_repo(tmp_path)
    subprocess.run(["git", "checkout", "-q", "main"], cwd=folder, check=True)
    home = tmp_path / "home"
    home.mkdir()
    session = {
        "thread": "t",
        "home": str(home),
        "project": str(folder),
        "branch": "aedrova/add-login",
    }
    with pytest.raises(ValueError, match="not checked out"):
        resumed_branch(session)


def test_a_session_whose_conversation_was_deleted_is_refused(tmp_path):
    from aedrova.desktop.builds import resumed_branch

    folder = git_repo(tmp_path)
    session = {
        "thread": "t",
        "home": str(tmp_path / "gone"),
        "project": str(folder),
        "branch": "aedrova/add-login",
    }
    with pytest.raises(ValueError, match="session is gone"):
        resumed_branch(session)


def test_the_saved_sign_in_copy_is_removed_after_each_attempt(tmp_path, monkeypatch):
    fake(tmp_path, monkeypatch)
    codex_home = tmp_path / "codex-home"
    codex_home.mkdir()
    (codex_home / "auth.json").write_text("{}")
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    runner = runner_for(tmp_path, timeout=10)
    runner.session_home = tmp_path / "session"
    runner.run("codex", tmp_path, "Build", plan=False)
    assert not (tmp_path / "session" / "auth.json").exists()


def test_a_run_without_a_kept_session_is_never_resumed(tmp_path, monkeypatch):
    log = fake(tmp_path, monkeypatch, finish=False)
    runner = runner_for(tmp_path, timeout=30)
    monkeypatch.setattr(runner, "made_progress", lambda before: True)
    with pytest.raises(RuntimeError):
        runner.run("codex", tmp_path, "Plan", plan=True)
    methods = [c.get("method") for c in calls(log) if "method" in c]
    assert "thread/resume" not in methods
    assert "Retry in Work history" not in runner.idle_message()


def test_time_spent_waiting_for_an_approval_is_not_inactivity(tmp_path, monkeypatch):
    fake(tmp_path, monkeypatch, approval=True)

    def slow_yes(_tool, _data):
        time.sleep(2.5)
        return True

    runner = LocalRunner(lambda _text: None, slow_yes, timeout=30)
    runner.permission_mode = "ask"
    runner.idle_timeout = 2
    assert runner.run("codex", tmp_path, "Build", plan=False) == "Done"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps no sessions")
def test_a_resumed_run_records_its_own_session(tmp_path):
    from aedrova.agents.branch import BranchRun
    from aedrova.desktop.builds import BuildJob

    ledger = RunLedger(tmp_path / "ledger")
    run_id, _ = ledger.enqueue("u", "w", "Add login", {"p": 1})
    job = BuildJob(None, str(tmp_path), "Add login", "codex", False)
    job.ledger, job.run_id = ledger, run_id
    home = tmp_path / "kept"
    run = BranchRun(tmp_path, "aedrova/add-login", "main", "abc")
    job.keep_session(run, home=home)
    assert job.runner.session_home == home
    job.runner.on_session("thread-9")
    assert ledger.session(run_id)["thread"] == "thread-9"
    assert ledger.session(run_id)["home"] == str(home)


def test_stopping_a_run_reports_cancelled_not_a_failure(tmp_path, monkeypatch):
    from aedrova.agents.runtime import BuildCancelled, Incomplete

    runner = runner_for(tmp_path, timeout=10)

    def stopped(*_args, **_kwargs):
        runner.cancelled.set()  # the person pressed Stop and the provider exited
        raise Incomplete("no result")

    monkeypatch.setattr(runner, "_run_codex", stopped)
    with pytest.raises(BuildCancelled):
        runner.run("codex", tmp_path, "Build", plan=False)
