"""The first Bud screen: a glass dome that lifts into a bead and lets the Buds out.

The glass is a real displacement: the page is drawn once, then the pixels under the
dome are re-sampled, magnified at the middle, pulled in from outside at the rim and
split slightly by colour. Drag it up, click it or press Space; drag down to put it back.
"""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from aedrova.desktop import motion

BEAD = 30.0  # radius of the lifted glass
LIFT = 520  # milliseconds
# Where each Bud settles, as fractions of the page, and its size.
PLUME = (
    (0.17, 0.57, 82),
    (0.31, 0.45, 96),
    (0.46, 0.55, 108),
    (0.60, 0.43, 90),
    (0.72, 0.57, 100),
    (0.85, 0.47, 78),
)


def _mix(a, b, t):
    return a + (b - a) * t


class GlassWelcome(QWidget):
    def __init__(self, color, parent=None):
        super().__init__(parent)
        self.color = color
        self.progress = 0.0
        self.energy = 0.0  # how hard the glass is being pushed; lights the crown
        self._press = None
        self.setMinimumSize(560, 400)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setAccessibleName("Meet your Bud. Press Space to lift the glass.")
        self.lift = QVariantAnimation(self)
        self.lift.setDuration(LIFT)
        self.lift.setEasingCurve(motion.ease_out())
        self.lift.valueChanged.connect(self._step)
        self.lift.finished.connect(lambda: self._set(self.progress, 0.0))

    # -- geometry and movement ------------------------------------------------------
    def orb(self):
        w, h, t = self.width(), self.height(), self.progress
        big = w * 0.46
        radius = _mix(big, BEAD, t)
        centre = _mix(h + big * 0.62, h - BEAD - 14, t)
        return QRectF(w / 2 - radius, centre - radius, radius * 2, radius * 2)

    def _set(self, progress, energy):
        self.progress = min(1.0, max(0.0, progress))
        self.energy = energy
        self.update()

    def _step(self, value):
        self._set(value, min(1.0, abs(value - self.progress) * 14))

    def settle(self, target):
        self.lift.stop()
        if motion.reduced() or self.progress == target:
            self._set(target, 0.0)
            return
        self.lift.setStartValue(float(self.progress))
        self.lift.setEndValue(float(target))
        self.lift.start()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.orb().contains(event.position()):
            self.lift.stop()
            self._press = (event.position().y(), self.progress, False)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._press is None:
            return
        y, start, _moved = self._press
        travel = max(1.0, self.height() * 0.6)
        progress = start + (y - event.position().y()) / travel
        moved = abs(event.position().y() - y) > 4
        self._press = (y, start, moved or self._press[2])
        self._set(progress, min(1.0, abs(progress - self.progress) * 14))

    def mouseReleaseEvent(self, _event):  # noqa: N802
        if self._press is None:
            return
        _, start, moved = self._press
        self._press = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if moved:
            self.settle(1.0 if self.progress > (0.3 if start < 0.5 else 0.7) else 0.0)
        else:
            self.settle(0.0 if start > 0.5 else 1.0)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Up):
            self.settle(1.0)
        elif event.key() == Qt.Key.Key_Down:
            self.settle(0.0)
        else:
            super().keyPressEvent(event)

    # -- drawing --------------------------------------------------------------------
    def scene(self):
        """The page without the glass, at the screen's pixel density."""
        from aedrova.desktop.personal_bud import CHARACTERS, portrait

        ratio = self.devicePixelRatioF()
        w, h, t = self.width(), self.height(), self.progress
        image = QImage(int(w * ratio), int(h * ratio), QImage.Format.Format_RGBA8888)
        image.setDevicePixelRatio(ratio)
        paper = self.palette().base().color()
        ink = self.palette().windowText().color()
        quiet = QColor(ink)
        quiet.setAlpha(150)
        image.fill(paper)
        with QPainter(image) as p:
            p.setRenderHints(
                QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
            )
            glow = QRadialGradient(QPointF(w / 2, 0), w * 0.62)
            glow.setColorAt(0, QColor(60, 130, 255, 70))
            glow.setColorAt(1, QColor(60, 130, 255, 0))
            p.fillRect(QRectF(0, 0, w, h), glow)
            horizon = QLinearGradient(0, h * 0.45, 0, h)
            horizon.setColorAt(0, QColor(130, 170, 255, 0))
            horizon.setColorAt(1, QColor(130, 170, 255, 62))
            p.fillRect(QRectF(0, h * 0.45, w, h * 0.55), horizon)

            font = self.font()
            font.setPixelSize(40)
            font.setWeight(font.Weight.Medium)
            p.setFont(font)
            p.setPen(ink)
            p.drawText(QRectF(0, 34, w, 52), Qt.AlignmentFlag.AlignCenter, "Meet your Bud")
            font.setPixelSize(15)
            font.setWeight(font.Weight.Normal)
            p.setFont(font)
            p.setPen(quiet)
            p.drawText(
                QRectF(0, 92, w, 24),
                Qt.AlignmentFlag.AlignCenter,
                "A private teammate that remembers what matters to you.",
            )
            if t < 1:
                p.setOpacity(1 - t)
                p.drawText(
                    QRectF(0, h * 0.44, w, 22),
                    Qt.AlignmentFlag.AlignCenter,
                    "Drag the glass up",
                )
            # The Buds wait under the glass and surface as it rises.
            seen = 0.35 + 0.65 * t
            for index, (name, (fx, fy, size)) in enumerate(zip(CHARACTERS, PLUME, strict=True)):
                wait = QPointF(w * (0.24 + index * 0.104), h - 46 - 26 * (index % 2))
                home = QPointF(w * fx, h * fy)
                eased = t * t * (3 - 2 * t)
                point = wait + (home - wait) * eased if t else wait
                if motion.reduced() and t == 1:
                    point = home
                side = _mix(size * 0.72, size, eased)
                p.setOpacity(seen)
                portrait(name, self.color).paint(
                    p,
                    int(point.x() - side / 2),
                    int(point.y() - side / 2),
                    int(side),
                    int(side),
                )
        return image

    def paintEvent(self, _event):  # noqa: N802
        scene = self.scene()
        ratio = scene.devicePixelRatio()
        orb = self.orb()
        with QPainter(self) as p:
            p.setRenderHints(
                QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
            )
            p.drawImage(0, 0, scene)
            lens, at = refract(scene, orb, ratio)
            if lens is not None:
                p.drawImage(at, lens)
            self._dress(p, orb)

    def _dress(self, p, orb):
        """Rim light, the pushed-glass caustic and, once lifted, the way back."""
        p.setBrush(Qt.BrushStyle.NoBrush)
        rim = QLinearGradient(orb.topLeft(), orb.bottomRight())
        rim.setColorAt(0, QColor(255, 255, 255, 235))
        rim.setColorAt(0.5, QColor(150, 180, 255, 70))
        rim.setColorAt(1, QColor(255, 255, 255, 200))
        p.setPen(QPen(rim, 1.6))
        p.drawEllipse(orb.adjusted(1, 1, -1, -1))
        if self.energy > 0.01:
            crown = QPointF(orb.center().x(), orb.top() + orb.height() * 0.12)
            bloom = QRadialGradient(crown, orb.width() * 0.3)
            bloom.setColorAt(0, QColor(80, 170, 255, int(120 * self.energy)))
            bloom.setColorAt(0.55, QColor(170, 140, 255, int(60 * self.energy)))
            bloom.setColorAt(1, QColor(170, 140, 255, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bloom)
            p.drawEllipse(orb)
        if self.progress > 0.92:
            centre = orb.center()
            ink = self.palette().windowText().color()
            ink.setAlpha(int(200 * (self.progress - 0.92) / 0.08))
            p.setPen(QPen(ink, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(centre + QPointF(-6, -2), centre + QPointF(0, 4))
            p.drawLine(centre + QPointF(0, 4), centre + QPointF(6, -2))


def refract(scene, orb, ratio):
    """The pixels seen through the glass, and where to draw them."""
    width, height = scene.width(), scene.height()
    cx, cy, radius = orb.center().x() * ratio, orb.center().y() * ratio, orb.width() * ratio / 2
    left, top = max(0, int(cx - radius)), max(0, int(cy - radius))
    right, bottom = min(width, int(cx + radius) + 2), min(height, int(cy + radius) + 2)
    if right <= left or bottom <= top:
        return None, QPointF()
    source = np.frombuffer(scene.constBits(), np.uint8).reshape(height, width, 4)
    y, x = np.mgrid[top:bottom, left:right].astype(np.float32)
    u, v = x + 0.5 - cx, y + 0.5 - cy
    distance = np.hypot(u, v)
    edge = np.clip(distance / radius, 0, 1)
    bend = edge**7

    def sample(scale, channel):
        xs = np.clip((cx + u * scale).astype(np.int32), 0, width - 1)
        ys = np.clip((cy + v * scale).astype(np.int32), 0, height - 1)
        return source[ys, xs, channel]

    reach = 0.88 + 0.34 * bend
    out = np.empty((bottom - top, right - left, 4), np.uint8)
    for channel, split in enumerate((0.035, 0.0, -0.035)):
        out[:, :, channel] = sample(reach + split * bend, channel)
    body = out[:, :, :3].astype(np.float32)
    body += (255 - body) * (0.06 + 0.34 * edge**14)[:, :, None]  # a milky lip
    out[:, :, :3] = body.clip(0, 255)
    out[:, :, 3] = 255 * np.clip(radius - distance + 0.5, 0, 1)
    image = QImage(
        out.data, right - left, bottom - top, (right - left) * 4, QImage.Format.Format_RGBA8888
    ).copy()
    image.setDevicePixelRatio(ratio)
    return image, QPointF(left / ratio, top / ratio)
