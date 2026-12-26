"""Your Bud: no disc behind it, a plain first hello, and a Mac selection colour."""

import sys

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication
from test_bud_shell import open_mine

from aedrova.desktop import bud_conversation as companion
from aedrova.desktop import theme
from aedrova.desktop.personal_bud import face, portrait


def test_a_bud_has_no_disc_behind_it():
    app = QApplication.instance() or QApplication([])
    image = portrait("Kip", "Jade").pixmap(560, 560).toImage()
    # A point inside the old disc that no character's drawing reaches.
    assert image.pixelColor(int(image.width() * 0.09), int(image.height() * 0.5)).alpha() == 0
    app.processEvents()


def test_the_sidebar_face_fills_its_icon_like_the_other_rows():
    QApplication.instance() or QApplication([])
    image = face("Kip", "Jade").pixmap(36, 36).toImage()
    columns = [
        x
        for x in range(image.width())
        if any(image.pixelColor(x, y).alpha() > 40 for y in range(image.height()))
    ]
    assert columns[0] <= 4 and columns[-1] >= image.width() - 5


def test_before_the_first_message_there_is_only_a_hello(qtbot, tmp_path):
    window = open_mine(qtbot, tmp_path)
    chat = window.bud_chat
    chat.history = []
    chat.render()
    shown = [chat.rows.itemAt(i).widget() for i in range(chat.rows.count())]
    assert [type(w) for w in shown] == [companion.Message]
    assert chat.rows.alignment() & companion.Qt.AlignmentFlag.AlignBottom


def test_selected_text_uses_the_mac_highlight():
    QApplication.instance() or QApplication([])
    for tokens in (theme.LIGHT, theme.DARK):
        colour, _ = theme.selection(tokens)
        assert theme.palette(tokens).color(QPalette.ColorRole.Highlight) == QColor(colour)
        assert f"selection-background-color: {colour}" in theme.stylesheet(tokens)
        if sys.platform == "darwin":
            assert colour != tokens.accent_bg


def test_your_bud_lines_up_with_the_other_sidebar_rows(qtbot, tmp_path):
    window = open_mine(qtbot, tmp_path)
    rows = (
        window.nav_search_row,
        window.nav_threads_button,
        window.nav_meetings_button,
        window.nav_bud_button,
    )
    # One icon box for every row, so the icons share a column and so do the names.
    assert {row.iconSize().width() for row in rows} == {16}
