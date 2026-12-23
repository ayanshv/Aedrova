"""The resting left sidebar, populated and empty, light and dark, normal and narrow."""

import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aedrova.desktop.window import AedrovaWindow

OUT = Path(__file__).resolve().parents[1] / "work" / "redesign" / sys.argv[1]
OUT.mkdir(parents=True, exist_ok=True)
RUNS = [
    {
        "id": "1",
        "state": "paused",
        "task": "Review the onboarding flow and fix the empty state",
        "updated": 5,
    },
    {
        "id": "2",
        "state": "running",
        "task": "Review the onboarding flow and add analytics",
        "updated": 4,
    },
    {"id": "3", "state": "completed", "task": "Update dependencies", "updated": 3},
    {"id": "4", "state": "failed", "task": "Migrate the billing tables", "updated": 2},
]
app = QApplication([])
app.setStyle("Fusion")
window = AedrovaWindow(settings=QSettings(str(OUT / "capture.ini"), QSettings.Format.IniFormat))
window.show()


def populate(full):
    window.agent_runs.signature = None
    window.agent_runs.limit = None
    window.agent_runs.sync(RUNS if full else [])
    window.agent_runs.refit()
    window.ai_team_section.show_personal(
        {"settings": {"name": "Orbit", "character": window_character(), "color": window_color()}},
        "u",
        window.workspace_id,
    )


def window_character():
    from aedrova.desktop.personal_bud import CHARACTERS

    return CHARACTERS[0]


def window_color():
    from aedrova.desktop.personal_bud import COLORS

    return next(iter(COLORS))


for size, (w, h) in (("normal", (1280, 800)), ("narrow", (900, 680))):
    window.resize(w, h)
    for state in ("full", "empty"):
        populate(state == "full")
        for mode in ("light", "dark"):
            window.set_theme(mode, persist=False)
            QTest.qWait(250)
            window.agent_runs.refit()  # the app does this on every resize and poll
            QTest.qWait(100)
            window.sidebar.grab().save(str(OUT / f"{mode}-{size}-{state}.png"))
window.close()
print("saved to", OUT)
