"""Capture the real workspace for the first setup screen, in light and dark.

Run from the repository root after the main window's look changes:

    QT_SCALE_FACTOR=2 QT_QPA_PLATFORM=offscreen PYTHONPATH=src \
        .venv/bin/python scripts/capture_opening_art.py

It opens the local sample workspace (no account, no network) at 1440 by 900 points and saves
the window's content at twice that size, without the menu bar and the demo notice.
"""

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "src/aedrova/desktop/assets/onboarding"
SIZE = (1440, 900)


def main():
    """Each appearance gets its own fresh window, so nothing is left over from a switch."""
    mode = sys.argv[1] if len(sys.argv) > 1 else None
    if mode is None:
        import subprocess

        for each in ("light", "dark"):
            subprocess.run([sys.executable, __file__, each], check=True)
        return
    app = QApplication(sys.argv)
    from aedrova.desktop.window import AedrovaWindow

    settings = QSettings(str(Path(tempfile.mkdtemp()) / "capture.ini"), QSettings.IniFormat)
    settings.setValue("appearance", mode)
    window = AedrovaWindow(settings=settings)
    window.statusBar().hide()
    window.resize(*SIZE)
    window.show()

    def save():
        path = TARGET / f"opening-workspace-{mode}.png"
        window.notice.hide()
        window.centralWidget().grab().save(str(path))
        print(path.relative_to(ROOT))
        app.quit()

    QTimer.singleShot(2500, save)
    app.exec()


if __name__ == "__main__":
    main()
