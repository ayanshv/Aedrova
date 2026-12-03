"""Sending: the words leave the composer and the message rises into the conversation."""

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QWidget

from aedrova.desktop import motion


def hosted(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    editor = QPlainTextEdit(host)
    editor.setPlainText("Shipped it")
    editor.setPlaceholderText("Message #general…")
    host.resize(400, 120)
    host.show()
    qtbot.waitExposed(host)
    return host, editor


def test_words_lift_off_without_holding_the_field(qtbot):
    host, editor = hosted(qtbot)
    lifting = motion.lift_off(editor.viewport())
    assert lifting is not None and lifting.duration() == motion.LIFT
    editor.clear()  # the field is free straight away
    assert editor.toPlainText() == ""
    ghosts = [c for c in editor.children() if type(c).__name__ == "QLabel"]
    assert ghosts and ghosts[0].pixmap() is not None
    # The picture goes away with its animation once the words have left.
    qtbot.waitUntil(
        lambda: not [c for c in editor.children() if type(c).__name__ == "QLabel"],
        timeout=1000,
    )


def test_the_hint_returns_after_the_words_have_gone(qtbot):
    host, editor = hosted(qtbot)
    role = QPalette.ColorRole.PlaceholderText
    original = editor.palette().color(role).alphaF()
    lifting = motion.lift_off(editor.viewport())
    motion.hint_after(editor, lifting)
    assert editor.palette().color(role).alphaF() == 0
    qtbot.waitUntil(
        lambda: abs(editor.palette().color(role).alphaF() - original) < 0.01, timeout=1500
    )


def test_reduced_motion_does_not_lift(qtbot):
    host, editor = hosted(qtbot)
    app = QApplication.instance()
    app.setProperty("reduceMotion", True)
    try:
        assert motion.lift_off(editor.viewport()) is None
    finally:
        app.setProperty("reduceMotion", None)


def test_send_timing_stays_quick():
    assert motion.SEND <= 250 and motion.LIFT <= 200
    assert 0 < motion.SEND_FADE < 1 and motion.SEND_RISE > motion.RISE
