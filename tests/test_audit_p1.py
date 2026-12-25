"""The second tier of the Dec 23 UI audit: sidebar, contrast, Bud presence, panel, errors."""

from PySide6.QtWidgets import QLabel
from test_audit_p0 import _finished, _signed_in
from test_build_tab import setup

from aedrova.desktop.theme import LIGHT

TECHNICAL = "Only local function tools are qualified on this route."


def test_machinery_errors_become_something_a_person_can_act_on():
    from aedrova.desktop.plain_errors import plain_error

    said = plain_error(TECHNICAL)
    assert "route" not in said and "model" in said.lower()
    for raw in ("KeyError: 'thread'", "HTTP 502 from upstream", '{"error":{"code":1}}'):
        assert plain_error(raw) == "Something went wrong on our side. Try again in a moment."
    kept = "Another Aedrova window is running a build. Close it, then try again."
    assert plain_error(kept) == kept
    assert plain_error("") == ""


def test_an_old_machinery_reply_is_shown_in_plain_words():
    from aedrova.desktop.plain_errors import shown_body

    class Message:
        agent, body = True, TECHNICAL

    assert "route" not in shown_body(Message())
    Message.agent = False  # what a person typed is never rewritten
    assert shown_body(Message()) == TECHNICAL


def test_a_stopped_build_keeps_the_raw_reason_under_details(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.execution import RunHistory

    window, _ = setup(qtbot, tmp_path)
    queue = _signed_in(window, monkeypatch)
    run, _ = queue.ledger.enqueue("u", "w", "x", {})
    queue.ledger.update(run, "failed")
    queue.ledger.set_problem(run, TECHNICAL)
    dialog = RunHistory(queue)
    qtbot.addWidget(dialog)
    assert TECHNICAL not in dialog.details.toPlainText()
    assert TECHNICAL in dialog.usage.toPlainText()


def test_build_status_is_told_apart_by_colour_and_word(qtbot):
    from aedrova.desktop.agent_runs import status_color

    colors = {status_color(s, LIGHT) for s in ("completed", "failed", "paused", "running")}
    assert len(colors) == 4
    assert status_color("running", LIGHT) == LIGHT.accent  # live work is the brand orange


def test_secondary_text_is_clearly_stronger_than_muted():
    assert int(LIGHT.secondary[1:3], 16) <= int(LIGHT.muted[1:3], 16) - 24


def test_the_bud_row_shows_your_bud(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    row = window.nav_bud_button
    face = row.icon().pixmap(28, 28).toImage()
    window.ai_team_section.personal_scope = None
    window.ai_team_section.sync([], "w")  # the refresh that runs while you work
    assert row.icon().pixmap(28, 28).toImage() == face
    window.set_theme("dark", persist=False)
    assert row.iconSize().width() == 16  # the same as Search, Threads and Meetings
    assert row.icon().pixmap(28, 28).toImage() == face
    assert not row.property("iconName")  # not a stock glyph that a theme change repaints


def test_the_right_panel_only_shows_what_has_something_in_it(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    rail = window.channel_rail

    def words():
        rail._signature = None
        rail.refresh()
        return [w.text() for w in rail.body.parentWidget().findChildren(QLabel)]

    rail.clear()
    qtbot.wait(20)
    empty = " ".join(words())
    for filler in ("Nothing shared yet", "Pin a message", "Nothing running", "In this channel"):
        assert filler not in empty
    assert not rail.has_content
    queue = _signed_in(window, monkeypatch)
    monkeypatch.setattr(window, "current_user", lambda: type("U", (), {"id": "u"})())
    _finished(queue)
    assert "Recent results" in words() and rail.has_content
