"""Row 1 of docs/design-review: one set of tokens, a press you can see, actions named in words."""

import re
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QPushButton
from test_connected import setup

from aedrova.desktop import motion
from aedrova.desktop.dialogs import button

DESKTOP = Path(__file__).parents[1] / "src/aedrova/desktop"


@pytest.fixture(autouse=True)
def full_motion(qapp):
    """Other tests turn Reduce Motion on for the whole app; these are about motion."""
    before = QApplication.instance().property("reduceMotion")
    QApplication.instance().setProperty("reduceMotion", False)
    yield
    QApplication.instance().setProperty("reduceMotion", before)


def test_a_mouse_press_is_visible_and_the_effect_rests_afterwards(qtbot):
    control = button("Save")
    qtbot.addWidget(control)
    control.show()
    assert not control.motion.effect.isEnabled()  # costs nothing, blurs nothing, at rest

    qtbot.mousePress(control, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: control.motion.effect.get_scale() <= 0.971)
    assert control.motion.effect.isEnabled()

    qtbot.mouseRelease(control, Qt.MouseButton.LeftButton, pos=QPoint(-10, -10))
    qtbot.waitUntil(lambda: not control.motion.effect.isEnabled())
    assert control.motion.effect.get_scale() == 1.0


def test_a_keyboard_press_does_not_animate(qtbot):
    control = button("Save")
    qtbot.addWidget(control)
    control.show()
    control.setFocus()

    qtbot.keyPress(control, Qt.Key.Key_Space)
    qtbot.wait(150)

    assert control.motion.effect.get_scale() == 1.0 and not control.motion.effect.isEnabled()
    qtbot.keyRelease(control, Qt.Key.Key_Space)


def test_press_motion_is_quick_with_a_strong_ease_out():
    assert 100 <= motion.PRESS <= 160 and motion.RELEASE <= 200
    curve = motion.ease_out()
    assert curve.valueForProgress(0.25) > 0.6  # most of the way there early on


def test_there_is_one_set_of_corner_radii_and_motion_timings():
    from aedrova.desktop import design_system

    assert design_system.RADIUS == {"control": 8, "panel": 12, "menu": 16}
    assert not hasattr(design_system, "MOTION")  # timings live in motion.py
    # 1 to 4 are hairline bars; 0 is square. Everything else comes from the three radii.
    allowed = {0, 1, 2, 3, 4, 8, 12, 16}
    stray = {}
    for source in DESKTOP.glob("*.py"):
        for value in re.findall(r"border-radius:\s*(\d+)px", source.read_text(encoding="utf-8")):
            if int(value) not in allowed:
                stray.setdefault(source.name, set()).add(int(value))
    assert stray == {}


def test_project_settings_actions_are_named_in_words(qtbot, tmp_path):
    from aedrova.desktop.projects import open_project

    window, _ = setup(qtbot, tmp_path)
    dialog = open_project(window)
    words = {b.text() for b in dialog.findChildren(QPushButton)}

    assert {"Choose folder", "Check connection", "Set up GitHub", "Disconnect project"} <= words


def test_a_button_that_faded_in_still_answers_a_press(qtbot):
    control = button("Save")
    qtbot.addWidget(control)
    control.show()

    motion.fade_in(control, 40)  # takes over, then removes, the button's graphics effect
    control.setEnabled(False)  # touched while the fade owns it: no crash
    control.setEnabled(True)
    qtbot.waitUntil(lambda: control.graphicsEffect() is None)

    qtbot.mousePress(control, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: control.motion.effect.get_scale() <= 0.971)
    assert control.graphicsEffect() is control.motion.effect
    qtbot.mouseRelease(control, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not control.motion.effect.isEnabled())
