"""Ambient colour drifting very slowly behind the whole workspace.

Meant to feel like light in the room rather than shapes: neighbouring colours, very faint,
very wide, each taking 20 to 30 seconds to go round, with a still grain over the top so the
blends do not band. Cards, the composer and menus stay solid on top of it. It draws five
frames a second for half a minute each time Aedrova comes forward, then holds still.
Dark mode never moves: see still_wash.
"""

import math
import random
from functools import lru_cache

import numpy
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)

from aedrova.desktop import motion
from aedrova.desktop.materials import Backdrop, GlassFrame

FRAME_MS = 200  # five a second: this slow, more frames cost power and show nothing extra
SHRINK = 10  # the colour is soft, so it is drawn this much smaller and stretched
PALETTE = ("#F24E00", "#FF9A3D", "#FFC24D")  # indigo, violet, cyan: neighbours on the wheel
PERIODS = (22.0, 26.0, 30.0)  # seconds for each colour to go once round its path
PEAK_LIGHT, PEAK_DARK = 0.043, 0.032  # light a little stronger, so the tint is seen
DRIFT_SECONDS = 10  # it moves for this long each time Aedrova comes forward, then holds still
GRAIN = 0.02
GRAIN_TILE = 128


def wash(size, base, seconds):
    image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(base)
    painter = QPainter(image)
    width, height = size.width(), size.height()
    peak = PEAK_LIGHT
    for index, (color, period) in enumerate(zip(PALETTE, PERIODS, strict=True)):
        angle = math.tau * seconds / period + index * 2.1
        # One colour to a third of the window, so they meet softly instead of piling up.
        center = QPointF(
            width * (0.14 + index * 0.36 + 0.12 * math.cos(angle)),
            height * (0.68 - 0.2 * (index % 2) + 0.2 * math.sin(angle)),
        )
        gradient = QRadialGradient(center, max(width, height) * 0.5)
        tint = QColor(color)
        for stop, share in ((0.0, 1.0), (0.35, 0.68), (0.65, 0.27), (1.0, 0.0)):
            tint.setAlphaF(peak * share)
            gradient.setColorAt(stop, tint)
        painter.fillRect(image.rect(), gradient)
    painter.end()
    return image


def still_wash(size, base):
    """Dark mode's colour: one still blend across the window.

    A dark canvas has only a few shades between plain and tinted. Round glows show those steps
    as rings, and moving them makes the rings jump. So this has no circles and does not move,
    and it is dithered, which hides the steps.
    """
    width, height = max(2, size.width()), max(2, size.height())
    across = numpy.linspace(0.0, 1.0, width, dtype=numpy.float32)
    down = numpy.linspace(0.0, 1.0, height, dtype=numpy.float32)
    strength = PEAK_DARK * (0.2 + 0.8 * down * down * (3 - 2 * down))  # eases in from the top
    canvas = numpy.array([base.red(), base.green(), base.blue()], dtype=numpy.float32)
    colors = [QColor(color) for color in PALETTE]
    tint = numpy.stack(
        [
            numpy.interp(across, [0.0, 0.5, 1.0], [getattr(c, part)() for c in colors])
            for part in ("red", "green", "blue")
        ],
        axis=-1,
    ).astype(numpy.float32)
    pixels = canvas + (tint[None, :, :] - canvas) * strength[:, None, None]
    noise = numpy.random.default_rng(7)
    pixels += noise.random((height, width, 1), dtype=numpy.float32)
    pixels -= noise.random((height, width, 1), dtype=numpy.float32)
    bytes_ = numpy.ascontiguousarray(numpy.clip(numpy.rint(pixels), 0, 255).astype(numpy.uint8))
    image = QImage(bytes_.data, width, height, width * 3, QImage.Format.Format_RGB888)
    return image.copy()  # the array goes away; the image must keep its own pixels


@lru_cache(maxsize=4)
def grain(ratio):
    """A fixed speckle, one dot to a screen pixel: half lighter and half darker."""
    noise = random.Random(7)
    values = bytes(noise.randrange(256) for _ in range(GRAIN_TILE * GRAIN_TILE))
    image = QImage(values, GRAIN_TILE, GRAIN_TILE, GRAIN_TILE, QImage.Format.Format_Grayscale8)
    tile = QPixmap.fromImage(image.convertToFormat(QImage.Format.Format_RGB32))
    tile.setDevicePixelRatio(ratio)
    return tile


class AuraBackdrop(Backdrop):
    """The workspace's canvas, with the colour on it. Panels above let it through."""

    def __init__(self):
        super().__init__()
        # Every pixel is painted here, so a frame does not redraw the window behind.
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.phase = 0.0
        self.covered = False  # an opaque sheet fills the window: nothing to animate
        self.remaining = float(DRIFT_SECONDS)
        self.cache, self.cache_key = None, None
        self.watching = False
        self.timer = QTimer(self)
        self.timer.setInterval(FRAME_MS)
        self.timer.timeout.connect(self.advance)
        QGuiApplication.instance().applicationStateChanged.connect(self.state_changed)

    def invalidate(self):
        super().invalidate()
        if self.watching:  # a setting just changed: stop or start now, not a frame later
            self.wake()

    def state_changed(self, state):
        if state == Qt.ApplicationState.ApplicationActive:
            self.wake()
        else:
            self.sync()

    def wake(self):
        self.remaining = float(DRIFT_SECONDS)
        self.sync()

    def may_drift(self):
        window = self.window()
        return (
            self.isVisible()
            and not self.covered
            and not self.dark()  # moving colour on a dark canvas jumps between shades
            and self.remaining > 0
            and not window.isMinimized()
            and not motion.reduced()
            and not self.reduced_transparency
            and QGuiApplication.applicationState() == Qt.ApplicationState.ApplicationActive
        )

    def dark(self):
        return QColor(self.theme.bg).lightness() < 128

    def sync(self, *_):
        if self.may_drift():
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()

    def advance(self):
        if not self.may_drift():  # a setting changed since the last frame
            self.timer.stop()
            return
        self.phase += FRAME_MS / 1000  # seconds of drift, so it resumes where it stopped
        self.remaining = round(self.remaining - FRAME_MS / 1000, 3)
        self.update()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self.watching:
            self.watching = True
            self.window().installEventFilter(self)
        self.wake()

    def hideEvent(self, event):  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() == QEvent.Type.WindowStateChange:
            self.wake()  # back from being minimised
        elif event.type() == QEvent.Type.ActivationChange:
            self.sync()
        return super().eventFilter(watched, event)

    def paintEvent(self, event):  # noqa: N802
        # Turning Reduce motion or Reduce transparency off repaints, which restarts the drift.
        if not self.timer.isActive() and self.may_drift():
            self.timer.start()
        self.paint(QPainter(self))

    def paint_under(self, painter, widget):
        """Paint on `widget` exactly what shows behind it, so it can cover content unseen."""
        painter.save()
        painter.translate(-widget.mapTo(self, QPoint(0, 0)))
        self.paint(painter)
        painter.restore()
        panels = []
        parent = widget.parentWidget()
        while parent is not None and parent is not self:
            if isinstance(parent, ClearFrame) and parent.veil and not self.reduced_transparency:
                panels.append(parent)
            parent = parent.parentWidget()
        for panel in reversed(panels):
            painter.fillRect(widget.rect(), panel.tone())

    def paint(self, painter):
        if self.reduced_transparency:
            painter.fillRect(self.rect(), QColor(self.theme.canvas))
            return
        if self.covered:
            painter.fillRect(self.rect(), QColor(self.theme.bg))
            return
        if self.dark():
            key = (self.width(), self.height(), self.theme.bg)
            if key != self.cache_key:
                self.cache_key = key
                self.cache = still_wash(self.size(), QColor(self.theme.bg))
            painter.drawImage(QRectF(self.rect()), self.cache)
            return
        size = QSize(max(8, self.width() // SHRINK), max(8, self.height() // SHRINK))
        key = (size.width(), size.height(), round(self.phase, 3), self.theme.bg)
        if key != self.cache_key:
            self.cache_key = key
            self.cache = wash(size, QColor(self.theme.bg), self.phase)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(QRectF(self.rect()), self.cache)
        painter.setOpacity(GRAIN)
        painter.drawTiledPixmap(self.rect(), grain(self.devicePixelRatioF()))


class ClearFrame(GlassFrame):
    """A panel that lets the colour through, keeping its edge and a veil of its own tone."""

    def __init__(self, *, layer, veil=0.0):
        super().__init__(layer=layer, radius=0)
        self.veil = veil

    def tone(self):
        tone = QColor(self.theme.sidebar if self.layer == "sidebar" else self.theme.bg)
        tone.setAlphaF(self.veil)
        return tone

    def paintEvent(self, event):  # noqa: N802
        if self.reduced_transparency:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        if self.veil:
            painter.fillRect(self.rect(), self.tone())
        painter.setPen(QPen(QColor(self.theme.border), 1))
        painter.drawLine(0, 0, 0, self.height())
