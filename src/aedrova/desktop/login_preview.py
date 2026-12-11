"""Decorative workspace preview on the account sign-in page."""

from math import pi, sin

from PySide6.QtCore import QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from aedrova.desktop import motion
from aedrova.desktop.brand import ASSETS, paint_brand_mark


class LoginPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(284, 120)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.window_art = QPixmap(str(ASSETS / "onboarding/login-workspace.png"))
        self.highlight_art = QPixmap(str(ASSETS / "onboarding/login-highlight.png"))
        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.setDuration(3400)
        self.animation.valueChanged.connect(self.animate)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not motion.reduced():
            self.animation.start()

    def hideEvent(self, event):  # noqa: N802
        self.animation.stop()
        super().hideEvent(event)

    def animate(self):
        if motion.reduced():
            self.animation.stop()
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(QRectF(0, 3, 284, 114), self.window_art, QRectF(self.window_art.rect()))
        paint_brand_mark(painter, QRectF(83, 38, 23, 23))

        progress = 0.0 if motion.reduced() else self.animation.currentValue() or 0.0
        pulse = sin(pi * progress)
        painter.setOpacity(0.44 + 0.4 * pulse)
        painter.drawPixmap(
            QRectF(117 + 12 * pulse, 39, 90, 18),
            self.highlight_art,
            QRectF(self.highlight_art.rect()),
        )
