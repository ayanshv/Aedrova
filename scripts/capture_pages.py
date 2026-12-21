"""The connected Project and Work pages, rendered directly in both themes."""

import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aedrova.desktop.project_page import project_page
from aedrova.desktop.window import AedrovaWindow
from aedrova.desktop.work_pages import work_page

OUT = Path(__file__).resolve().parents[1] / "work" / "redesign" / sys.argv[1]
OUT.mkdir(parents=True, exist_ok=True)
app = QApplication([])
app.setStyle("Fusion")
window = AedrovaWindow(settings=QSettings(str(OUT / "capture.ini"), QSettings.Format.IniFormat))
window.resize(1280, 800)
window.show()
for mode in ("light", "dark"):
    window.set_theme(mode, persist=False)
    for name, build in (("work", work_page), ("project", project_page)):
        page = build(window)
        window.pages.addWidget(page)
        window.pages.setCurrentWidget(page)
        QTest.qWait(400)
        window.grab().save(str(OUT / f"{mode}-{name}.png"))
        window.pages.removeWidget(page)
        page.deleteLater()
window.close()
print("saved to", OUT)
