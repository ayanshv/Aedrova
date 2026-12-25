"""One personal Bud: a glass welcome, then its look and name."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QPushButton

from aedrova.desktop.bud_welcome import GlassWelcome
from aedrova.desktop.personal_bud import PersonalBud

SETTINGS = dict(
    name="Pip",
    character="Nimbus",
    color="Jade",
    instructions="Brief",
    capabilities={"research": "weekly"},
)


def _next(dialog):
    return next(b for b in dialog.findChildren(QPushButton) if b.isDefault())


def _welcome(qtbot):
    welcome = GlassWelcome("Jade")
    qtbot.addWidget(welcome)
    welcome.resize(720, 460)
    welcome.show()
    return welcome


def test_first_run_is_welcome_then_name_then_done(qtbot):
    dialog = PersonalBud(None, SETTINGS, onboarding=True)
    qtbot.addWidget(dialog)
    dialog.show()
    assert isinstance(dialog.pages.currentWidget(), GlassWelcome)
    assert _next(dialog).text() == "Continue"
    _next(dialog).click()
    assert dialog.name.isVisible() and _next(dialog).text() == "Save and chat"
    _next(dialog).click()
    assert dialog.result() == 1
    assert dialog.settings() == SETTINGS  # what onboarding does not ask about is kept


def test_editing_keeps_specialties_and_priorities_reachable(qtbot):
    dialog = PersonalBud(None, SETTINGS)
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.name.isVisible()
    _next(dialog).click()
    assert dialog.skills["research"][1].isVisible() and dialog.notes.isVisible()
    assert _next(dialog).text() == "Save"


def test_clicking_the_glass_lifts_it_and_brings_out_the_buds(qtbot):
    welcome = _welcome(qtbot)
    start = welcome.orb()
    qtbot.mouseClick(welcome, Qt.LeftButton, pos=QPoint(360, int(welcome.height() - 20)))
    qtbot.waitUntil(lambda: welcome.progress == 1.0, timeout=3000)
    end = welcome.orb()
    assert end.center().y() < start.center().y() and end.width() < start.width() / 3


def test_the_glass_bends_what_is_behind_it(qtbot):
    welcome = _welcome(qtbot)
    welcome.progress = 0.5
    flat, bent = welcome.scene(), welcome.grab().toImage()
    orb = welcome.orb()
    scale = bent.width() / welcome.width()
    x, y = orb.center().x(), orb.top() + orb.height() * 0.08  # inside the rim
    differs = sum(
        bent.pixelColor(int((x + dx) * scale), int(y * scale))
        != flat.pixelColor(int((x + dx) * scale), int(y * scale))
        for dx in range(-60, 61, 4)
    )
    assert differs > 15


def test_keyboard_and_reduced_motion_open_at_once(qtbot, monkeypatch):
    monkeypatch.setattr("aedrova.desktop.motion.reduced", lambda: True)
    welcome = _welcome(qtbot)
    qtbot.keyClick(welcome, Qt.Key_Space)
    assert welcome.progress == 1.0
