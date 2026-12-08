"""Open the daily update clock on its own, to try it by hand.

    uv run python scripts/preview_clock_picker.py          # follows the system appearance
    uv run python scripts/preview_clock_picker.py --dark   # dark
    uv run python scripts/preview_clock_picker.py --light  # light

Nothing here signs in, reaches the network or reads or writes app settings.
"""

import argparse
import sys

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from aedrova.desktop.clock_picker import ClockPicker
from aedrova.desktop.materials import system_font
from aedrova.desktop.theme import palette, stylesheet
from aedrova.desktop.zen_theme import resolve_theme


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    look = parser.add_mutually_exclusive_group()
    look.add_argument("--dark", action="store_true", help="use the dark appearance")
    look.add_argument("--light", action="store_true", help="use the light appearance")
    options = parser.parse_args()

    app = QApplication(sys.argv[:1])
    app.setFont(system_font())
    # The same choice the app makes for its "system", "light" and "dark" appearance modes.
    theme = resolve_theme("dark" if options.dark else "light" if options.light else "system")
    app.setPalette(palette(theme))
    app.setStyleSheet(stylesheet(theme))

    window = QWidget()
    window.setWindowTitle("Daily update time | Preview")
    window.setAutoFillBackground(True)
    column = QVBoxLayout(window)
    column.setContentsMargins(24, 24, 24, 20)
    column.setSpacing(16)
    picker = ClockPicker()
    picker.setTime(QTime(9, 30))
    column.addWidget(picker)
    reading = QLabel()
    reading.setProperty("role", "muted")
    reading.setWordWrap(True)
    reading.setAlignment(Qt.AlignmentFlag.AlignCenter)
    reading.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    column.addWidget(reading)

    def show_reading(*_):
        reading.setText(f"{picker.accessibleDescription()}\n{picker.timezone()}")

    picker.timeChanged.connect(show_reading)
    picker.timezoneChanged.connect(show_reading)
    show_reading()
    window.resize(360, 460)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
