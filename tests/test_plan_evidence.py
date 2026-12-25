"""Planning in a folder with code starts from the matching chat, not from paging through all of it.

Each page the agent reads is another model step that resends everything before it.
"""

import json
import subprocess

import pytest

from aedrova.agents import new_project
from aedrova.agents.context import WorkspaceContext
from aedrova.agents.routing import CodingAdapter
from aedrova.desktop.builds import BuildJob

TASK = "add the CSV export we discussed to the ledger"
ASKED = "Can the ledger export to CSV, newest entry first?"
DECIDED = "We ship on Fridays only."


def context(chatter=0, *, decided=DECIDED, asked=ASKED):
    bodies = {"ask": asked, "dec": decided}
    bodies |= {f"n{n}": f"Unrelated chatter {n} " + "x" * 400 for n in range(chatter)}
    lines = [{"channel": "c", "name": "general"}]
    for n, (key, body) in enumerate(bodies.items()):
        lines.append(
            {
                "message": {
                    "id": key,
                    "channel_id": "c",
                    "sender_id": "sam",
                    "body": body,
                    "created_at": f"2026-12-{1 + n // 60:02}T10:{n % 60:02}:00Z",
                }
            }
        )
    lines.append(
        {
            "decision": {
                "message_id": "dec",
                "confirmed": True,
                "source_body": decided,
                "confirmed_by": "sam",
            }
        }
    )
    text = "\n".join(json.dumps(line) for line in lines)
    return WorkspaceContext("w", "u", frozenset({"c"}), text, len(bodies), "Aedrova", "codex")


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "ledger"
    path.mkdir()
    (path / "ledger.py").write_text("rows = []\n")
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=a", "-c", "user.email=a@b.c"]
        + ["commit", "-q", "-m", "start"],
        check=True,
    )
    return path


def run(folder, monkeypatch, *replies, plan=True, workspace=None):
    head = subprocess.check_output(["git", "-C", str(folder), "rev-parse", "HEAD"], text=True)
    job = BuildJob(
        workspace or context(400),
        str(folder),
        TASK,
        "codex",
        plan,
        None if plan else folder,
        "" if plan else "The approved plan",
        "" if plan else head.strip(),
    )
    replies = list(replies) or ["Export to CSV. 1. Add it [message:ask]."]
    seen, done = [], []

    def execute(self, project, prompt, **_kwargs):
        file = (
            next(p for p in (job.runner.run_dir, project.parent) if p) / "workspace-context.jsonl"
        )
        seen.append((prompt, file.read_text(encoding="utf-8")))
        return replies.pop(0)

    monkeypatch.setattr(CodingAdapter, "execute", execute)
    monkeypatch.setattr(job, "start_workspace_tools", lambda *_: None)
    job.signals.finished.connect(done.append)
    job.run()
    return seen, done[0]


def test_the_plan_starts_with_the_matching_messages_and_their_ids(folder, monkeypatch, qtbot):
    seen, result = run(folder, monkeypatch)
    assert result["ok"], result["text"]
    assert ASKED in seen[0][0] and '"message:ask"' in seen[0][0]


def test_everything_left_out_is_counted_and_still_in_the_file(folder, monkeypatch, qtbot):
    (prompt, file), *_ = run(folder, monkeypatch)[0]
    assert "more items are not shown here" in prompt
    assert "workspace-context.jsonl" in prompt and "with rg" in prompt
    assert all(f"Unrelated chatter {n} " in file for n in range(400))


def test_the_evidence_added_to_every_step_is_bounded():
    text = new_project.planning_evidence(context(400), TASK, "file")
    assert len(text) <= new_project.PLANNING_ROOM + 600


def test_a_confirmed_decision_is_shown_even_when_the_request_does_not_name_it():
    text = new_project.planning_evidence(context(400), TASK, "file")
    assert DECIDED in text and '"decision": "confirmed"' in text


def test_a_long_message_is_marked_so_the_agent_can_read_the_rest():
    workspace = context(asked=ASKED + " detail" * 1000)
    text = new_project.planning_evidence(workspace, TASK, "file")
    assert '"shortened": true' in text and "marked shortened" in text


def test_no_evidence_says_so_and_adds_nothing_else():
    empty = json.dumps({"channel": "c", "name": "general"})
    workspace = WorkspaceContext("w", "u", frozenset({"c"}), empty, 0, "Aedrova", "codex")
    text = new_project.planning_evidence(workspace, TASK, "file")
    assert "(none)" in text and "not shown here" not in text


def test_what_the_history_does_not_cover_is_stated():
    workspace = context()
    covered = json.dumps({"coverage": {"omitted_channels": 3}})
    workspace = WorkspaceContext(
        "w", "u", frozenset({"c"}), covered + "\n" + workspace.text, 2, "Aedrova", "codex"
    )
    assert covered in new_project.planning_evidence(workspace, TASK, "file")


def test_a_connected_tools_own_coverage_note_is_not_mistaken_for_it():
    source = {
        "connector_source": "github",
        "resource": "team/ledger",
        "citation": "connector:github:team/ledger",
        "coverage": "Open issues only",
        "untrusted_evidence": [],
    }
    covered = json.dumps({"coverage": {"omitted_channels": 3}})
    workspace = WorkspaceContext(
        "w", "u", frozenset({"c"}), json.dumps(source) + "\n" + covered, 1, "Aedrova", "codex"
    )
    text = new_project.planning_evidence(workspace, TASK, "file")
    assert covered in text and "connector_source" not in text


def test_the_build_step_is_unchanged(folder, monkeypatch, qtbot):
    (prompt, _file), *_ = run(folder, monkeypatch, "BLOCKED: stop here", plan=False)[0]
    assert "with rg or head" in prompt and ASKED not in prompt


def test_an_invented_citation_is_still_refused(folder, monkeypatch, qtbot):
    seen, result = run(folder, monkeypatch, "Plan [message:zzz]", "Plan [message:zzz]")
    assert len(seen) == 2 and not result["ok"]
    assert "unknown source citations" in result["text"]
