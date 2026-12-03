"""When the agent is waiting for the person, it must not look like it is working."""

from test_connected import setup
from test_unread_line import messages

from aedrova.desktop.builds import BuildDialog

QUESTION = {
    "title": "Which one?",
    "fields": [{"label": "Pick", "type": "single", "required": True, "options": ["A", "B"]}],
}


HOSTS = []


def hosted(qtbot, widget):
    """Show a widget the way the app does: inside a window, never as a window of its own."""
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    host = QWidget()
    QVBoxLayout(host).addWidget(widget)
    qtbot.addWidget(host)
    host.show()
    HOSTS.append(host)  # keep the window alive for the whole test
    return widget


def scrollable_window(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.resize(1000, 520)
    window.show()
    window.messages.show_messages(messages(40))
    window.messages.set_agent_visible(True)
    window.message_stack.setCurrentIndex(0)
    return window


def test_the_feed_knows_when_it_is_waiting_for_the_person(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    assert not feed.waiting_on_person() and feed.waiting_text() == ""
    card = feed.add_approval("Bash", {"command": "ls"})
    assert feed.waiting_on_person() and feed.waiting_text() == "Needs your approval"
    card.allow.click()
    assert not feed.waiting_on_person()
    feed.add_prompt(QUESTION)
    assert feed.waiting_text() == "Needs your answer"


def test_answering_or_deciding_tells_the_list_to_update(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    changes = []
    feed.changed.connect(lambda: changes.append(1))
    card = feed.add_approval("Bash", {"command": "ls"})
    before = len(changes)
    card.deny.click()
    assert len(changes) > before


def test_the_pill_says_it_needs_you_and_stops_the_dots_while_blocked(qtbot, tmp_path):
    window = scrollable_window(qtbot, tmp_path)
    window.messages.set_working(True, "Making changes")
    window.agent_feed.add_approval("Bash", {"command": "ls"})
    window.messages.verticalScrollBar().setValue(0)
    window.messages.update_working_pill()
    pill = window.messages.working_pill
    assert pill.isVisible() and pill.text() == "Needs your approval"
    assert pill.dots.resting  # nothing is working: it is waiting for you
    assert pill.property("waiting") is True


def test_the_pill_goes_back_to_working_once_it_is_decided(qtbot, tmp_path):
    window = scrollable_window(qtbot, tmp_path)
    window.messages.set_working(True, "Making changes")
    card = window.agent_feed.add_approval("Bash", {"command": "ls"})
    window.messages.verticalScrollBar().setValue(0)
    window.messages.update_working_pill()
    card.allow.click()
    window.messages.verticalScrollBar().setValue(0)
    window.messages.update_working_pill()
    pill = window.messages.working_pill
    assert pill.text() == "Making changes" and not pill.dots.resting
    assert pill.property("waiting") is not True


def test_the_dock_icon_is_called_when_the_agent_needs_you_and_the_app_is_in_the_background(
    qtbot, tmp_path, monkeypatch
):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    window, _ = setup(qtbot, tmp_path)
    calls = []
    monkeypatch.setattr(
        QApplication, "alert", staticmethod(lambda widget, ms=0: calls.append(widget))
    )
    monkeypatch.setattr(
        QApplication,
        "applicationState",
        staticmethod(lambda: Qt.ApplicationState.ApplicationInactive),
    )
    window.request_attention()
    assert calls == [window]
    monkeypatch.setattr(
        QApplication,
        "applicationState",
        staticmethod(lambda: Qt.ApplicationState.ApplicationActive),
    )
    window.request_attention()
    assert calls == [window]  # you are already looking at it


def test_it_keeps_reminding_until_the_person_answers(qtbot, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    window, _ = setup(qtbot, tmp_path)
    window.attention_reminder_ms = 30
    calls = []
    monkeypatch.setattr(QApplication, "alert", staticmethod(lambda widget, ms=0: calls.append(1)))
    monkeypatch.setattr(
        QApplication,
        "applicationState",
        staticmethod(lambda: Qt.ApplicationState.ApplicationInactive),
    )
    card = window.agent_feed.add_approval("Bash", {"command": "ls"})
    window.request_attention()
    qtbot.waitUntil(lambda: len(calls) >= 3, timeout=3000)
    card.allow.click()
    settled = len(calls)
    qtbot.wait(150)
    assert len(calls) <= settled + 1  # it stops once nobody is waiting


def test_a_build_asking_for_approval_calls_for_attention(qtbot, tmp_path, monkeypatch):
    import threading
    from types import SimpleNamespace

    from aedrova.agents.runtime import LocalRunner

    window, _ = setup(qtbot, tmp_path)
    asked = []
    monkeypatch.setattr(type(window), "request_attention", lambda self: asked.append(1))
    window.settings.setValue("agent-permissions/u/w", "ask")
    dialog = BuildDialog(window)
    qtbot.addWidget(dialog)
    dialog.pending = True
    dialog.project = tmp_path
    dialog.job = SimpleNamespace(runner=LocalRunner(lambda _: None), permission_mode="ask")
    request = {
        "tool": "Bash",
        "data": {"command": "ls"},
        "event": threading.Event(),
        "allow": False,
    }
    dialog.permission(request)
    assert asked
    window.agent_feed.cards()[0].deny.click()
    dialog.pending, dialog.job = False, None


def shortcut_for(window, keys):
    from PySide6.QtGui import QKeySequence, QShortcut

    wanted = QKeySequence(keys).toString()
    return next(
        shortcut
        for shortcut in window.findChildren(QShortcut)
        if shortcut.key().toString() == wanted
    )


def test_an_approval_can_be_answered_from_the_keyboard(qtbot, tmp_path):
    from aedrova.desktop.agent_components import ALLOW_KEYS, DENY_KEYS

    window, _ = setup(qtbot, tmp_path)
    first = window.agent_feed.add_approval("Bash", {"command": "ls one"})
    shortcut_for(window, ALLOW_KEYS).activated.emit()
    assert first.resolved and first.approved is True
    second = window.agent_feed.add_approval("Bash", {"command": "ls two"})
    shortcut_for(window, DENY_KEYS).activated.emit()
    assert second.resolved and second.approved is False


def test_the_shortcut_does_nothing_when_nothing_is_waiting(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.allow_pending()
    window.deny_pending()  # no error, nothing to decide


def test_the_card_tells_you_the_keys(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    card = window.agent_feed.add_approval("Bash", {"command": "ls"})
    assert "allow once" in card.key_hint.text().lower() and "deny" in card.key_hint.text().lower()
    assert card.key_hint.isVisibleTo(card)
    card.allow.click()
    assert not card.key_hint.isVisibleTo(card)  # decided: the hint goes away


def test_new_updates_and_approvals_are_announced_to_screen_readers(qtbot, monkeypatch):
    from PySide6.QtGui import QAccessible

    from aedrova.desktop.agent_components import ApprovalCard, UpdateRow

    events = []
    monkeypatch.setattr(QAccessible, "isActive", staticmethod(lambda: True))
    # Read what each event says the moment it fires; never keep Qt's event objects.
    monkeypatch.setattr(
        QAccessible,
        "updateAccessibility",
        staticmethod(
            lambda event: events.append(
                (
                    event.type(),
                    event.object().accessibleName(),
                    event.object().accessibleDescription(),
                )
            )
        ),
    )
    update = UpdateRow("I built the layout.")
    approval = ApprovalCard("Bash", {"command": "ls"})
    for widget in (update, approval):
        hosted(qtbot, widget)
    alerts = [event for event in events if event[0] == QAccessible.Event.Alert]
    names = [name for _, name, _ in alerts]
    assert any("Update from the agent" in name for name in names)
    assert any("Approval needed" in name for name in names)
    descriptions = [description for _, _, description in alerts]
    assert "I built the layout." in descriptions  # the words themselves are read out


def test_nothing_is_sent_when_no_screen_reader_is_running(qtbot, monkeypatch):
    from PySide6.QtGui import QAccessible

    from aedrova.desktop.agent_components import UpdateRow

    events = []
    monkeypatch.setattr(QAccessible, "isActive", staticmethod(lambda: False))
    monkeypatch.setattr(
        QAccessible, "updateAccessibility", staticmethod(lambda event: events.append(event))
    )
    hosted(qtbot, UpdateRow("Quiet."))
    assert events == []
