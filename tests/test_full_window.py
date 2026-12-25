"""The workspace fills its window: no backdrop around it, and no floating sheet."""

from PySide6.QtWidgets import QFrame
from test_connected import setup


def test_the_workspace_reaches_every_edge_of_the_window(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.resize(1200, 800)
    window.show()
    window.notice.hide()  # the status line below is not part of the sheet
    qtbot.wait(50)
    sheet = window.findChild(QFrame, "FloatingSheet")
    assert sheet.geometry() == window.centralWidget().rect()
    assert sheet.mask().isEmpty() and sheet.graphicsEffect() is None
