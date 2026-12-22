"""A handed-off message leaves a session card in the channel that opens its pane."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from test_connected import setup

from aedrova.desktop.conversation import SESSION_CARD_HEIGHT
from aedrova.desktop.state import Message


def ready(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.resize(1300, 860)
    window.show()
    qtbot.waitUntil(lambda: bool(window.channel.messages), timeout=8000)
    return window


def test_hand_off_posts_a_card_row_with_the_session(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    monkeypatch.setattr(window, "start_agent_request", lambda text, composer=None: True)
    session = window.hand_off(window.channel.messages[0].id, "agent")
    cards = [m for m in window.channel.messages if m.session]
    assert [c.session["id"] for c in cards] == [session]
    assert cards[0].session["title"] == "Hello"


def test_card_adds_its_height_to_the_row(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    plain = Message("a", "Aedrova", "AE", "9:00", "Taking this.", agent=True)
    carded = Message("b", "Sam", "SM", "9:00", "Taking this.", agent=True,
                     session={"id": "s", "title": "Fix", "diff": "+27 −3", "route": "You → Agent"})
    delegate = window.messages.delegate
    model = window.messages.model()
    model.messages = [plain, carded]
    model.layoutChanged.emit() if hasattr(model, "layoutChanged") else None
    a = delegate.sizeHint(None, model.index(0, 0)).height()
    b = delegate.sizeHint(None, model.index(1, 0)).height()
    assert b - a == SESSION_CARD_HEIGHT


def test_clicking_the_card_opens_the_session_pane(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    monkeypatch.setattr(window, "start_agent_request", lambda text, composer=None: True)
    session = window.hand_off(window.channel.messages[0].id, "agent")
    window.session_pane.close_session()
    window.messages.action_requested.emit("open-session", session)
    assert not window.session_pane.isHidden()
    assert window.session_pane.session_id == session


def test_card_route_uses_the_singular_for_one_item(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    monkeypatch.setattr(window, "start_agent_request", lambda text, composer=None: True)
    window.hand_off(window.channel.messages[0].id, "agent")
    card = next(m for m in window.channel.messages if m.session)
    assert "1 item from" in card.session["route"]
