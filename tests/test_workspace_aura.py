"""The workspace's slow drift runs only when someone can see it and wants it, and stays faint."""

import pytest
from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QColor

from aedrova.desktop import theme as themes
from aedrova.desktop import workspace_aura
from aedrova.desktop.window import AedrovaWindow


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    state = {"app": Qt.ApplicationState.ApplicationActive}
    monkeypatch.setattr(
        workspace_aura.QGuiApplication, "applicationState", staticmethod(lambda: state["app"])
    )
    window = AedrovaWindow(settings=QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat))
    qtbot.addWidget(window)
    window.backdrop.covered = False  # the colour itself, without the sheet over it
    window.set_reduced_motion(False)
    window.show()
    window.app_state = state
    yield window
    window.set_reduced_motion(False)


def test_it_drifts_and_stops_when_aedrova_is_not_in_front(window, qtbot):
    canvas = window.backdrop
    qtbot.waitUntil(lambda: canvas.phase > 0)
    assert canvas.timer.interval() >= 200

    window.app_state["app"] = Qt.ApplicationState.ApplicationInactive
    canvas.sync()
    assert not canvas.timer.isActive()
    window.app_state["app"] = Qt.ApplicationState.ApplicationActive
    canvas.sync()
    assert canvas.timer.isActive()


def test_it_rests_after_ten_seconds_until_aedrova_comes_forward_again(window, qtbot):
    canvas = window.backdrop
    assert workspace_aura.DRIFT_SECONDS == 10
    canvas.remaining = 0.2  # the end of the ten seconds
    qtbot.waitUntil(lambda: not canvas.timer.isActive())
    held = canvas.phase
    qtbot.wait(450)
    canvas.update()
    qtbot.wait(50)
    assert canvas.phase == held and not canvas.timer.isActive()

    window.app_state["app"] = Qt.ApplicationState.ApplicationInactive
    canvas.state_changed(window.app_state["app"])
    window.app_state["app"] = Qt.ApplicationState.ApplicationActive
    canvas.state_changed(window.app_state["app"])
    assert canvas.timer.isActive() and canvas.remaining == 10
    qtbot.waitUntil(lambda: canvas.phase > held)


def test_reduce_motion_holds_the_colour_still_and_turning_it_off_restarts(window, qtbot):
    canvas = window.backdrop
    window.set_reduced_motion(True)
    qtbot.wait(250)
    held = canvas.phase
    qtbot.wait(250)
    assert canvas.phase == held and not canvas.timer.isActive()

    window.set_reduced_motion(False)
    qtbot.waitUntil(lambda: canvas.phase > held)


def test_reduce_transparency_removes_the_colour(window, qtbot):
    window.set_reduced_transparency(True)
    qtbot.wait(50)
    assert not window.backdrop.timer.isActive()
    see_through = "QFrame#ChannelHeader, QFrame#Rail, QWidget#Segments"
    assert see_through not in window.styleSheet()
    window.set_reduced_transparency(False)
    assert see_through in window.styleSheet()


def test_dark_mode_is_still_and_has_no_rings(window, qtbot):
    window.set_theme("dark")
    canvas = window.backdrop
    qtbot.wait(300)
    held = canvas.phase
    qtbot.wait(450)
    assert canvas.phase == held and not canvas.timer.isActive()

    image = workspace_aura.still_wash(QSize(600, 400), QColor(themes.DARK.bg))
    # Dithered: no long flat band of one shade for the eye to read as an edge.
    row = [image.pixel(x, 300) for x in range(600)]
    longest, run = 0, 0
    for before, after in zip(row, row[1:], strict=False):
        run = run + 1 if before == after else 0
        longest = max(longest, run)
    assert longest < 25

    window.set_theme("light")
    qtbot.waitUntil(lambda: canvas.timer.isActive())


def luminance(color):
    def channel(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    return (
        0.2126 * channel(color.redF())
        + 0.7152 * channel(color.greenF())
        + 0.0722 * channel(color.blueF())
    )


@pytest.mark.parametrize("name", ["LIGHT", "DARK"])
def test_the_colour_stays_faint_slow_and_readable(qapp, name):
    theme = getattr(themes, name)
    assert all(15 <= period <= 30 for period in workspace_aura.PERIODS)
    assert 0.02 <= workspace_aura.GRAIN <= 0.04
    assert 0 < workspace_aura.PEAK_LIGHT <= 0.08
    assert 0 < workspace_aura.PEAK_DARK <= 0.08

    ink = luminance(QColor(theme.secondary))  # the quietest text drawn straight on the colour
    base = QColor(theme.bg)
    images = (
        [workspace_aura.still_wash(QSize(144, 90), base)]
        if name == "DARK"
        else (workspace_aura.wash(QSize(144, 90), base, float(t)) for t in range(0, 660, 11))
    )
    for image in images:
        for y in range(0, 90, 5):
            for x in range(0, 144, 5):
                ground = luminance(image.pixelColor(x, y))
                high, low = max(ink, ground), min(ink, ground)
                assert (high + 0.05) / (low + 0.05) >= 4.5


def test_a_hovered_message_paints_no_block_over_the_colour(window, qtbot):
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

    window.set_theme("light")
    view = window.messages
    index = view.model().index(view.model().rowCount() - 1)
    option = QStyleOptionViewItem()
    option.rect = view.visualRect(index)
    option.rect.moveTo(0, 0)
    option.state |= QStyle.StateFlag.State_MouseOver
    canvas = QImage(option.rect.size(), QImage.Format.Format_ARGB32_Premultiplied)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    view.delegate.paint(painter, option, index)
    painter.end()
    assert canvas.pixelColor(canvas.width() - 3, 3).alpha() == 0  # the colour shows through


def test_light_mode_glow_is_a_touch_stronger_and_dark_is_unchanged():
    # Raised from 0.027, then 0.032, at the owner's request; dark mode stays as it was.
    assert 0.040 <= workspace_aura.PEAK_LIGHT <= 0.046
    assert workspace_aura.PEAK_DARK == 0.032
