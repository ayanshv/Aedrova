import io
import json
import subprocess

import pytest

from aedrova.agents import checkout, project_context
from aedrova.runner.process import AppProcess


def test_git_project_retrieval_uses_inventory_without_walking_ignored_trees(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("scratch/\n")
    (tmp_path / "scratch").mkdir()
    (tmp_path / "scratch" / "draft.md").write_text("old decision")
    (tmp_path / "auth.py").write_text("def authenticate(): pass")

    def unexpected_walk(*args, **kwargs):
        pytest.fail("Git already enumerated the project")

    monkeypatch.setattr(project_context.os, "walk", unexpected_walk)
    rows = project_context.project_evidence(tmp_path, "authentication").splitlines()
    assert [json.loads(row)["project_file"]["path"] for row in rows[1:]] == ["auth.py"]


def test_unreadable_git_inventory_stops_snapshot(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / ".git").write_text("invalid git metadata")
    (source / "ignored.txt").write_text("local scratch data")
    with pytest.raises(ValueError, match="Git operation failed"):
        checkout.prepare(source, tmp_path / "builds")


def test_process_logs_are_bounded_even_without_newlines():
    class Output(io.StringIO):
        def readline(self, size=-1):
            assert 0 < size <= 4096
            return super().readline(size)

    lines = []
    AppProcess.read_output(Output("x" * 16000 + "\nfinished\n"), lines)
    assert lines[-1] == "finished"
    assert all(len(line) <= 400 for line in lines)


def test_late_symbol_in_large_text_is_selected(tmp_path):
    (tmp_path / "billing.py").write_text("# note\n" * 6000 + "def reconcile_invoices(): pass")
    result = project_context.project_evidence(tmp_path, "reconcile_invoices")
    record = json.loads(result.splitlines()[1])["project_file"]
    assert "reconcile_invoices" in record["text"] and record["start_line"] > 1
    assert len(record["text"]) <= 8000 and record["truncated"]
