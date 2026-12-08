"""Design row 8: in dark mode every surface sits on the same background."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from test_connected import setup

from aedrova.desktop.agent_permissions import FullAccessDialog
from aedrova.desktop.github_setup import GitHubSetup
from aedrova.desktop.new_project import NewProjectDialog
from aedrova.desktop.profile import ProfileDialog
from aedrova.desktop.theme import DARK


def dark_window(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.set_theme("dark", persist=False)
    window.set_reduced_motion(True)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.resize(1300, 820)
    window.show()
    qtbot.wait(300)
    return window


def grab(qtbot, dialog):
    qtbot.addWidget(dialog)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.setWindowModality(Qt.WindowModality.NonModal)
    dialog.show()
    qtbot.wait(250)
    image = dialog.grab().toImage()
    ratio = image.devicePixelRatio()

    def at(x, y):
        return image.pixelColor(round(x * ratio), round(y * ratio)).name()

    return at


@pytest.mark.parametrize("kind", ["project", "access", "github", "profile"])
def test_dialogs_share_one_dark_background(qtbot, tmp_path, monkeypatch, kind):
    monkeypatch.setattr(GitHubSetup, "detect", lambda self: None)
    window = dark_window(qtbot, tmp_path)
    dialog = {
        "project": lambda: NewProjectDialog(window),
        "access": lambda: FullAccessDialog(window),
        "github": lambda: GitHubSetup(window),
        "profile": lambda: ProfileDialog(window, window.account_dialog),
    }[kind]()

    at = grab(qtbot, dialog)

    expected = QColor(DARK.elevated).name()
    width, height = dialog.width(), dialog.height()
    assert at(4, 4) == expected
    # inside the content, beside the right edge: no inner box of another shade
    assert at(width - 31, height // 2) == expected


def test_the_files_tab_lets_the_workspace_background_through(qtbot, tmp_path, monkeypatch):
    window = dark_window(qtbot, tmp_path)
    window.backdrop.may_drift = lambda: False
    monkeypatch.setattr(
        window.collaboration, "inventory", lambda q, s, c, done: done({"messages": []})
    )
    window._render_pages()

    def left_margin(tab):
        window.select_tab(tab)
        qtbot.wait(300)
        image = window.grab().toImage()
        ratio = image.devicePixelRatio()
        point = window.pages.mapTo(window, QPoint(40, window.pages.height() // 2))
        return image.pixelColor(round(point.x() * ratio), round(point.y() * ratio))

    work, files = left_margin(2), left_margin(3)

    difference = max(
        abs(work.red() - files.red()),
        abs(work.green() - files.green()),
        abs(work.blue() - files.blue()),
    )
    assert difference <= 2
