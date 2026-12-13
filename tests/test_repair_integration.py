"""A real local edit, failing test process, correction, retest and Git delivery gate."""

import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from aedrova.agents import branch, checks, repair
from aedrova.agents.runtime import LocalRunner


@pytest.mark.parametrize("fix", [True, False])
def test_real_check_and_delivery(tmp_path, fix):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

    git("init", "-q", "-b", "main")
    (tmp_path / "test_sum.py").write_text(
        "import unittest\nfrom addition import add\nclass Addition(unittest.TestCase):\n"
        "    def test_add(self): self.assertEqual(add(3, 2), 5)\n"
    )
    git("add", "test_sum.py")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.test",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "Base",
    )
    run = branch.start(tmp_path, "add")
    runner = LocalRunner(lambda _: None)
    runner.evidence_project = tmp_path
    job = SimpleNamespace(
        project=tmp_path,
        runner=runner,
        provider="codex",
        ledger=None,
        signals=SimpleNamespace(progress=SimpleNamespace(emit=lambda _: None)),
    )

    def check():
        result = subprocess.run(
            [sys.executable, "-B", "-m", "unittest"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        runner.observe_command("python -m unittest", result.stderr, result.returncode)

    (tmp_path / "addition.py").write_text("def add(a,b): return a-b\n")
    check()
    assert checks.assess(tmp_path, runner.command_results, True) == "failed"
    attempts = []

    def implement(project, prompt, *, plan):
        assert not plan and "failed (exit 1)" in prompt
        attempts.append(prompt)
        if fix:
            (project / "addition.py").write_text("def add(a,b): return a+b\n")
        check()
        return "Done"

    repair.repair(job, "Implement addition", "Done", implement, time.monotonic())
    assert len(attempts) == 1
    status = checks.assess(tmp_path, runner.command_results, True)
    assert status == ("passed" if fix else "failed")
    outcome = branch.settle(run, "auto", "addition", verification=status)
    assert bool(outcome["commit"]) is fix
    assert not outcome["pushed"]


def test_pending_bud_gets_one_reconciliation_turn(tmp_path, monkeypatch):
    runner = LocalRunner(lambda _: None)
    runner.evidence_project = tmp_path
    monkeypatch.setattr(repair, "changes", lambda _: "M app.py")
    runner.observe_command("pytest", "1 passed", 0)
    job = SimpleNamespace(
        project=tmp_path,
        runner=runner,
        provider="codex",
        ledger=None,
        assignments={"bud-123": {"resolved": False}},
        signals=SimpleNamespace(progress=SimpleNamespace(emit=lambda _: None)),
    )
    calls = []

    def follow(project, prompt, *, plan):
        calls.append(prompt)
        return "Still pending"

    repair.repair(job, "Implement", "Done", follow, time.monotonic())
    assert len(calls) == 1 and "bud-123" in calls[0] and "reconciliation" in calls[0]


def test_unittest_zero_tests_cannot_unlock_delivery(tmp_path):
    runner = LocalRunner(lambda _: None)
    runner.evidence_project = tmp_path
    runner.observe_command("python -m unittest", "Ran 0 tests in 0.000s\nOK", 0)
    assert checks.assess(tmp_path, runner.command_results, True) == "unknown"
    assert "passed" not in checks.report(runner.command_results)
