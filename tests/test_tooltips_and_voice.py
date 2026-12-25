"""The dark chip tooltip with a quiet shortcut hint, and the four-bar voice mark."""

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QPushButton

from aedrova.desktop.icons import icon
from aedrova.desktop.theme import DARK, LIGHT
from aedrova.desktop.tooltips import install_tooltips


def _shown(qtbot, text, theme=LIGHT):
    owner = QPushButton()
    qtbot.addWidget(owner)
    owner.show()
    tips = install_tooltips()
    tips.show_text(owner, text, theme, QPoint(100, 100))
    return tips.tip


def test_a_shortcut_is_a_quiet_hint_beside_the_label(qtbot):
    tip = _shown(qtbot, "Send message · Return")
    assert tip.text.text() == "Send message"
    assert tip.hint.text() == "Return" and tip.hint.isVisible()
    assert tip.hint.geometry().left() > tip.text.geometry().right()  # same line


def test_a_longer_note_sits_under_the_label(qtbot):
    tip = _shown(qtbot, "Dictate a message · uses team AI allowance")
    assert tip.hint.text() == "uses team AI allowance"
    assert tip.hint.geometry().top() > tip.text.geometry().top()


def test_plain_text_has_no_hint(qtbot):
    tip = _shown(qtbot, "Copy response")
    assert tip.text.text() == "Copy response" and not tip.hint.isVisible()


def test_the_chip_is_near_black_in_both_themes(qtbot):
    for theme in (LIGHT, DARK):
        tip = _shown(qtbot, "Search", theme)
        image = tip.grab().toImage()
        middle = image.pixelColor(image.width() // 2, 3)
        assert middle.lightness() < 40, theme.name


def _bars(name):
    image = icon(name, "#000000").pixmap(40, 40).toImage()
    row = image.height() // 2
    runs, inside = [], False
    for x in range(image.width()):
        ink = image.pixelColor(x, row).alpha() > 128
        if ink and not inside:
            runs.append(0)
        if ink:
            runs[-1] += 1
        inside = ink
    return runs


def test_the_voice_mark_is_four_solid_rounded_bars():
    runs = _bars("waveform")
    assert len(runs) == 4, runs
    assert min(runs) >= 4, runs  # heavy enough to read on the black button
