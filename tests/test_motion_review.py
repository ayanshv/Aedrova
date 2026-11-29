"""The 2026-11-29 motion review: what must stay still, what moves, and for whom."""

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEasingCurve, Qt
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
from test_connected import setup
from test_teammate_refinement import rows

from aedrova.desktop import motion
from aedrova.desktop.controls import AppDialog


@pytest.fixture(autouse=True)
def full_motion(qapp):
    before = QApplication.instance().property("reduceMotion")
    QApplication.instance().setProperty("reduceMotion", False)
    yield
    QApplication.instance().setProperty("reduceMotion", before)


@pytest.fixture
def appeared(monkeypatch):
    calls = []
    monkeypatch.setattr(motion, "appear_window", lambda window, *a, **k: calls.append(window))
    return calls


def press_key_then_open(qtbot, key):
    host = QWidget()
    qtbot.addWidget(host)
    motion.watch_input()
    host.show()
    qtbot.keyClick(host, key)
    dialog = AppDialog(host)
    dialog.show()
    return host, dialog


def test_a_dialog_opened_from_the_keyboard_is_simply_there(qtbot, appeared):
    _, dialog = press_key_then_open(qtbot, Qt.Key.Key_Return)

    assert appeared == [] and dialog.windowOpacity() == 1.0


def test_a_dialog_opened_with_the_mouse_still_arrives(qtbot, appeared):
    host, _ = press_key_then_open(qtbot, Qt.Key.Key_Return)
    qtbot.mouseClick(host, Qt.MouseButton.LeftButton)
    dialog = AppDialog(host)
    dialog.show()

    assert appeared == [dialog]


def test_a_held_command_key_counts_as_the_keyboard(monkeypatch):
    motion.INPUT.keyboard = False
    monkeypatch.setattr(
        QApplication, "queryKeyboardModifiers", lambda: Qt.KeyboardModifier.ControlModifier
    )

    assert motion.by_keyboard()


def test_the_system_setting_reduces_motion_without_changing_the_choice(
    qtbot, tmp_path, monkeypatch
):
    monkeypatch.setattr(motion, "system_reduces_motion", lambda: True)
    window, _ = setup(qtbot, tmp_path)

    assert window.reduced_motion and motion.reduced()
    assert not window.reduce_motion_action.isChecked()  # the person's own choice is unchanged
    assert not window.settings.value("reduceMotion", False, type=bool)

    monkeypatch.setattr(motion, "system_reduces_motion", lambda: False)
    window.follow_system_motion()

    assert not window.reduced_motion and not motion.reduced()


def test_reduced_motion_keeps_a_short_fade_and_drops_movement(qtbot):
    QApplication.instance().setProperty("reduceMotion", True)
    widget, window = QWidget(), QWidget()
    qtbot.addWidget(widget)
    qtbot.addWidget(window)
    window.move(100, 100)
    window.show()
    home = window.pos()

    fade = motion.fade_in(widget, 400)
    arrival = motion.appear_window(window, 480)
    arrival.setCurrentTime(1)

    assert fade.duration() == motion.FAST and arrival.duration() == motion.FAST
    assert window.pos() == home


def test_one_strong_ease_out_everywhere():
    assert motion.EASE.type() == QEasingCurve.Type.BezierSpline
    assert motion.EASE.valueForProgress(0.25) > 0.6
    move = motion.ease_in_out()
    assert move.valueForProgress(0.2) < 0.1 and move.valueForProgress(0.8) > 0.9


def test_the_brand_mark_does_not_move_on_hover(qtbot):
    from aedrova.desktop.brand import BrandMark

    mark = BrandMark()
    qtbot.addWidget(mark)

    assert not hasattr(mark, "animation")


def test_switching_a_settings_section_is_instant(qtbot):
    from aedrova.desktop.workspace_settings import WorkspaceSettingsView

    view = WorkspaceSettingsView()
    qtbot.addWidget(view)
    for key in ("one", "two"):
        view.add_section(key, key.title(), "", "settings")
    view.show()
    view.show_section("two")

    assert view.sections.currentWidget().graphicsEffect() is None


def test_the_voice_wave_and_listening_pulse_hold_still_when_reduced(qtbot):
    from aedrova.desktop.dictation import VoiceWave
    from aedrova.desktop.meeting_listening import AudioPulse

    QApplication.instance().setProperty("reduceMotion", True)
    wave, pulse = VoiceWave(None), AudioPulse()
    for widget in (wave, pulse):
        qtbot.addWidget(widget)
        widget.target = 30.0
    wave.advance()
    pulse.tick()

    assert wave.phase == 0 and pulse.phase == 0
    assert wave.level > 0 and pulse.level > 0  # the level is information, so it stays


def test_an_agent_card_rises_into_place(qtbot):
    from aedrova.desktop.agent_components import Card

    host = QWidget()
    layout = QVBoxLayout(host)
    qtbot.addWidget(host)
    card = Card("Working")
    layout.addWidget(card)
    host.show()

    effect = card.graphicsEffect()
    assert isinstance(effect, motion.RiseEffect) and effect.rise == 8
    animation = card.findChild(motion.QPropertyAnimation)
    assert animation.duration() == 220
    qtbot.waitUntil(lambda: card.graphicsEffect() is None)


def test_the_main_window_arrives_quickly(qtbot, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(motion, "appear_window", lambda w, d=0, **k: calls.append(d))
    window, _ = setup(qtbot, tmp_path)
    window.appeared = False
    window.show()

    assert 250 in calls and 560 not in calls


def test_stagger_gaps_shrink(monkeypatch):
    delays = motion.stagger_delays(5, step=100, delay=100)
    gaps = [b - a for a, b in zip(delays, delays[1:], strict=False)]

    assert delays[0] == 100 and gaps[0] == 100
    assert gaps == sorted(gaps, reverse=True) and len(set(gaps)) > 1 and min(gaps) >= 30


def shown_tour(qtbot, tmp_path):
    from aedrova.desktop.onboarding import SpotlightTour

    window, _ = setup(qtbot, tmp_path)
    window.set_reduced_motion(False)
    window.resize(1280, 820)
    window.show()
    window.replay_tour()
    qtbot.wait(350)
    assert isinstance(window.tour, SpotlightTour)
    return window, window.tour


def test_the_tour_jumps_for_keys_and_glides_for_the_mouse(qtbot, tmp_path):
    from PySide6.QtCore import QAbstractAnimation

    window, tour = shown_tour(qtbot, tmp_path)
    motion.INPUT.keyboard = True
    tour.advance()

    assert tour.glide.state() == QAbstractAnimation.State.Stopped
    assert tour.card_slide is None or tour.card_slide.state() == QAbstractAnimation.State.Stopped
    assert tour.heading.graphicsEffect() is None

    motion.INPUT.keyboard = False
    tour.advance()

    qtbot.wait(40)  # the follow-up layout pass must not cut the movement short
    assert tour.glide.state() == QAbstractAnimation.State.Running
    assert tour.glide.duration() == 200
    assert tour.glide.easingCurve().valueForProgress(0.2) < 0.1  # ease in and out
    assert tour.heading.graphicsEffect() is None  # the words change without blinking


def test_marbles_stop_once_they_come_to_rest_and_wake_on_a_click(qtbot):
    from aedrova.desktop.teammate_habitat import Habitat

    habitat = Habitat(SimpleNamespace(reduced_motion=False))
    qtbot.addWidget(habitat)
    habitat.underMouse = lambda: False  # the test screen parks a pointer in the corner
    habitat.resize(178, 250)
    habitat.show()
    profiles = rows(3)
    habitat.sync(profiles, "w")
    qtbot.waitUntil(lambda: not habitat.timer.isActive(), timeout=8000)
    assert all(m.widget.phase == 0 for m in habitat.marbles.values())  # eyes open at rest

    habitat.wake("orb-0")

    assert habitat.timer.isActive()


def test_setup_buttons_are_visible_while_the_screen_arrives(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.onboarding import SetupDialog

    revealed = []
    monkeypatch.setattr(motion, "reveal", lambda widgets, **kw: revealed.extend(widgets))
    window, _ = setup(qtbot, tmp_path)
    flow = SetupDialog(window)
    qtbot.addWidget(flow)
    flow.show()
    flow.reveal_stage()

    assert revealed and flow.actions not in revealed and flow.begin not in revealed


def test_coming_back_to_the_app_picks_up_the_system_setting(qtbot, tmp_path, monkeypatch):
    from PySide6.QtCore import QEvent

    window, _ = setup(qtbot, tmp_path)
    monkeypatch.setattr(motion, "system_reduces_motion", lambda: True)

    QApplication.sendEvent(window, QEvent(QEvent.Type.ActivationChange))

    assert window.reduced_motion


def test_the_input_watch_is_lifted_with_the_other_filters_for_the_browser(qapp, monkeypatch):
    from aedrova.desktop.appfilters import registry

    motion.watch_input()
    motion.watch_input()

    assert registry.filters.count(motion.INPUT) == 1  # the browser can lift it, and only once

    motion.INPUT.keyboard = True
    monkeypatch.setattr(registry, "suspended", True)
    assert not motion.by_keyboard()  # what was seen before the page opened is stale
