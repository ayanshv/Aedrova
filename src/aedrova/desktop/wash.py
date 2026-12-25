"""The waiting surface beside a build: a field of dots with one slow wave of light.

It moves only while the agent is working, so motion always means something is happening.
"""

import math
import random

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QApplication, QWidget

GAP = 22  # between dots
PERIOD_MS = 4200  # one crossing, then again
TICK_MS = 33
BAND = 0.17  # width of the wave, as a share of the diagonal


class Wash(QWidget):
    def __init__(self, words, busy, theme):
        super().__init__()
        self.busy, self.theme = busy, theme  # both asked each time, so they stay current
        self.phase = 0.0
        self.heading = random.uniform(0, 2 * math.pi)  # which way this pass travels
        self.period = PERIOD_MS
        self.moving = False
        self.still = QApplication.instance().property("reduceMotion") is True
        self.setAccessibleName(words)  # nothing is written; a screen reader still hears it
        self.timer = QTimer(self)
        self.timer.setInterval(TICK_MS)
        self.timer.timeout.connect(self.advance)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self.still:
            self.timer.start()

    def hideEvent(self, event):  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)

    def advance(self):
        busy = bool(self.busy())
        if busy:
            self.phase += TICK_MS / self.period
            if self.phase >= 1.0:
                # It has left the panel: come back in from that same side on a new heading.
                self.phase -= 1.0
                self.heading = (self.heading + math.pi + random.uniform(-1.0, 1.0)) % (2 * math.pi)
                self.period = PERIOD_MS * random.uniform(0.85, 1.25)
        if busy or self.moving:
            self.update()  # once more after stopping, to settle
        self.moving = busy

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        theme = self.theme()
        ink, accent = QColor(theme.text), QColor(theme.accent)
        width, height = self.width(), self.height()
        # The crest starts and ends off the panel, so each pass arrives and leaves softly.
        crest = -BAND + self.phase * (1 + 2 * BAND)
        if self.moving:
            self.tint(painter, accent, crest)
            painter.setPen(Qt.PenStyle.NoPen)
        columns, rows = width // GAP, height // GAP
        left, top = (width - columns * GAP) / 2 + GAP / 2, (height - rows * GAP) / 2 + GAP / 2
        dx, dy = math.cos(self.heading), math.sin(self.heading)
        span = max(1.0, abs(width * dx) + abs(height * dy))  # the panel seen along the heading
        for row in range(rows):
            for column in range(columns):
                x, y = left + column * GAP, top + row * GAP
                ahead = (x - width / 2) * dx + (y - height / 2) * dy
                across = (y - height / 2) * dx - (x - width / 2) * dy
                along = ahead / span + 0.5 + 0.035 * math.sin(across / 75)  # a gentle ripple
                lift = max(0.0, 1 - abs(along - crest) / BAND) if self.moving else 0.0
                lift = lift * lift * (3 - 2 * lift)
                colour = QColor(
                    round(ink.red() + (accent.red() - ink.red()) * lift),
                    round(ink.green() + (accent.green() - ink.green()) * lift),
                    round(ink.blue() + (accent.blue() - ink.blue()) * lift),
                    round(22 + 120 * lift),
                )
                painter.setBrush(colour)
                radius = 1.1 + 1.0 * lift
                painter.drawEllipse(QPointF(x, y), radius, radius)

    def tint(self, painter, accent, crest):
        """A broad, barely-there colour that travels under the lit dots."""
        dx, dy = math.cos(self.heading), math.sin(self.heading)
        half = (abs(self.width() * dx) + abs(self.height() * dy)) / 2
        middle = QPointF(self.width() / 2, self.height() / 2)
        # The gradient runs along the same heading the dots are measured on.
        travel = QPointF(dx * half, dy * half)
        glow = QLinearGradient(middle - travel, middle + travel)
        clear, soft = QColor(accent), QColor(accent)
        clear.setAlpha(0)
        soft.setAlpha(16)
        reach = 2.6 * BAND
        for offset, colour in ((-reach, clear), (0.0, soft), (reach, clear)):
            stop = crest + offset
            if 0.0 <= stop <= 1.0:
                glow.setColorAt(stop, colour)
        # Ends of the panel take the colour the wave has there, so it never jumps.
        for edge in (0.0, 1.0):
            strength = max(0.0, 1 - abs(edge - crest) / reach)
            colour = QColor(accent)
            colour.setAlpha(round(16 * strength))
            glow.setColorAt(edge, colour)
        painter.fillRect(self.rect(), glow)
