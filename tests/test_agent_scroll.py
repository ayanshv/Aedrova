"""The whole of a working agent message must stay within scroll reach."""

from PySide6.QtCore import QPoint
from test_connected import row, setup

BUILD = (
    "Preparing an independent copy",
    "Checking workspace access",
    "Gathered 142 messages for context",
    "Preparing response",
    "Plan ready",
)


def building(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.resize(1200, 620)
    window.show()
    window.connected.cache["c"] = {f"m{n}": {**row(f"m{n}"), "sequence": n + 1} for n in range(12)}
    window.connected.render_local_messages()
    qtbot.wait(100)
    window.agent_feed.set_status("Aedrova", BUILD[0])
    for line in BUILD[1:]:
        window.agent_feed.add_event(line)
        qtbot.wait(15)
    window.messages.set_agent_visible(True)
    window.messages.refresh_agent()
    qtbot.wait(100)
    window.messages.scrollToBottom()
    return window


def hidden_below(window):
    """How far the agent's lowest shown widget reaches past the bottom of the list."""
    view, feed = window.messages, window.agent_feed
    checklist = feed.status_row.checklist
    lowest = max(
        (p["label"] for p in checklist.parts.values() if p["label"].isVisible()),
        key=lambda w: w.mapTo(view, QPoint(0, w.height())).y(),
    )
    return lowest.mapTo(view, QPoint(0, lowest.height())).y() - view.height()


def settle(qtbot, window):
    """Scroll to the end, again as rows finish arriving, the way a person would.

    Slow CI machines lay the checklist out late, so a single scroll can land short. A row the
    person can never scroll to still fails: the deadline ends and the assertion checks it.
    """
    bar = window.messages.verticalScrollBar()

    def reached():
        bar.setValue(bar.maximum())
        return hidden_below(window) <= 0

    qtbot.wait(150)
    try:
        qtbot.waitUntil(reached, timeout=3000)
    except AssertionError:
        pass  # the test's own assertion reports how far short it fell
    qtbot.wait(50)


def test_new_command_rows_can_be_scrolled_to(qtbot, tmp_path):
    window = building(qtbot, tmp_path)

    for n in range(8):
        window.agent_feed.add_event(f"Running: python -m pytest -q part_{n}.py")
        qtbot.wait(20)
    settle(qtbot, window)

    assert hidden_below(window) <= 0


def test_a_burst_of_progress_without_pauses_is_still_reachable(qtbot, tmp_path):
    window = building(qtbot, tmp_path)

    for n in range(8):
        window.agent_feed.add_event(f"Running: swift build step {n}")
    settle(qtbot, window)

    assert hidden_below(window) <= 0


def test_someone_reading_at_the_bottom_keeps_following(qtbot, tmp_path):
    window = building(qtbot, tmp_path)
    settle(qtbot, window)

    for n in range(6):
        window.agent_feed.add_event(f"Running: check {n}")
        qtbot.wait(30)
    qtbot.wait(200)

    assert hidden_below(window) <= 0
