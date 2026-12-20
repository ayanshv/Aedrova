"""Quiet grey status beside an agent's name, with a soft light that sways across it.

It says what the agent is doing right now. While a tool is called, the tool's logo sits in
front of the words. With reduced motion the text stays still.
"""

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QTimer
from PySide6.QtGui import QColor, QFontMetricsF, QLinearGradient, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication, QWidget

from aedrova.desktop.connector_icons import connector_pixmap
from aedrova.desktop.materials import system_font

LOGO = 18
GAP = 7
SWAY_MS = 2400
TICK_MS = 33


class WorkingLine(QWidget):
    def __init__(self, text="Working", provider="", parent=None):
        super().__init__(parent)
        self.setObjectName("WorkingLine")
        self.setFont(system_font(12))
        self.text, self.provider, self.logo = "", None, None
        self.phase = 0.0
        self.still = QApplication.instance().property("reduceMotion") is True
        self.timer = QTimer(self)
        self.timer.setInterval(TICK_MS)
        self.timer.timeout.connect(self.advance)
        self.set_state(text, provider)

    def set_state(self, text, provider=""):
        self.text = text
        if provider != self.provider:
            self.provider = provider
            pixmap = connector_pixmap(provider, LOGO, inset=3, radius=4) if provider else None
            self.logo = pixmap if pixmap is not None and not pixmap.isNull() else None
        self.setAccessibleName(text)
        self.setToolTip(text)
        metrics = QFontMetricsF(self.font())
        ink = metrics.boundingRect(text)
        self.text_inset = 1 - min(0, ink.left())
        width = self.text_inset + max(metrics.horizontalAdvance(text), ink.right()) + 2
        if self.logo is not None:
            width += LOGO + GAP
        self.setFixedSize(math.ceil(width), max(LOGO, math.ceil(metrics.height())) + 2)
        self.update()

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange and hasattr(self, "text"):
            self.set_state(self.text, self.provider)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.still:
            self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def advance(self):
        self.phase = (self.phase + TICK_MS / SWAY_MS) % 1.0
        self.update()

    def sway(self):
        """0 to 1 and back: the light drifts across and returns, easing at each end."""
        return 0.5 - 0.5 * math.cos(self.phase * 2 * math.pi)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = QColor(self.palette().color(QPalette.ColorRole.WindowText))
        base, light = QColor(ink), QColor(ink)
        base.setAlphaF(0.42)
        light.setAlphaF(0.95)
        left = 0
        if self.logo is not None:
            painter.drawPixmap(0, (self.height() - LOGO) // 2, self.logo)
            left = LOGO + GAP
        area = QRectF(left, 0, self.width() - left, self.height())
        painter.setFont(self.font())
        metrics = painter.fontMetrics()
        baseline = QPointF(
            left + self.text_inset,
            (self.height() - metrics.height()) / 2 + metrics.ascent(),
        )
        painter.setPen(base)
        painter.drawText(baseline, self.text)
        if self.still:
            return
        center = area.left() + (area.width() + 80) * self.sway() - 40
        band = QLinearGradient(center - 34, 0, center + 34, 0)
        clear = QColor(light)
        clear.setAlpha(0)
        band.setColorAt(0.0, clear)
        band.setColorAt(0.5, light)
        band.setColorAt(1.0, clear)
        painter.setPen(QPen(band, 0))
        painter.drawText(baseline, self.text)
