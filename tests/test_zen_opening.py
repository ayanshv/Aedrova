"""The first setup screen: the words above, the real workspace rising beneath them."""

import pytest
from PySide6.QtCore import QPoint, QSettings
from PySide6.QtWidgets import QApplication

from aedrova.desktop.onboarding import SetupDialog
from aedrova.desktop.window import AedrovaWindow
from aedrova.desktop.zen_opening import DRIFT_DEGREES, DRIFT_POINTS
from aedrova.desktop.zen_setup import ACCOUNT, OPENING


@pytest.fixture(autouse=True)
def nothing_to_allow(monkeypatch):
    monkeypatch.setattr("aedrova.desktop.zen_onboarding.pending_kinds", lambda: [])


@pytest.fixture
def still():
    """Reduce Motion, turned on once the window (which reads the system setting) exists."""
    yield True
    QApplication.instance().setProperty("reduceMotion", None)


def opening(qtbot, tmp_path, size=(1280, 800), reduce=False):
    window = AedrovaWindow(settings=QSettings(str(tmp_path / "o.ini"), QSettings.IniFormat))
    qtbot.addWidget(window)
    if reduce:
        QApplication.instance().setProperty("reduceMotion", True)
    window.show()
    flow = SetupDialog(window)
    qtbot.addWidget(flow)
    flow.resize(*size)
    flow.show()
    qtbot.waitExposed(flow)
    assert flow.stage == OPENING
    return flow


def test_the_first_screen_shows_the_real_workspace_beneath_the_words(qtbot, tmp_path, still):
    flow = opening(qtbot, tmp_path, reduce=still)
    hero = flow.hero
    assert hero.isVisible() and hero.geometry() == flow.rect()
    assert not hero.workspace.isNull()
    frame = hero.frame_bounds()
    button = flow.begin.mapTo(hero, QPoint(0, flow.begin.height()))
    assert frame.top() > button.y() + 24  # clear of the button, never behind it
    assert frame.bottom() > hero.height()  # it runs off the bottom edge
    assert frame.width() > hero.width() * 0.6


def test_the_workspace_follows_the_appearance(qtbot, tmp_path, still):
    flow = opening(qtbot, tmp_path, reduce=still)
    middle = flow.hero.workspace.toImage().pixelColor(
        flow.hero.workspace.width() // 2, flow.hero.workspace.height() // 2
    )
    assert middle.lightness() > 128
    flow.apply_appearance("dark")
    middle = flow.hero.workspace.toImage().pixelColor(
        flow.hero.workspace.width() // 2, flow.hero.workspace.height() // 2
    )
    assert middle.lightness() < 128


def test_reduced_motion_keeps_the_workspace_still(qtbot, tmp_path, still):
    flow = opening(qtbot, tmp_path, reduce=still)
    hero = flow.hero
    assert hero.progress == 1.0 and not hero.entrance.state() == hero.entrance.State.Running
    hero.point_at(QPoint(0, 0))
    assert hero.target == (0.0, 0.0) and not hero.drift.isActive()


def test_the_workspace_rises_into_place_and_drifts_only_a_little(qtbot, tmp_path):
    flow = opening(qtbot, tmp_path)
    hero = flow.hero
    qtbot.waitUntil(lambda: hero.progress == 1.0, timeout=3000)
    hero.point_at(QPoint(0, 0))
    shift, tilt = hero.target
    assert 0 < abs(shift) <= DRIFT_POINTS and 0 < abs(tilt) <= DRIFT_DEGREES
    hero.point_at(QPoint(hero.width() * 4, hero.height() * 4))  # far outside still stays small
    shift, tilt = hero.target
    assert abs(shift) <= DRIFT_POINTS and abs(tilt) <= DRIFT_DEGREES


def test_get_started_steps_out_of_the_hero_into_sign_in(qtbot, tmp_path):
    flow = opening(qtbot, tmp_path)
    flow.begin.click()
    assert flow.stage == ACCOUNT
    qtbot.waitUntil(lambda: flow.hero.isHidden(), timeout=2000)
