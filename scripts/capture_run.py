"""A live agent run in the thread, collapsed and expanded, in both themes."""

import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aedrova.desktop.window import AedrovaWindow

OUT = Path(__file__).resolve().parents[1] / "work" / "redesign" / sys.argv[1]
OUT.mkdir(parents=True, exist_ok=True)
app = QApplication([])
app.setStyle("Fusion")
window = AedrovaWindow(settings=QSettings(str(OUT / "capture.ini"), QSettings.Format.IniFormat))
window.resize(int(sys.argv[2]) if len(sys.argv) > 2 else 1280, 800 if len(sys.argv) < 3 else 680)
window.show()
feed = window.agent_feed
feed.add_narration("I found the failing checkout test and I'm reproducing it.")
window.messages.refresh_agent()
for line in (
    "Tool: github|search_issues",
    "Running: pytest tests/test_checkout.py",
    "$ pytest tests/test_checkout.py\nExit code: 1",
    'Files changed: [{"path": "src/checkout.py", "diff": "+a\\n+b\\n-c"}]',
    "Running: pytest tests/test_checkout.py",
):
    feed.add_event(line)
window.messages.set_agent_visible(True)
window.messages.refresh_agent()
for mode in ("light", "dark"):
    window.set_theme(mode, persist=False)
    feed.run_card.head.setChecked(False)
    QTest.qWait(300)
    window.messages.scrollToBottom()
    QTest.qWait(200)
    window.grab().save(str(OUT / f"{mode}-collapsed.png"))
    feed.run_card.head.setChecked(True)
    QTest.qWait(300)
    window.messages.scrollToBottom()
    QTest.qWait(200)
    window.grab().save(str(OUT / f"{mode}-expanded.png"))
window.close()
print("saved to", OUT)
