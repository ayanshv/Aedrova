"""Short and multiline bubbles from the signed-in user and others, for padding checks."""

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
window.resize(1280, 800)
window.show()
for text in (
    "ok",
    "Sounds good, shipping it today.",
    "First line\nSecond line that is a bit longer\nThird",
):
    window.composer.editor.setPlainText(text)
    window.send_message(text)
    QTest.qWait(400)
# Synthetic teammates (demo only, named "(sample)") so incoming messages can be checked.
window.store.receive_samples(
    window.workspace_id,
    window.channel_id,
    [
        "Looks good to me.",
        "I tried the new flow on a slow connection and the second step waits too long before "
        "it shows anything. Can we show progress sooner?",
        "ok",
    ],
)
window.messages.show_messages(window.channel.messages)
QTest.qWait(300)
for mode in ("light", "dark"):
    window.set_theme(mode, persist=False)
    QTest.qWait(300)
    window.messages.scrollToBottom()
    QTest.qWait(200)
    window.grab().save(str(OUT / f"{mode}-bubbles.png"))
window.close()
print("saved to", OUT)
