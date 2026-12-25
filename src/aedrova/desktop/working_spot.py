"""The living spot that marks the step an agent is working on, in warm sunset colours.

A free-formed shape whose outline keeps reshaping, with a soft halo that drifts a little.
It floats over the task list so it can spill past the small space the step icon keeps.
"""

import math

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QRadialGradient
from PySide6.QtWidgets import QWidget

AMBER, ORANGE, CORAL, ROSE = "#FFC36B", "#FF9A4D", "#FF6F7D", "#E65C9C"  # a sunset, light to deep
SIZE = 48  # room for the halo at its widest
CORE = 11.0
TURN = math.tau / 6  # one slow turn of the colours every six seconds
POINTS = 40


def tint(colour, alpha):
    value = QColor(colour)
    value.setAlpha(alpha)
    return value


class WorkingSpot(QWidget):
    def __init__(self, parent=None, *, size=SIZE, core=CORE, hidden=True):
        super().__init__(parent)
        self.time = 0.0  # seconds of movement; zero is the still pose
        self.span, self.core = size, core
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        if hidden:
            self.hide()

    def advance(self, seconds):
        self.time += seconds
        self.update()

    def centre(self):
        """The spot wanders a point or so, so it never looks pinned."""
        drift = self.core / CORE
        return QPointF(
            self.span / 2 + 1.2 * drift * math.sin(TURN * self.time),
            self.span / 2 + 1.0 * drift * math.sin(TURN * self.time * 2 + 1),
        )

    def outline(self, radius, delay=0.0):
        centre, t = self.centre(), TURN * (self.time - delay)
        points = []
        for index in range(POINTS):
            angle = math.tau * index / POINTS
            # Three waves at different speeds, so the shape does not visibly repeat soon.
            reach = radius * (
                1
                + 0.24
                * (
                    0.55 * math.sin(2 * angle + t * 1.0)
                    + 0.35 * math.sin(3 * angle - t * 2.3 + 1.3)
                    + 0.18 * math.sin(5 * angle + t * 3.1 + 2.1)
                )
            )
            points.append(
                QPointF(centre.x() + reach * math.cos(angle), centre.y() + reach * math.sin(angle))
            )

        def middle(first, second):
            return QPointF((first.x() + second.x()) / 2, (first.y() + second.y()) / 2)

        path = QPainterPath(middle(points[-1], points[0]))
        for index, point in enumerate(points):
            path.quadTo(point, middle(point, points[(index + 1) % POINTS]))
        return path

    def colour_in(self, painter, area, radius, alpha):
        centre, t = self.centre(), TURN * self.time
        # The whole sunset turns underneath, so every colour comes round.
        across = QPointF(radius * math.cos(t), radius * math.sin(t))
        sweep = QLinearGradient(centre - across, centre + across)
        for stop, colour in ((0, AMBER), (0.4, ORANGE), (0.72, CORAL), (1, ROSE)):
            sweep.setColorAt(stop, tint(colour, alpha))
        painter.fillPath(area, sweep)
        for colour, start, speed, orbit in ((AMBER, 3.3, -1.0, 0.6), (ROSE, 0.6, -1.7, 0.55)):
            at = QPointF(
                centre.x() + radius * orbit * math.cos(start + t * speed),
                centre.y() + radius * orbit * math.sin(start + t * speed),
            )
            pool = QRadialGradient(at, radius * 0.95)
            pool.setColorAt(0, tint(colour, int(alpha * 0.85)))
            pool.setColorAt(1, tint(colour, 0))
            painter.fillPath(area, pool)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = self.core * (1 + 0.05 * math.sin(TURN * self.time * 2))
        for scale, alpha in ((1.55, 22), (1.30, 45)):  # the halo trails the shape
            self.colour_in(
                painter, self.outline(radius * scale, 0.5 * scale), radius * scale, alpha
            )
        self.colour_in(painter, self.outline(radius), radius, 245)


class LivingSpot(WorkingSpot):
    """The spot on its own at the foot of a run, moving for as long as the agent works."""

    TICK_MS = 40

    def __init__(self, parent=None):
        super().__init__(parent, size=30, core=8.0, hidden=False)
        self.setAccessibleName("Agent is working")
        self.timer = QTimer(self)
        self.timer.setInterval(self.TICK_MS)
        self.timer.timeout.connect(lambda: self.advance(self.TICK_MS / 1000))

    def showEvent(self, event):  # noqa: N802
        from aedrova.desktop.agent_components import reduced_motion

        super().showEvent(event)
        if not reduced_motion():
            self.timer.start()

    def hideEvent(self, event):  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)
