"""The living spot at a few moments of its movement, on light and dark backgrounds."""

import sys
from pathlib import Path

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from aedrova.desktop.working_spot import WorkingSpot

OUT = Path(__file__).resolve().parents[1] / "work" / "redesign" / sys.argv[1]
OUT.mkdir(parents=True, exist_ok=True)
app = QApplication([])
spot = WorkingSpot(size=96, core=22, hidden=False)
sheet = QImage(96 * 6, 96 * 2, QImage.Format.Format_ARGB32)
painter = QPainter(sheet)
for row, background in enumerate(("#FFFFFF", "#191A1D")):
    painter.fillRect(0, row * 96, sheet.width(), 96, QColor(background))
    for column in range(6):
        spot.time = column * 1.0
        spot.render(painter, QPoint(column * 96, row * 96))
painter.end()
sheet.save(str(OUT / "spot.png"))
print("saved to", OUT)
