"""A build from the list opens as its own chat on the Build page, not in a window over it."""

from datetime import UTC, datetime, timedelta

import pytest
from PySide6.QtCore import Qt
from test_background_builds import configured

from aedrova.desktop.builds import BuildDialog
from aedrova.desktop.execution import execution_queue, scope
from aedrova.desktop.projects import binding


def built(qtbot, tmp_path, monkeypatch, state="completed", task="a python only calculator"):
    window, _, root = configured(qtbot, tmp_path, monkeypatch)
    window.resize(1300, 850)
    window.show()
    queue = execution_queue(window)
    queue.timer.stop()
    settings = {**scope(binding(window)), "origin_channel": "c"}
    run, _ = queue.ledger.enqueue("u", "w", task, settings)
    queue.ledger.save_channels(run, {"c"})
    queue.ledger.update(run, state, project=root)
    return window, queue, run


def saved(text, at):
    return {
        "id": f"agent-{text}",
        "body": text,
        "agent_name": "Aedrova",
        "sender_id": "agent:Aedrova",
        "channel_id": "c",
        "parent_id": None,
        "sequence": 0,
        "created_at": at.isoformat(),
    }


def reply(window, text, *, seconds=0):
    at = datetime.now(UTC) + timedelta(seconds=seconds)
    window.connected.agent_replies.setdefault(("w", "c"), []).append(saved(text, at))


def test_a_past_build_opens_as_its_chat(qtbot, tmp_path, monkeypatch):
    window, queue, run = built(qtbot, tmp_path, monkeypatch)
    reply(window, "An older answer.", seconds=-900)
    reply(window, "Made the calculator.")
    queue.ledger.set_summary(run, (1, 20, 0, ["calc.py"]))
    window.set_mode("build")
    window.build_page.run_cards[run].click()
    page = window.build_page
    assert queue.dialog is None
    assert page.home.isHidden() and not page.run_area.isHidden()
    assert page.prompt.text() == "a python only calculator"
    assert page.result.text() == "Made the calculator." and not page.result.isHidden()
    assert "calc.py" in page.past.details.text()
    page.new_build.click()
    assert not page.home.isHidden() and page.past.row is None


def test_the_sidebar_opens_it_from_a_channel_too(qtbot, tmp_path, monkeypatch):
    window, queue, run = built(qtbot, tmp_path, monkeypatch)
    window.agent_runs.open_run(run)
    assert window.mode_switch.mode == "build" and queue.dialog is None
    assert window.pages.currentWidget() is window.build_page
    assert window.build_page.past.row["id"] == run


def test_a_stopped_build_says_so_and_can_be_retried(qtbot, tmp_path, monkeypatch):
    window, queue, run = built(qtbot, tmp_path, monkeypatch, "failed")
    queue.ledger.set_problem(run, "Weekly AI allowance reached.")
    window.agent_runs.open_run(run)
    past = window.build_page.past
    assert "Did not finish" in past.status.text()
    assert "Weekly AI allowance reached." in past.details.text()
    assert not past.retry.isHidden() and past.review.isHidden() and past.cancel.isHidden()


def test_a_stopped_build_never_borrows_a_later_reply(qtbot, tmp_path, monkeypatch):
    window, queue, run = built(qtbot, tmp_path, monkeypatch, "interrupted")
    reply(window, "Something else.")
    window.agent_runs.open_run(run)
    assert window.build_page.result.isHidden()


def test_its_changes_open_beside_it(qtbot, tmp_path, monkeypatch):
    window, queue, run = built(qtbot, tmp_path, monkeypatch)
    window.agent_runs.open_run(run)
    page = window.build_page
    assert page.side.isHidden()  # no empty panel waiting for a build that is over
    opened = []
    monkeypatch.setattr(
        BuildDialog, "open_review_panel", lambda self, preview=False: opened.append(self)
    )
    monkeypatch.setattr(BuildDialog, "open_review", lambda self: pytest.fail("a window opened"))
    page.past.review.click()
    assert len(opened) == 1 and page.shows(opened[0])
    assert not page.shows(object())  # another build's changes do not land here


def test_a_live_answer_does_not_replace_the_past_one(qtbot, tmp_path, monkeypatch):
    window, queue, run = built(qtbot, tmp_path, monkeypatch)
    reply(window, "Made the calculator.")
    page = window.build_page
    monkeypatch.setattr(window, "start_agent_request", lambda *a, **k: True)
    window.set_mode("build")
    page.submit("add a signup form")
    window.agent_runs.open_run(run)
    page.show_result("Added the form.")
    assert page.result.text() == "Made the calculator."
    page.show_run()
    assert page.prompt.text() == "add a signup form" and page.result.text() == "Added the form."


def test_it_closes_when_access_ends(qtbot, tmp_path, monkeypatch):
    window, queue, run = built(qtbot, tmp_path, monkeypatch)
    window.agent_runs.open_run(run)
    window.account_dialog.session_closed.emit()
    page = window.build_page
    assert page.past.row is None and not page.home.isHidden()
    assert "calculator" not in page.prompt.text()


def test_a_reply_from_an_unvisited_channel_is_fetched(qtbot, tmp_path, monkeypatch):
    window, queue, run = built(qtbot, tmp_path, monkeypatch)
    row = saved("From history.", datetime.now(UTC))
    service = window.connected.account.service
    service.agent_reply_history = lambda w, c, parent=None: [row]
    window.agent_runs.open_run(run)
    qtbot.waitUntil(lambda: window.build_page.result.text() == "From history.", timeout=5000)


def test_the_limit_takes_the_place_of_the_typing_hint(qtbot, tmp_path, monkeypatch):
    window, _, _ = built(qtbot, tmp_path, monkeypatch)
    window.set_mode("build")
    page = window.build_page
    window.workspace_usage.set_note("This month’s AI limit is reached. Resets Jan 1.")
    assert not page.limit_note.isHidden() and page.hint.isHidden()
    qtbot.wait(50)
    gap = page.limit_note.y() - page.composer.geometry().bottom()
    assert 0 < gap <= 16 and page.limit_note.height() <= 24
    window.workspace_usage.set_note("")
    assert page.limit_note.isHidden() and not page.hint.isHidden()


def test_the_answer_reads_as_text_not_markdown_marks(qtbot, tmp_path, monkeypatch):
    window, queue, run = built(qtbot, tmp_path, monkeypatch)
    reply(window, "Built it.\n\n- `calc.py` holds the **logic**")
    window.agent_runs.open_run(run)
    qtbot.wait(300)  # the language pass runs after the page is drawn
    shown = window.build_page.result.labels()
    assert shown and all(part.textFormat() == Qt.TextFormat.RichText for part in shown)
    assert "**" not in window.build_page.result.plain_text()
