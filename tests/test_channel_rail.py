"""The channel's right rail reads the open channel and stays out of the way of other panels."""

from PySide6.QtWidgets import QLabel
from test_connected import setup


def test_rail_lists_pins_files_and_people(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages), timeout=8000)
    window.channel.messages[0].pinned = True
    window.channel.messages[0].decision = True
    window.channel.messages[0].attachment = "retries.log"
    window.channel_rail.refresh()
    import re

    from aedrova.desktop.conversation import human_time

    labels = [re.sub(r"<[^>]+>", "", w.text()) for w in window.channel_rail.findChildren(QLabel)]
    assert "Decision · You, " + human_time(window.channel.messages[0].time) in labels
    assert "retries.log" in labels
    assert "Nothing running. Hand a message to the agent." in labels


def test_rail_shows_the_running_session_and_hides_behind_other_panels(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.show()
    qtbot.waitUntil(lambda: bool(window.channel.messages), timeout=8000)
    monkeypatch.setattr(window, "start_agent_request", lambda text, composer=None: True)
    qtbot.waitUntil(lambda: window.channel_rail.isVisible(), timeout=3000)
    window.hand_off(window.channel.messages[0].id, "agent")
    qtbot.waitUntil(lambda: not window.channel_rail.isVisible(), timeout=3000)
    window.session_pane.close_session()
    qtbot.waitUntil(lambda: window.channel_rail.isVisible(), timeout=3000)
    window.channel_rail.refresh()
    assert window.channel_rail.findChild(object, "RailLink") is not None


def test_rail_survives_a_window_with_no_valid_channel(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.workspace_id = "gone"
    window.channel_rail.refresh()  # must not raise inside the timer


def test_rail_gives_the_width_back_in_a_narrow_window(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.show()
    window.resize(1000, 800)
    qtbot.waitUntil(lambda: not window.channel_rail.isVisible(), timeout=3000)
    window.resize(1400, 800)
    qtbot.waitUntil(lambda: window.channel_rail.isVisible(), timeout=3000)


def test_rail_placement_survives_panels_deleted_during_teardown(qtbot, tmp_path):
    from PySide6.QtCore import QCoreApplication, QEvent
    from shiboken6 import delete

    window, _ = setup(qtbot, tmp_path)
    window.show()
    window.session_sync.stop()
    delete(window.session_pane)
    QCoreApplication.sendEvent(window, QEvent(QEvent.Type.Show))
    qtbot.wait(50)  # the deferred placement must not raise inside the event loop
