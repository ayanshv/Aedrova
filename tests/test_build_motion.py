"""The small motions around a build: arrivals ease in, nothing pops, reduced motion is kept."""

import pytest
from test_connected import setup
from test_unread_line import make_view

from aedrova.desktop import motion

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


def shown_view(qtbot):
    view = make_view(qtbot)
    view.agent_visible = True
    view.set_working(True, "Making changes")
    return view


def test_a_new_update_eases_in_and_then_leaves_no_effect_behind(qtbot):
    from aedrova.desktop.agent_components import UpdateRow

    row = hosted(qtbot, UpdateRow("I built the layout."))
    assert row.graphicsEffect() is not None  # fading in right now
    qtbot.waitUntil(lambda: row.graphicsEffect() is None, timeout=2000)  # and it cleans up


def test_with_reduced_motion_an_update_only_fades_briefly(qtbot, monkeypatch):
    from aedrova.desktop.agent_components import UpdateRow

    monkeypatch.setattr(motion, "reduced", lambda: True)
    row = hosted(qtbot, UpdateRow("Quiet."))
    qtbot.waitUntil(lambda: row.graphicsEffect() is None, timeout=1000)


def test_the_pill_fades_in_instead_of_popping(qtbot):
    view = shown_view(qtbot)
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    pill = view.working_pill
    assert pill.isVisible()
    assert pill.graphicsEffect() is not None  # arriving
    qtbot.waitUntil(lambda: pill.graphicsEffect() is None, timeout=1500)


def test_the_pill_leaves_at_once(qtbot):
    view = shown_view(qtbot)
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    view.set_working(False, "")
    assert not view.working_pill.isVisible()  # exits are faster than entrances


def set_distance(view, distance):
    bar = view.verticalScrollBar()
    bar.setValue(bar.maximum() - distance)
    view.update_working_pill()


def test_the_pill_needs_a_real_scroll_to_appear_and_a_real_return_to_leave(qtbot):
    view = shown_view(qtbot)
    pill = view.working_pill
    set_distance(view, 0)
    assert not pill.isVisible()
    set_distance(view, 50)  # a nudge is not enough to call it
    assert not pill.isVisible()
    set_distance(view, 200)
    assert pill.isVisible()
    set_distance(view, 50)  # coming back a little does not make it flicker away
    assert pill.isVisible()
    set_distance(view, 5)
    assert not pill.isVisible()


def test_clicking_the_pill_glides_to_the_live_end(qtbot):
    view = shown_view(qtbot)
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    view.working_pill.click()
    assert view.jump_animation is not None  # an eased scroll, not a teleport
    bar = view.verticalScrollBar()
    qtbot.waitUntil(lambda: view.jump_animation is None, timeout=2000)
    assert bar.value() >= bar.maximum() - 24


def test_scrolling_by_hand_stops_the_glide(qtbot):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    view = shown_view(qtbot)
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    view.working_pill.click()
    assert view.jump_animation is not None
    event = QWheelEvent(
        QPointF(10, 10), QPointF(10, 10), QPoint(0, 0), QPoint(0, 40),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    view.wheelEvent(event)
    assert view.jump_animation is None


def test_with_reduced_motion_the_pill_jumps(qtbot, monkeypatch):
    monkeypatch.setattr(motion, "reduced", lambda: True)
    view = shown_view(qtbot)
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    view.working_pill.click()
    bar = view.verticalScrollBar()
    assert bar.value() >= bar.maximum() - 24
    assert view.jump_animation is None


def test_a_decided_approval_fades_its_new_line_in(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.show()
    card = window.agent_feed.add_approval("Bash", {"command": "ls"})
    card.allow.click()
    assert card.outcome.graphicsEffect() is not None
    qtbot.waitUntil(lambda: card.outcome.graphicsEffect() is None, timeout=1500)
    assert "Allowed once" in card.outcome.text()


@pytest.mark.parametrize("name", ["EASE", "FAST", "CARD", "BASE"])
def test_the_motion_budget_stays_under_the_rule(name):
    value = getattr(motion, name, None)
    if isinstance(value, int):
        assert value <= 300
