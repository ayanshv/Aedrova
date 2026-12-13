"""The first setup screen: a few words, and Aedrova itself rising beneath them.

The workspace is a real capture of the app (scripts/capture_opening_art.py). It leans back in
perspective, runs off the bottom edge and melts into the page. On arrival it rises and settles;
afterwards it follows the pointer by a few points. With Reduce Motion it simply sits in place.
"""

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QTransform,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QVBoxLayout, QWidget

from aedrova.desktop import motion

ART = Path(__file__).parent / "assets/onboarding"

TILT = 16.0  # degrees the workspace leans back once it has settled
START_TILT = 26.0  # and as it starts to rise
RISE = 60  # points it travels upward as it arrives
ENTRANCE_MS = 1100  # seen once, so it may take its time
LEAVE_MS = 260
DRIFT_POINTS = 6.0  # the most the pointer can move it sideways
DRIFT_DEGREES = 1.5  # and the most it can change its lean
DRIFT_EASE = 0.12  # share of the remaining distance covered each frame
WIDTH_SHARE = 0.82  # of the screen's width
HEIGHT_SHARE = 1.4  # never wider than this many times the screen's height
GAP = 64  # between the button and the top edge of the workspace
COMPACT_BELOW = 720  # a window shorter than this gets smaller words and closer spacing
COMPACT_GAP = 36
RADIUS = 16
FADE_FROM = 0.6  # the page starts to cover the workspace this far down


@lru_cache(maxsize=2)
def workspace_art(mode):
    return QPixmap(str(ART / f"opening-workspace-{mode}.png"))


class OpeningHero(QWidget):
    """Covers the whole setup window on its first screen."""

    def __init__(self, dialog, pieces, anchor):
        super().__init__(dialog)
        self.dialog, self.anchor = dialog, anchor
        self.title = pieces[1][0] if len(pieces) > 1 else None
        self.compact = False
        self.setObjectName("OpeningHero")
        self.setMouseTracking(True)
        self.mode = "light"
        self.workspace = workspace_art(self.mode)
        self._scaled = None
        self.progress = 1.0
        self.target = (0.0, 0.0)
        self.offset = [0.0, 0.0]

        column = QVBoxLayout(self)
        column.setContentsMargins(40, 0, 40, 0)
        column.setSpacing(0)
        column.addSpacing(0)  # resized with the window: see resizeEvent
        for piece, space in pieces:
            column.addWidget(piece, alignment=Qt.AlignmentFlag.AlignHCenter)
            if space:
                column.addSpacing(space)
        column.addStretch(1)

        self.entrance = QVariantAnimation(self)
        self.entrance.setStartValue(0.0)
        self.entrance.setEndValue(1.0)
        self.entrance.setDuration(ENTRANCE_MS)
        self.entrance.setEasingCurve(motion.ease_out())
        self.entrance.valueChanged.connect(self._advance)
        self.drift = QTimer(self)
        self.drift.setInterval(16)
        self.drift.timeout.connect(self._step_drift)
        self.leaving = None

    # Appearance ---------------------------------------------------------------------------

    def set_dark(self, dark):
        mode = "dark" if dark else "light"
        if mode != self.mode:
            self.mode = mode
            self.workspace = workspace_art(mode)
            self._scaled = None
            self.update()

    # Arrival and departure ----------------------------------------------------------------

    def arrive(self):
        """Shown again: stand in front of everything and play the entrance once more."""
        if self.leaving is not None:
            self.leaving.stop()
            self.leaving = None
        self.setGraphicsEffect(None)
        self.setGeometry(self.dialog.rect())
        self.raise_()
        self.show()
        self.offset = [0.0, 0.0]
        self.target = (0.0, 0.0)
        self.entrance.stop()
        if motion.reduced() or not self.dialog.isVisible():
            self.progress = 1.0 if motion.reduced() else 0.0
        else:
            self.progress = 0.0
            self.entrance.start()
        self.update()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        # The dialog was built hidden; its first appearance starts the entrance here.
        if self.progress == 0.0 and self.entrance.state() != QVariantAnimation.State.Running:
            if motion.reduced():
                self.progress = 1.0
            else:
                self.entrance.start()

    def leave(self):
        """Fade away over the next screen, which is already in place underneath."""
        self.entrance.stop()
        self.drift.stop()
        if self.isHidden():
            return
        if motion.reduced():
            self.hide()
            return
        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        fade = QVariantAnimation(self)
        fade.setStartValue(1.0)
        fade.setEndValue(0.0)
        fade.setDuration(LEAVE_MS)
        fade.setEasingCurve(motion.ease_out())
        fade.valueChanged.connect(effect.setOpacity)
        fade.finished.connect(self._gone)
        self.leaving = fade
        fade.start()

    def _gone(self):
        self.leaving = None
        self.hide()
        self.setGraphicsEffect(None)

    def _advance(self, value):
        self.progress = float(value)
        self.update()

    # Following the pointer ----------------------------------------------------------------

    def point_at(self, position):
        if motion.reduced() or self.progress < 1.0 or not self.width() or not self.height():
            self.target = (0.0, 0.0)
            return
        half_w, half_h = self.width() / 2, self.height() / 2
        across = max(-1.0, min(1.0, (position.x() - half_w) / half_w))
        down = max(-1.0, min(1.0, (position.y() - half_h) / half_h))
        # Toward the pointer sideways; leaning a touch further back when it is up high.
        self.target = (across * DRIFT_POINTS, -down * DRIFT_DEGREES)
        if not self.drift.isActive():
            self.drift.start()

    def mouseMoveEvent(self, event):  # noqa: N802
        self.point_at(event.position().toPoint())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        if self.progress >= 1.0 and not motion.reduced():
            self.target = (0.0, 0.0)
            self.drift.start()
        super().leaveEvent(event)

    def _step_drift(self):
        done = True
        for axis in (0, 1):
            remaining = self.target[axis] - self.offset[axis]
            if abs(remaining) > 0.01:
                self.offset[axis] += remaining * DRIFT_EASE
                done = False
            else:
                self.offset[axis] = self.target[axis]
        if done:
            self.drift.stop()
        self.update()

    # Geometry ------------------------------------------------------------------------------

    def resizeEvent(self, event):  # noqa: N802
        # On a tall screen the words sit lower, never hugging the top edge.
        compact = self.height() < COMPACT_BELOW
        if compact != self.compact and self.title is not None:
            self.compact = compact
            self.title.setProperty("compact", compact)
            self.title.style().unpolish(self.title)
            self.title.style().polish(self.title)
        top = int(self.height() * 0.1)
        self.layout().itemAt(0).changeSize(0, max(36 if compact else 56, top))
        self.layout().invalidate()
        self._scaled = None
        super().resizeEvent(event)

    def _size(self):
        width = min(self.width() * WIDTH_SHARE, self.height() * HEIGHT_SHARE)
        art = self.workspace
        ratio = art.height() / art.width() if not art.isNull() and art.width() else 0.61
        return width, width * ratio

    def _top(self):
        bottom = self.anchor.mapTo(self, QPoint(0, self.anchor.height())).y()
        gap = COMPACT_GAP if self.compact else GAP
        return bottom + gap + (1.0 - self.progress) * RISE

    def transform(self):
        width, _ = self._size()
        lean = START_TILT + (TILT - START_TILT) * self.progress + self.offset[1]
        shape = QTransform()
        shape.translate(self.width() / 2 + self.offset[0], self._top())
        shape.rotate(lean, Qt.Axis.XAxis)  # about its top edge: the bottom comes toward you
        shape.translate(-width / 2, 0)
        return shape

    def frame_bounds(self):
        width, height = self._size()
        return self.transform().mapRect(QRectF(0, 0, width, height))

    def _pixmap(self, width):
        ratio = self.devicePixelRatioF()
        pixels = max(1, round(width * ratio))
        if self._scaled is None or self._scaled.width() != pixels:
            self._scaled = self.workspace.scaledToWidth(
                pixels, Qt.TransformationMode.SmoothTransformation
            )
            self._scaled.setDevicePixelRatio(ratio)
        return self._scaled

    # Painting ------------------------------------------------------------------------------

    def paintEvent(self, event):  # noqa: N802
        theme = self.dialog.theme
        dark = self.mode == "dark"
        page = QColor(theme.bg)
        accent = QColor(theme.accent)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), page)

        # A soft light behind where the workspace stands.
        glow = QRadialGradient(
            self.width() / 2, self._top() + self.height() * 0.25, self.width() * 0.55
        )
        light = QColor(accent)
        light.setAlpha(46 if dark else 30)
        glow.setColorAt(0.0, light)
        light.setAlpha(0)
        glow.setColorAt(1.0, light)
        painter.fillRect(self.rect(), glow)

        width, height = self._size()
        frame = QRectF(0, 0, width, height)
        painter.save()
        painter.setOpacity(min(1.0, 0.25 + self.progress))
        painter.setTransform(self.transform())
        # A layered shadow under the window; cheap, and it bends with the perspective.
        painter.setPen(Qt.PenStyle.NoPen)
        for spread in range(1, 9):
            shade = QColor(0, 0, 0, 7 if dark else 3)
            painter.setBrush(shade)
            # It falls below and a little to the sides; nothing gathers along the top edge.
            grown = frame.adjusted(-spread * 2.5, spread * 3, spread * 2.5, spread * 6)
            painter.drawRoundedRect(grown, RADIUS + spread * 2, RADIUS + spread * 2)
        outline = QPainterPath()
        outline.addRoundedRect(frame, RADIUS, RADIUS)
        painter.setClipPath(outline)
        painter.drawPixmap(frame, self._pixmap(width), QRectF(self._pixmap(width).rect()))
        painter.setClipping(False)
        edge = QColor(theme.border)
        edge.setAlpha(220)
        painter.setPen(QPen(edge, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(outline)
        painter.restore()

        # The page rises over the lower part, so the workspace melts into it.
        fade = QLinearGradient(0, self.height() * FADE_FROM, 0, self.height())
        clear = QColor(page)
        clear.setAlpha(0)
        fade.setColorAt(0.0, clear)
        fade.setColorAt(1.0, page)
        painter.fillRect(
            QRectF(0, self.height() * FADE_FROM, self.width(), self.height() * (1 - FADE_FROM)),
            fade,
        )
        painter.end()
