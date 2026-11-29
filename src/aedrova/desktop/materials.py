"""Qt-rendered neutral surfaces and restrained tactile motion. No browser or external assets."""

from PySide6.QtCore import (
    Property,
    QEvent,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRectF,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsEffect,
    QGridLayout,
    QPushButton,
    QScrollArea,
    QWidget,
)
from shiboken6 import isValid

from aedrova.desktop import motion
from aedrova.desktop.theme import LIGHT


def system_font(size=14, weight=QFont.Weight.Normal, tracking=0.0):
    result = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    result.setPixelSize(size)
    result.setWeight(weight)
    result.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, tracking)
    return result


class Backdrop(QWidget):
    """Cached neutral canvas shared by native workspace surfaces."""

    def __init__(self):
        super().__init__()
        self.theme = LIGHT
        self.reduced_transparency = False
        self._cache_key = None
        self.blurred = QImage()

    def invalidate(self):
        self._cache_key = None
        self.update()

    def texture(self):
        key = (self.size(), self.theme.name, self.reduced_transparency)
        if key == self._cache_key:
            return self.blurred
        self._cache_key = key

        width, height = max(1, self.width() // 4), max(1, self.height() // 4)
        source = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        source.fill(QColor(self.theme.canvas))
        self.blurred = source
        return source

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(self.rect(), self.texture())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)


class GlassFrame(QFrame):
    def __init__(self, *, layer="surface", radius=10):
        super().__init__()
        self.layer = layer
        self.radius = radius
        self.theme = LIGHT
        self.reduced_transparency = False
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, self.radius, self.radius)
        painter.setClipPath(path)
        fill = self.theme.sidebar if self.layer == "sidebar" else self.theme.bg
        painter.fillPath(path, QColor(fill))
        painter.setClipping(False)
        painter.setPen(QPen(QColor(self.theme.border), 1))
        if self.layer in ("main", "sidebar"):

            painter.drawLine(0, 0, 0, self.height())
        else:
            painter.drawRoundedRect(rect, self.radius, self.radius)


class ScaleEffect(QGraphicsEffect):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._scale = 1.0

    def get_scale(self):
        return self._scale

    def set_scale(self, value):
        self._scale = value
        self.update()

    scale = Property(float, get_scale, set_scale)

    def boundingRectFor(self, rect):  # noqa: N802
        padding = max(5.0, rect.width() * 0.02, rect.height() * 0.02)
        return rect.adjusted(-padding, -padding, padding, padding)

    def draw(self, painter):
        offset = QPoint()
        pixmap = self.sourcePixmap(Qt.CoordinateSystem.LogicalCoordinates, offset)
        center = self.sourceBoundingRect().center()
        painter.save()
        painter.translate(center)
        painter.scale(self._scale, self._scale)
        painter.translate(-center)
        painter.drawPixmap(offset, pixmap)
        painter.restore()


class SpringMotion(QObject):
    def __init__(self, widget):
        super().__init__(widget)
        self.widget = widget
        self._effect = None  # attached on the first press, so buttons at rest cost nothing
        self.animation = QPropertyAnimation(self)
        self.animation.setPropertyName(b"scale")
        self.animation.finished.connect(self.rest)
        self.enabled = True
        self.by_mouse = False
        widget.installEventFilter(self)
        widget.pressed.connect(self.press)
        widget.released.connect(lambda: self.animate(1.0))

    @property
    def effect(self):
        # A fade replaces a widget's effect, which destroys ours: make a new one then.
        if self._effect is None or not isValid(self._effect):
            self._effect = ScaleEffect(self.widget)
            self._effect.setEnabled(False)
        return self._effect

    def press(self):
        # Keyboard activation is used all day and should feel instant, so it never moves.
        if self.by_mouse:
            self.animate(motion.PRESSED_SCALE, motion.PRESS)

    def animate(self, target, duration=None):
        self.animation.stop()
        if not self.enabled or (target == self.effect.get_scale() == 1.0):
            self.effect.set_scale(1.0)
            self.effect.setEnabled(False)
            return
        effect = self.effect
        current = self.widget.graphicsEffect()
        if current is not effect:
            if current is not None:  # a fade is using it: leave that alone
                return
            self.widget.setGraphicsEffect(effect)
        effect.setEnabled(True)
        self.animation.setTargetObject(effect)
        self.animation.setDuration(duration or motion.RELEASE)
        self.animation.setStartValue(self.effect.get_scale())
        self.animation.setEndValue(target)
        self.animation.setEasingCurve(motion.ease_out())
        self.animation.start()

    def rest(self):
        if self.effect.get_scale() == 1.0:
            self.effect.setEnabled(False)

    def set_enabled(self, enabled):
        self.enabled = enabled
        if not enabled:
            self.animation.stop()
            self.effect.set_scale(1.0)
            self.effect.setEnabled(False)

    def eventFilter(self, watched, event):  # noqa: N802
        kind = event.type()
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            self.by_mouse = True
        elif kind == QEvent.Type.KeyPress:
            self.by_mouse = False
        elif kind == QEvent.Type.MouseButtonRelease:
            self.animate(1.0)  # also when the pointer let go outside the button
        elif kind == QEvent.Type.Leave and not self.widget.isDown():
            self.animate(1.0)
        elif kind == QEvent.Type.EnabledChange and not self.widget.isEnabled():
            self.animate(1.0)
        return False


class SpringButton(QPushButton):
    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.motion = SpringMotion(self)
        self.motion.set_enabled(not bool(QApplication.instance().property("reduceMotion")))


class DocumentTile(SpringButton):
    """A full-surface interactive document tile, not nested buttons inside a card."""

    def __init__(self, title, subtitle, number):
        super().__init__()
        self.title, self.subtitle, self.number = title, subtitle, number
        self.theme = LIGHT
        self.setAccessibleName(f"Open {title}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(188)
        self.setMinimumWidth(220)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self.theme
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        painter.setPen(QColor(t.border))
        painter.setBrush(QColor(t.surface))
        painter.drawRoundedRect(r, 10, 10)
        painter.setPen(QColor(t.muted))
        painter.setFont(system_font(11, QFont.Weight.Medium))
        painter.drawText(QRectF(26, 23, 180, 18), f"{self.number}  /  REFERENCE")
        painter.setPen(QPen(QColor(t.secondary), 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(28, 60, 40, 48), 6, 6)
        for y, length in ((73, 21), (81, 21), (89, 14)):
            painter.drawLine(37, y, 37 + length, y)
        painter.setPen(QColor(t.text))
        painter.setFont(system_font(18, QFont.Weight.DemiBold))
        title = painter.fontMetrics().elidedText(
            self.title, Qt.TextElideMode.ElideRight, self.width() - 54
        )
        painter.drawText(QRectF(26, 116, self.width() - 52, 30), title)
        painter.setPen(QColor(t.muted))
        painter.setFont(system_font(13))
        painter.drawText(
            QRectF(26, 148, self.width() - 80, 36), Qt.TextFlag.TextWordWrap, self.subtitle
        )
        painter.setPen(QColor(t.accent))
        painter.setFont(system_font(20))
        painter.drawText(QRectF(self.width() - 50, self.height() - 47, 24, 24), "↗")
        if self.hasFocus():
            painter.setPen(QPen(QColor(t.accent), 2))
            painter.drawRoundedRect(r.adjusted(2, 2, -2, -2), 22, 22)


class AdaptiveBento(QWidget):
    """Reflow into a single column at compact desktop widths."""

    def __init__(self, tiles, *, asymmetric=False):
        super().__init__()
        self.tiles = tiles
        self.asymmetric = asymmetric
        self.columns = None
        self.viewport = None
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(16)
        self._reflow(1)

    def _reflow(self, columns):
        if columns == self.columns:
            return
        self.columns = columns
        for tile in self.tiles:
            self.grid.removeWidget(tile)
        self.grid.setColumnStretch(0, 3 if self.asymmetric and columns == 2 else 1)
        self.grid.setColumnStretch(1, 2 if self.asymmetric and columns == 2 else 0)
        if columns == 1:
            for row, tile in enumerate(self.tiles):
                self.grid.addWidget(tile, row, 0, 1, 2)
        elif self.asymmetric:
            self.grid.addWidget(self.tiles[0], 0, 0, 2, 1)
            self.grid.addWidget(self.tiles[1], 0, 1)
            self.grid.addWidget(self.tiles[2], 1, 1)
        else:
            for column, tile in enumerate(self.tiles):
                self.grid.addWidget(tile, 0, column)

    def reflow_available(self):
        width = self.width()
        if self.viewport is not None:
            margins = self.parentWidget().layout().contentsMargins()
            width = min(width, self.viewport.width() - margins.left() - margins.right())
        self._reflow(2 if width >= (720 if self.asymmetric else 550) else 1)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent is not None and self.viewport is None:
            self.viewport = parent.viewport()
            self.viewport.installEventFilter(self)
        self.reflow_available()

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.viewport and event.type() == QEvent.Type.Resize:
            self.reflow_available()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.reflow_available()
