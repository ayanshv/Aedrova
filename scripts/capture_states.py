"""Same states, comparable shots: conversation, Project, Work and the builds window."""

import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aedrova.desktop import execution
from aedrova.desktop.execution import RunHistory
from aedrova.desktop.window import AedrovaWindow

OUT = Path(__file__).resolve().parents[1] / "work" / "redesign" / sys.argv[1]
OUT.mkdir(parents=True, exist_ok=True)
ROWS = [
    {
        "id": "1",
        "state": "needs_review",
        "task": "Build a pricing calculator for the site",
        "workspace_id": "w",
        "project": "",
        "updated": 1,
        "result": "",
    },
    {
        "id": "2",
        "state": "failed",
        "task": "Fix the billing page layout",
        "workspace_id": "w",
        "project": "",
        "updated": 1,
        "result": "",
    },
    {
        "id": "3",
        "state": "completed",
        "task": "Rename Spaces labels in settings",
        "workspace_id": "w",
        "project": "",
        "updated": 1,
        "result": "",
    },
]


class Ledger:
    def __getattr__(self, name):
        return lambda *args, **kwargs: []

    def session(self, run_id):
        return {}

    def usage(self, *args, **kwargs):
        return {}

    def rows(self, user, workspace):
        return ROWS


class Queue:
    ledger = Ledger()

    def __init__(self, window):
        self.window = window

    def identity(self):
        return "u"


RunHistory.valid = lambda self: True
execution.authorize = lambda *a, **k: True
app = QApplication([])
app.setStyle("Fusion")
window = AedrovaWindow(settings=QSettings(str(OUT / "capture.ini"), QSettings.Format.IniFormat))
window.show()
for mode in ("light", "dark"):
    window.set_theme(mode, persist=False)
    for name, (w, h) in {"wide": (1280, 800), "narrow": (900, 680)}.items():
        window.resize(w, h)
        for tab, title in ((0, "chat"), (1, "project"), (2, "work")):
            window.select_tab(tab)
            QTest.qWait(350)
            window.grab().save(str(OUT / f"{mode}-{name}-{title}.png"))
        window.select_tab(0)
    dialog = RunHistory(Queue(window))
    dialog.show()
    QTest.qWait(500)
    dialog.grab().save(str(OUT / f"{mode}-builds.png"))
    dialog.timer.stop()
    dialog.close()
window.close()
print("saved to", OUT)
