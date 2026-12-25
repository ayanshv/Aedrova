"""Lift a card off the page with a soft shadow instead of an outline.

Painted by the page behind the card, not as a graphics effect: an effect on any parent of
a web view stops the preview from drawing.
"""

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

SPREAD = 10  # how far the shadow reaches past the card
DROP = 4  # light from above


class Depth(QWidget):
    """A page that draws the shadow under whichever of its cards `cards` returns."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cards = lambda: ()

    def event(self, event):
        done = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:
            self.update()  # a card moved or left; its shadow lies outside its own area
        return done

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 1))
        for card in self.cards():
            if not card.isVisibleTo(self):
                continue
            box = QRectF(card.mapTo(self, QPoint(0, 0)), card.size())
            for step in range(SPREAD, 0, -1):
                ring = box.adjusted(-step, -step + DROP, step, step + DROP)
                painter.drawRoundedRect(ring, 12 + step, 12 + step)
