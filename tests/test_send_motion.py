"""Sending: the words travel from the composer to their place in the conversation."""

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QWidget

from aedrova.desktop import motion


def hosted(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    editor = QPlainTextEdit(host)
    editor.setPlainText("Shipped it")
    editor.setPlaceholderText("Message #general…")
    editor.setGeometry(20, 200, 360, 60)
    host.resize(400, 300)
    host.show()
    qtbot.waitExposed(host)
    return host, editor


def test_a_departure_carries_only_the_words_and_lands_once(qtbot):
    _, editor = hosted(qtbot)
    departure = motion.depart(editor)
    assert departure is not None
    image = departure.pixmap.toImage()
    assert image.hasAlphaChannel() and image.pixelColor(image.width() - 1, 0).alpha() == 0
    editor.clear()  # the field is free straight away
    assert motion.take_departure() is departure
    assert motion.take_departure() is None


def test_the_words_follow_a_moving_target_and_hand_over(qtbot):
    host, editor = hosted(qtbot)
    departure = motion.depart(editor, lambda: QRect(0, 0, 0, 0))
    editor.clear()
    where = [host.mapToGlobal(QPoint(30, 40))]
    landed = []
    words = motion.fly(host, departure, lambda: where[0], lambda: landed.append(True))
    qtbot.wait(motion.FLIGHT // 3)
    where[0] = host.mapToGlobal(QPoint(30, 20))  # the conversation scrolled mid-flight
    qtbot.waitUntil(lambda: bool(landed), timeout=2000)
    assert words.pos() == host.mapFromGlobal(where[0]) - departure.text_at
    qtbot.waitUntil(lambda: not host.findChildren(motion._Words), timeout=1000)


def test_the_hint_returns_after_the_words_have_left(qtbot):
    _, editor = hosted(qtbot)
    role = QPalette.ColorRole.PlaceholderText
    original = editor.palette().color(role).alphaF()
    motion.hint_after(editor)
    assert editor.palette().color(role).alphaF() == 0
    qtbot.waitUntil(
        lambda: abs(editor.palette().color(role).alphaF() - original) < 0.01, timeout=1500
    )


def test_reduced_motion_sends_nothing_flying(qtbot):
    _, editor = hosted(qtbot)
    app = QApplication.instance()
    app.setProperty("reduceMotion", True)
    try:
        assert motion.depart(editor) is None
        assert motion.take_departure() is None
    finally:
        app.setProperty("reduceMotion", None)


def test_a_stale_departure_never_lands_on_a_later_message(qtbot, monkeypatch):
    import time

    _, editor = hosted(qtbot)
    departure = motion.depart(editor)
    monkeypatch.setattr(departure, "at", time.monotonic() - motion.DEPARTURE_TTL - 1)
    assert motion.take_departure() is None


def test_send_timing_stays_quick():
    assert motion.FLIGHT <= 350 and motion.LAND <= 120
    assert 0 < motion.FLIGHT_OVERSHOOT < 1.2  # a settle, not a bounce
