"""The supplied Aedrova artwork, preserved intact and framed for native surfaces."""

import sys
from functools import lru_cache
from math import ceil
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPalette
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget

ASSETS = Path(__file__).parent / "assets"


WORDMARK = ASSETS / "aedrova-wordmark.svg"
WORDMARK_ASPECT = 380.5 / 74.48
WORDMARK_CANVAS_SCALE = 80.48 / 74.48


@lru_cache(maxsize=16)
def wordmark_artwork(ink):
    svg = WORDMARK.read_text(encoding="utf-8").replace("currentColor", ink)
    return QSvgRenderer(QByteArray(svg.encode("utf-8")))


def paint_brand_wordmark(painter, bounds, color):
    painter.save()
    painter.translate(bounds.left() + bounds.height() * 0.1, bounds.top())
    painter.shear(-0.1, 0)
    wordmark_artwork(color.name()).render(
        painter, QRectF(0, 0, bounds.width() - bounds.height() * 0.1, bounds.height())
    )
    painter.restore()


def paint_brand_lockup(painter, center, mark_size, text_height, color):
    text_width = text_height * WORDMARK_ASPECT
    canvas_height = text_height * WORDMARK_CANVAS_SCALE
    gap = mark_size * 0.2
    left = center.x() - (mark_size + gap + text_width) / 2
    paint_brand_mark(
        painter,
        QRectF(left, center.y() - mark_size / 2, mark_size, mark_size),
        light=color.lightness() < 128,
    )
    paint_brand_wordmark(
        painter,
        QRectF(left + mark_size + gap, center.y() - canvas_height / 2, text_width, canvas_height),
        color,
    )


class BrandWordmark(QWidget):
    def __init__(self, height):
        super().__init__()
        self.canvas_height = height * WORDMARK_CANVAS_SCALE
        self.setFixedSize(round(height * WORDMARK_ASPECT), ceil(self.canvas_height))
        self.setAccessibleName("Aedrova")

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        color = getattr(self, "ink", None) or self.palette().color(
            QPalette.ColorRole.WindowText
        )
        top = (self.height() - self.canvas_height) / 2
        paint_brand_wordmark(painter, QRectF(0, top, self.width(), self.canvas_height), color)


class BrandLockup(QWidget):
    def __init__(self, mark_size=32, text_height=18, steel=False):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(round(mark_size * 0.2))
        mark = BrandMark(mark_size, steel=steel)
        mark.setAccessibleName("")
        layout.addWidget(mark, alignment=Qt.AlignmentFlag.AlignCenter)
        word = BrandWordmark(text_height)
        if steel:
            word.ink = QColor("#6F768A")  # the same ink in both themes
        layout.addWidget(word, alignment=Qt.AlignmentFlag.AlignCenter)
        self.setFixedSize(layout.sizeHint())


def brand_image(*, light=None):
    if light is None:
        light = QApplication.palette().window().color().lightness() >= 128
    return _render_mark(light)


@lru_cache(maxsize=1)
def steel_image():
    """One mid-tone artwork that reads on a light and on a dark sidebar, on a clear background."""
    image = QImage(416, 208, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as painter:
        QSvgRenderer(str(ASSETS / "graphite-steel.svg")).render(painter)
    return image


@lru_cache(maxsize=2)
def _render_mark(light):
    image = QImage(416, 208, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as painter:
        asset = "graphite-light.svg" if light else "graphite.svg"
        QSvgRenderer(str(ASSETS / asset)).render(painter)
    return image


def app_icon():

    resources = Path(sys.executable).parent.parent / "Resources"
    if (
        sys.platform == "darwin"
        and resources.parent.name == "Contents"
        and (resources / "Assets.car").is_file()
    ):
        return QIcon()
    return QIcon(str(ASSETS / ("aedrova.ico" if sys.platform == "win32" else "aedrova.icns")))


def paint_brand_mark(painter, rect, *, light, steel=False):
    image = steel_image() if steel else brand_image(light=light)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    area = rect.adjusted(1, 1, -1, -1)
    size = image.size().scaled(area.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
    target = QRectF(0, 0, size.width(), size.height())
    target.moveCenter(area.center())
    painter.drawImage(target, image)
    painter.restore()


class BrandMark(QWidget):
    """The mark holds still: it is seen all day and never implies an active agent."""

    def __init__(self, size=40, steel=False):
        super().__init__()
        self.steel = steel
        self.setFixedSize(size, size)
        self.setAccessibleName("Aedrova brand mark")
        self.setToolTip("Aedrova · Where teams and AI build together")

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        light = self.palette().windowText().color().lightness() < 128
        paint_brand_mark(painter, QRectF(self.rect()), light=light, steel=self.steel)
