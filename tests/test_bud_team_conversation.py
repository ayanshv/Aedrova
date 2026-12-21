"""Team Bud chat uses the same timeline as a personal Bud, with truthful send states."""

from datetime import UTC, datetime

from PySide6.QtWidgets import QLabel
from test_bud_chat import ready_chat

from aedrova.desktop.bud_conversation import Message


def ghosts(dialog):
    return [w for w in dialog.findChildren(QLabel) if w.accessibleName() == "Sending message"]


def messages(dialog):
    return [
        dialog.rows.itemAt(i).widget()
        for i in range(dialog.rows.count())
        if isinstance(dialog.rows.itemAt(i).widget(), Message)
    ]


def test_team_history_renders_bubbles_with_day_heading(qtbot, tmp_path):
    window, service, dialog, history, calls = ready_chat(qtbot, tmp_path)
    now = datetime.now(UTC).isoformat()
    dialog.history = [
        {"id": "1", "role": "user", "body": "Synthetic question", "created_at": now},
        {"id": "2", "role": "assistant", "body": "Synthetic answer", "created_at": now},
    ]
    dialog.render()
    assert len(messages(dialog)) == 2
    headings = [
        dialog.rows.itemAt(i).widget().text()
        for i in range(dialog.rows.count())
        if isinstance(dialog.rows.itemAt(i).widget(), QLabel)
    ]
    assert "Today" in headings


def test_empty_team_chat_introduces_itself_in_bubbles(qtbot, tmp_path):
    window, service, dialog, history, calls = ready_chat(qtbot, tmp_path)
    intro = [m.answer.toPlainText() for m in dialog.feed.widget().findChildren(Message)]
    assert "Hi, I’m " + dialog.bud["name"] + "." in intro
    assert dialog.history == [] and history == []  # nothing about the intro is saved
    buttons = [b.text() for b in dialog.feed.widget().findChildren(type(dialog.retry))]
    assert "Choose apps" in buttons


def test_send_flies_into_timeline_then_settles(qtbot, tmp_path):
    window, service, dialog, history, calls = ready_chat(qtbot, tmp_path)
    window.reduced_motion = False
    dialog.show()
    dialog.answer = lambda row: None
    dialog.composer.editor.setPlainText("Synthetic outgoing")
    dialog.send("Synthetic outgoing")
    assert dialog.pending_message["p_body"] == "Synthetic outgoing"
    qtbot.waitUntil(lambda: bool(ghosts(dialog)) or not dialog.pending_message, timeout=2000)
    qtbot.waitUntil(lambda: not ghosts(dialog), timeout=3000)
    assert messages(dialog)[-1].user_body.graphicsEffect() is None


def test_reduced_motion_sends_without_ghost(qtbot, tmp_path):
    window, service, dialog, history, calls = ready_chat(qtbot, tmp_path)
    window.reduced_motion = True
    dialog.show()
    dialog.answer = lambda row: None
    dialog.send("Synthetic quiet send")
    assert ghosts(dialog) == [] and dialog.fly_from is None


def test_receipt_tracks_real_events_and_failure_keeps_draft(qtbot, tmp_path):
    window, service, dialog, history, calls = ready_chat(qtbot, tmp_path)
    window.reduced_motion = True

    def broken(name, params):
        raise RuntimeError("offline")

    good = service.rpc
    service.rpc = broken
    dialog.send("Synthetic draft that fails")
    qtbot.waitUntil(lambda: dialog.retry.isVisible() or not dialog.retry.isHidden())
    assert dialog.pending_message["p_body"] == "Synthetic draft that fails"
    assert dialog.last_user.receipt.text().startswith("Not sent")
    service.rpc = good
    dialog.answer = lambda row: None
    dialog.retry.click()
    qtbot.waitUntil(lambda: dialog.pending_message is None)
    assert history[-1]["body"] == "Synthetic draft that fails"
