"""The four worst findings of the Dec 23 UI audit."""

from datetime import UTC, datetime

from PySide6.QtWidgets import QLabel
from test_build_tab import setup

from aedrova.desktop.execution import RunHistory, execution_queue
from aedrova.desktop.theme import DARK, LIGHT


def _signed_in(window, monkeypatch):
    queue = execution_queue(window)
    queue.timer.stop()
    monkeypatch.setattr(queue, "identity", lambda: "u")
    monkeypatch.setattr("aedrova.desktop.execution.authorize", lambda *a: set())
    window.workspace_id = "w"
    return queue


def _finished(queue, task="a python only calculator", project=""):
    run, _ = queue.ledger.enqueue("u", "w", task, {})
    queue.ledger.update(run, "completed", project=project)
    return run


def test_finished_builds_show_on_the_build_page(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    queue = _signed_in(window, monkeypatch)
    monkeypatch.setattr(window, "current_user", lambda: type("U", (), {"id": "u"})())
    run = _finished(queue)
    window.build_page.refresh()
    cards = window.build_page.run_cards
    assert list(cards) == [run]
    words = " ".join(w.text() for w in window.build_page.findChildren(QLabel))
    assert "a python only calculator" in words and "Done" in words
    assert "No sessions yet" not in words


def test_opening_a_build_leads_with_the_result_not_token_counts(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    queue = _signed_in(window, monkeypatch)
    run = _finished(queue, project=str(tmp_path))
    queue.ledger.record_usage(
        run, "building", "p", 26.1, {"input_tokens": 9752, "output_tokens": 179}
    )
    dialog = RunHistory(queue)
    qtbot.addWidget(dialog)
    dialog.show()
    shown = dialog.details.toPlainText()
    assert "input" not in shown and "9752" not in shown
    assert dialog.usage.isHidden() and "9752" in dialog.usage.toPlainText()
    assert dialog.review.isVisible() and dialog.review.property("role") == "primary"
    assert not dialog.cancel.isVisible()  # nothing is queued, so no dead button
    dialog.usage_toggle.click()
    assert dialog.usage.isVisible()


def test_short_messages_sit_close_together():
    from aedrova.desktop import conversation

    assert conversation.MESSAGE_AIR <= 6


def test_a_reached_limit_says_when_it_returns(qtbot, tmp_path):
    from aedrova.desktop.workspace_usage import WorkspaceUsage

    window, _ = setup(qtbot, tmp_path)
    meter = WorkspaceUsage(window)
    qtbot.addWidget(meter)
    soon = int(datetime.now(UTC).timestamp()) + 3 * 3600 + 120
    meter.show_balance(
        {
            "status": "active",
            "weekly_budget": 100,
            "weekly_spent": 10,
            "weekly_settled": 10,
            "five_hour_budget": 100,
            "five_hour_spent": 100,
            "five_hour_settled": 100,
            "available": 0,
            "five_hour_reset_at": soon,
        }
    )
    assert meter.remaining.text() == "Limit reached" and meter.bar.value() == 100
    assert not meter.note.isHidden() and meter.note.text().startswith("AI resets in 3 h")
    assert window.build_page.limit_note.text() == meter.note.text()
    assert not window.build_page.limit_note.isHidden()


def test_the_accent_is_orange_and_readable():
    def lum(value):
        parts = [int(value[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        a, b, c = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * a + 0.7152 * b + 0.0722 * c

    assert LIGHT.accent.upper() == "#E03202" == DARK.accent.upper()
    assert (lum(LIGHT.primary_text) + 0.05) / (lum(LIGHT.accent) + 0.05) >= 4.5


def test_build_home_offers_five_starting_points(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.set_mode("build")
    page = window.build_page
    assert [s.text() for s in page.starters] == [
        "Website",
        "Mobile app",
        "Dashboard",
        "Automation",
        "Repository",
    ]
    page.starters[0].click()
    assert page.composer.editor.toPlainText().startswith("Build a website")


def test_recent_build_controls_wait_until_there_is_something(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.set_mode("build")
    page = window.build_page
    assert page.search.isHidden() and page.grid_button.isHidden()
    queue = _signed_in(window, monkeypatch)
    monkeypatch.setattr(window, "current_user", lambda: type("U", (), {"id": "u"})())
    _finished(queue)
    page.refresh()
    assert not page.search.isHidden() and page.sessions_heading.text() == "Recent builds"


def test_every_sidebar_row_has_an_icon(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    for row in (
        window.nav_search_row,
        window.nav_threads_button,
        window.nav_meetings_button,
        window.nav_bud_button,
    ):
        assert not row.icon().isNull(), row.text()
