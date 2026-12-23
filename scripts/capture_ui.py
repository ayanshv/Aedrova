"""Render the app offscreen in both themes at several sizes for design review."""

import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aedrova.desktop.window import AedrovaWindow

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "work" / "redesign" / (sys.argv[1] if len(sys.argv) > 1 else "ui")
OUT.mkdir(parents=True, exist_ok=True)
app = QApplication([])
app.setStyle("Fusion")
window = AedrovaWindow(settings=QSettings(str(OUT / "capture.ini"), QSettings.Format.IniFormat))
window.show()
RUNS = [
    {"id": "1", "state": "running", "updated": 9, "task": "Reproduce the checkout crash"},
    {"id": "2", "state": "paused", "updated": 8, "task": "Fix the billing page layout"},
    {"id": "3", "state": "completed", "updated": 7, "task": "Rename Spaces labels in settings"},
]
SIZES = {"laptop": (1280, 800), "narrow": (900, 680)}
for mode in ("light", "dark"):
    window.set_theme(mode, persist=False)
    window.agent_runs.signature = None
    window.agent_runs.sync(RUNS)
    for name, (w, h) in SIZES.items():
        window.resize(w, h)
        QTest.qWait(400)
        window.grab().save(str(OUT / f"{mode}-{name}.png"))
    window.resize(1280, 800)
    for tab, title in enumerate(("conversation", "project", "work", "files", "people")):
        window.select_tab(tab)
        QTest.qWait(300)
        window.grab().save(str(OUT / f"{mode}-tab-{title}.png"))
    window.select_tab(0)
window.close()
print("saved to", OUT)
