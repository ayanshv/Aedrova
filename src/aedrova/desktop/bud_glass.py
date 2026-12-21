"""A small refractive lens over the personal Bud portrait."""

from functools import lru_cache

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QPushButton, QWidget

from aedrova.desktop.personal_bud import portrait

# The portrait and the optical backing share the same geometry.
TOP = 53
SIZE = 62
HEIGHT = 38


@lru_cache(maxsize=32)
def lens(width, face, color, state, dark, scale):
    w, h = width * scale, HEIGHT * scale
    backing = QImage(w, h + TOP * scale, QImage.Format_RGBA8888)
    backing.fill(QColor("#191919" if dark else "#ffffff"))
    with QPainter(backing) as brush:
        portrait(face, color, state).paint(
            brush, ((width - SIZE) // 2) * scale, 0, SIZE * scale, SIZE * scale
        )
    scene = np.frombuffer(backing.constBits(), np.uint8).reshape(-1, w, 4)
    # Soften high-frequency detail before compressing it into the rim.
    scene = scene.astype(np.float32)
    for axis in (0, 1):
        scene = sum(np.roll(scene, i, axis=axis) for i in range(-3, 4)) / 7
    # Signed distance to a capsule. Bend rays most strongly along its curved lip.
    y, x = np.mgrid[:h, :w].astype(np.float32) / scale + 0.5 / scale
    u, v = x - width / 2, y - HEIGHT / 2
    dx = u - np.clip(u, -(width - HEIGHT) / 2, (width - HEIGHT) / 2)
    radius = np.maximum(np.hypot(dx, v), 0.001)
    nx, ny = dx / radius, v / radius
    depth = HEIGHT / 2 - 1.5 - radius
    bend = np.exp(-np.maximum(depth, 0) / 3.5)

    def sample(xx, yy):
        return scene[
            np.clip(((yy + TOP) * scale).astype(int), 0, len(scene) - 1),
            np.clip((xx * scale).astype(int), 0, w - 1),
            :3,
        ].astype(np.float32)

    # A curved outer surface refracts the portrait. The lower rim reflects it.
    sx = width / 2 + u * (0.88 - 0.34 * bend) + 14 * nx * bend
    sy = y + ny * 30 * bend
    pixels = sample(sx, sy)
    pixels[:, :, 0] = sample(sx + nx * bend, sy + ny * bend)[:, :, 0]
    pixels[:, :, 2] = sample(sx - nx * bend, sy - ny * bend)[:, :, 2]
    reflection = sample(width / 2 - u * 0.74, -5 - 28 * bend)
    rgb = pixels * (0.10 + 0.48 * bend[..., None]) + (44 if dark else 206)
    rgb += (reflection - (25 if dark else 255)) * ((0.55 * bend * ny.clip(0, 1))[..., None])
    # Broad inner shadows and narrow opposing softbox reflections.
    light = np.abs(nx * 0.64 + ny * 0.76) ** 4
    rim = np.exp(-(((depth - 0.65) / 0.75) ** 2))
    glint = np.exp(-(((depth - 2.3) / 1.15) ** 2))
    rgb -= (bend * (25 if dark else 186))[..., None]
    rgb += ((34 + 164 * light) * rim + (8 + 56 * light) * glint)[..., None]
    rgb += (np.exp(-(((y - 5) / 4.0) ** 2)) * 22)[..., None]
    rgb -= (np.exp(-(((y - HEIGHT + 7) / 4.0) ** 2)) * 12)[..., None]
    if not dark:
        rgb -= (42 * np.exp(-(((depth - 1.8) / 1.7) ** 2)))[..., None]
    out = np.empty((h, w, 4), dtype=np.uint8)
    out[:, :, :3] = rgb.clip(0, 255)
    out[:, :, 3] = 255 * np.clip(depth * scale + 0.5, 0, 1)
    return QImage(out.data, w, h, w * 4, QImage.Format_RGBA8888).copy()


class NameLens(QPushButton):
    def __init__(self, chat):
        super().__init__()
        self.chat = chat
        self.dark = getattr(getattr(chat.host, "theme", None), "name", "") == "dark"
        self.setAutoDefault(False)
        self.setDefault(False)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Open " + chat.bud["name"] + "’s profile")
        self.setToolTip(self.accessibleName())
        self.clicked.connect(chat.toggle_rail)
        font = self.font()
        font.setPixelSize(15)
        font.setWeight(font.Weight.DemiBold)
        self.setFont(font)
        self.setFixedSize(
            min(190, max(78, self.fontMetrics().horizontalAdvance(chat.bud["name"]) + 48)), HEIGHT
        )
        self.hotspot = None
        self.setMouseTracking(True)

    def mouseMoveEvent(self, event):
        if not self.chat.host.reduced_motion:
            self.hotspot = event.position()
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.hotspot = None
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        state = self.chat.avatar.config.get("state", "idle")
        face, color = self.chat.bud["portrait"]
        image = lens(self.width(), face, color, state, self.dark, 3)
        with QPainter(self) as p:
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            rect = QRectF(self.rect())
            p.drawImage(rect, image)
            if self.hotspot is not None:
                shine = QRadialGradient(self.hotspot, 30)
                shine.setColorAt(0, QColor(255, 255, 255, 46))
                shine.setColorAt(1, QColor(255, 255, 255, 0))
                p.setBrush(shine)
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 17, 17)
            if self.hasFocus():
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(self.chat.accent), 1))
                p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 18, 18)
            if self.isDown():
                p.translate(0, 1)
            p.setPen(QColor("#ffffff" if self.dark else "#15161b"))
            name = p.fontMetrics().elidedText(
                self.chat.bud["name"], Qt.ElideRight, self.width() - 46
            )
            p.drawText(rect.adjusted(8, 0, -21, 0), Qt.AlignCenter, name)
            x, y = self.width() - 20, HEIGHT / 2
            p.setPen(
                QPen(QColor("#c8c8cb" if self.dark else "#55565b"), 1.8, Qt.SolidLine, Qt.RoundCap)
            )
            p.drawLine(QPointF(x - 1, y - 3.5), QPointF(x + 2, y))
            p.drawLine(QPointF(x + 2, y), QPointF(x - 1, y + 3.5))


def identity(chat):
    group = QWidget()
    avatar = chat.avatar
    avatar.setParent(group)
    avatar.setFixedSize(SIZE, SIZE)
    chat.name_lens = button = NameLens(chat)
    button.setParent(group)
    group.setFixedSize(button.width(), TOP + HEIGHT)
    avatar.move((group.width() - SIZE) // 2, 0)
    button.move(0, TOP)
    return group
