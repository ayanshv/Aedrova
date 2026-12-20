import json

from test_background_builds import configured, one_question

from aedrova.agents.live_items import LiveItems
from aedrova.agents.runtime import clarification_question
from aedrova.desktop.execution import execution_queue, scope
from aedrova.desktop.projects import binding


def test_public_deltas_ignore_reasoning_and_replayed_completion():
    seen = []
    live = LiveItems(seen.append)
    data = {"itemId": "a", "delta": "Hello"}
    live.accept("item/reasoning/textDelta", data)
    assert not seen
    live.accept("item/agentMessage/delta", data)
    assert seen == [("message", "a", "Hello")]
    complete = {"item": {"id": "a"}}
    assert live.accept("item/completed", complete)
    assert not live.accept("item/completed", complete)
    assert not live.accept("item/agentMessage/delta", data)
    assert seen[-1] == ("end", "a", "")


def test_recovered_question_does_not_launch_a_model(qtbot, tmp_path, monkeypatch):
    window, _, root = configured(qtbot, tmp_path, monkeypatch)
    queue = execution_queue(window)
    saved = scope(binding(window))
    saved["origin_channel"] = window.channel_id
    run, _ = queue.ledger.enqueue("u", "w", "Build hello", saved)
    queue.ledger.update(run, "running")
    question = clarification_question(one_question())
    queue.ledger.save_question(run, question)
    queue.ledger.recover()
    assert queue.ledger.rows("u", "w")[0]["state"] == "interrupted"
    queue.ledger.update(run, "queued")
    queue.tick()
    dialog = window.build_dialog
    assert dialog.clarification == question
    assert dialog.prompt_card in window.agent_feed.cards()
    assert dialog.job is None and not list(root.iterdir())
    dialog.cancel()


def test_terminal_and_diff_survive_folding(qtbot, tmp_path):
    from test_connected import setup

    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.set_status("Aedrova", "Working")
    feed.add_event("Running: pytest")
    feed.add_event("$ pytest\n1 passed\nExit code: 0")
    feed.add_event("Files changed: " + json.dumps([{"path": "app.py", "diff": "+hello"}]))
    checklist = feed.status_row.checklist
    checklist.output_button.click()
    assert "1 passed" in checklist.output.toPlainText()
    assert "+hello" in checklist.output.toPlainText()
    feed.finish_with_result("Done")
    from aedrova.desktop.agent_components import StepSummary

    summary = feed.reply_row.findChild(StepSummary)
    assert "+hello" in summary.list.output.toPlainText()


def test_planning_thread_matches_only_original_evidence_and_owner(tmp_path):
    from dataclasses import replace

    from aedrova.agents.context import WorkspaceContext
    from aedrova.agents.ledger import RunLedger

    ledger = RunLedger(tmp_path / "ledger")
    context = WorkspaceContext("w", "u", frozenset({"c"}), "original", 1, "Studio", "codex")
    run, _ = ledger.enqueue("u", "w", "Build", {"folder": "project"})
    ledger.update(run, "running")
    digest, thread = ledger.planning_thread(run, context, "codex")
    assert digest and not thread
    ledger.save_planning_thread(run, digest, "thread-123")
    ledger.save_question(run, {"title": "Pick"})
    for other in (
        replace(context, user_id="other"),
        replace(context, workspace_id="other"),
        replace(context, text="new"),
        replace(context, channel_ids=frozenset()),
    ):
        assert not ledger.planning_thread(run, other, "codex")[1]
    assert not ledger.planning_thread(run, context, "claude_code")[1]
    ledger.discard_question(run, "other", "w")
    assert ledger.planning_thread(run, context, "codex")[1] == "thread-123"
    ledger.discard_question(run, "u", "w")
    row = ledger.rows("u", "w")[0]
    assert not row["question"] and not row["planning"]
