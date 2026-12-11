"""Sign-in stage: a calm split card with the form on the left and Aedrova itself on the right."""

import random
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QTransform,
)
from PySide6.QtWidgets import QWidget

from aedrova.desktop import motion
from aedrova.desktop.materials import system_font
from aedrova.desktop.onboarding_art import GLOW_DARK, WASH_LIGHT, paint_onboarding_grid

ASSETS = Path(__file__).parent / "assets"
# One accent in both appearances (theme.LIGHT.accent and its pressed shade).
ACCENT = QColor("#246BFD")
ACCENT_DEEP = QColor("#1347C4")

# Light and dark tones for the stage around the card, the card and its line pattern.
STAGE = {
    "light": {"stage": "#E9EBEF", "card": "#F7F8FA", "edge": "#E0E3E9"},
    "dark": {"stage": "#141414", "card": "#1C1C1C", "edge": "#2C2C2C"},
}

SLIDES = (
    ("Build together.", "Bring team conversations, projects, and AI into one workspace."),
    ("Decisions stay found.", "Pin what your team agreed, right in the conversation."),
    (
        "Buds do the work.",
        "Mention a Bud in a channel. It builds and reports back.",
    ),
)


def appearance(widget):
    return (
        "dark" if widget.palette().color(QPalette.ColorRole.Window).lightness() < 128 else "light"
    )


@lru_cache(maxsize=1)
def grain():
    """A tile of soft noise; across the accent panel it reads as paper, not flat fill."""
    rng = random.Random(7)
    image = QImage(160, 160, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    for y in range(image.height()):
        for x in range(image.width()):
            light = rng.random() < 0.5
            alpha = rng.randint(0, 16)
            image.setPixelColor(
                x, y, QColor(255, 255, 255, alpha) if light else QColor(0, 0, 0, alpha)
            )
    return QPixmap.fromImage(image)


class LoginStage(QWidget):
    """The sign-in page: one rounded card on a soft canvas, faint geometry behind the form."""

    WIDE = 820  # below this the form keeps the whole card

    def __init__(self):
        super().__init__()
        self.preview = None

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.preview is not None:
            self.preview.setVisible(self.width() >= self.WIDE)

    def paintEvent(self, event):  # noqa: N802
        mode = appearance(self)
        tones = STAGE[mode]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(tones["stage"]))
        card = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        outline = QPainterPath()
        outline.addRoundedRect(card, 16, 16)
        painter.fillPath(outline, QColor(tones["card"]))

        painter.save()
        painter.setClipPath(outline)
        form = QRectF(card)
        if self.preview is not None and self.preview.isVisible():
            form.setRight(self.preview.geometry().left())
        if mode == "dark":
            glows = GLOW_DARK
            strength = 0.56
        else:
            glows = (
                (WASH_LIGHT[1], 0.29, 0.90, 0.10, 0.84),
                (WASH_LIGHT[2], 0.22, 0.78, 0.08, 0.32),
                (WASH_LIGHT[3], 0.29, 0.90, 0.93, 0.92),
            )
            strength = 1.22
        for hex_color, opacity, reach, x, y in glows:
            center = QPointF(form.left() + x * form.width(), form.top() + y * form.height())
            wash = QRadialGradient(center, form.width() * reach)
            tint = QColor(hex_color)
            tint.setAlphaF(opacity * strength)
            wash.setColorAt(0, tint)
            tint.setAlpha(0)
            wash.setColorAt(1, tint)
            painter.fillRect(form, wash)

        paint_onboarding_grid(painter, self.width(), self.height(), dark=mode == "dark")
        painter.restore()
        painter.setPen(QPen(QColor(tones["edge"]), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(outline)


class LoginPreview(QWidget):
    """Accent panel: a short headline that rotates slowly and the real workspace, in perspective."""

    INTERVAL = 7000

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 380)
        self.setMouseTracking(True)
        self.workspace = QPixmap(str(ASSETS / "onboarding/login-full-workspace.png"))
        self.slide = 0
        self.previous = 0
        self.progress = 1.0
        self.fade = QVariantAnimation(self)
        self.fade.setStartValue(0.0)
        self.fade.setEndValue(1.0)
        self.fade.setDuration(motion.SLOW * 2)  # out, then in: two short moves, not one long one
        self.fade.setEasingCurve(motion.ease_out())
        self.fade.valueChanged.connect(self._faded)
        self.timer = QTimer(self)
        self.timer.setInterval(self.INTERVAL)
        self.timer.timeout.connect(lambda: self.show_slide(self.slide + 1))

    def _phases(self):
        """The old slide leaves in the first third; the new one arrives once it has gone."""
        leaving = max(0.0, 1 - self.progress / 0.35)
        arriving = max(0.0, min(1.0, (self.progress - 0.3) / 0.7))
        return ((self.previous, leaving), (self.slide, arriving))

    def _faded(self, value):
        self.progress = float(value)
        self.update()

    def show_slide(self, index):
        index %= len(SLIDES)
        if index == self.slide:
            return
        self.previous, self.slide = self.slide, index
        self.fade.stop()
        if motion.reduced():
            self.progress = 1.0
            self.update()
        else:
            self.progress = 0.0
            self.fade.start()
        if self.isVisible():
            self.timer.start()  # a click restarts the wait

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.timer.start()

    def hideEvent(self, event):  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)

    def _inset(self):
        return max(32, round(self.width() * 0.085)), max(36, round(self.height() * 0.07))

    def _dots(self):
        inset, top = self._inset()
        y = top + 128
        rects, x = [], float(inset)
        for index in range(len(SLIDES)):
            width = 22 if index == self.slide else 6
            rects.append(QRectF(x, y, width, 6))
            x += width + 6
        return rects

    def mousePressEvent(self, event):  # noqa: N802
        for index, rect in enumerate(self._dots()):
            if rect.adjusted(-6, -10, 6, 10).contains(event.position()):
                self.show_slide(index)
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        over = any(r.adjusted(-6, -10, 6, 10).contains(event.position()) for r in self._dots())
        self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        bounds = QRectF(self.rect())
        panel = QPainterPath()
        panel.addRoundedRect(bounds, 12, 12)
        painter.setClipPath(panel)
        fill = QLinearGradient(bounds.topLeft(), bounds.bottomRight())
        fill.setColorAt(0, QColor("#2F74FF"))
        fill.setColorAt(0.6, ACCENT)
        fill.setColorAt(1, ACCENT_DEEP)
        painter.fillPath(panel, fill)
        # Light from the upper left, so the panel has a surface rather than a flat colour.
        glow = QLinearGradient(
            bounds.topLeft(), QPointF(bounds.width() * 0.6, bounds.height() * 0.5)
        )
        glow.setColorAt(0, QColor(255, 255, 255, 34))
        glow.setColorAt(1, QColor(255, 255, 255, 0))
        painter.fillPath(panel, glow)
        painter.fillPath(panel, QBrush(grain()))

        inset, top = self._inset()
        text_width = min(self.width() - inset * 2, 470)
        wrap = Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap
        for index, opacity in self._phases():
            if opacity <= 0.01 or (index == self.previous and index == self.slide and opacity < 1):
                continue
            headline, body = SLIDES[index]
            painter.setOpacity(opacity)
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(system_font(28, QFont.Weight.DemiBold, -0.4))
            painter.drawText(QRectF(inset, top, text_width, 40), wrap, self.tr(headline))
            painter.setPen(QColor(236, 242, 255, 220))
            painter.setFont(system_font(15))
            painter.drawText(QRectF(inset, top + 50, text_width, 54), wrap, self.tr(body))
        painter.setOpacity(1)

        painter.setPen(Qt.PenStyle.NoPen)
        for index, rect in enumerate(self._dots()):
            painter.setBrush(QColor(255, 255, 255, 235 if index == self.slide else 110))
            painter.drawRoundedRect(rect, 3, 3)

        # Each headline brings its own picture: the newer one rises a few points as it arrives.
        scenes = (self._paint_workspace, self._paint_decision, self._paint_bud)
        for index, opacity in self._phases():
            if opacity <= 0.01 or (index == self.previous and index == self.slide):
                continue
            rise = 0.0 if index == self.previous or motion.reduced() else (1 - opacity) * 16
            painter.save()
            painter.setOpacity(opacity)
            painter.translate(0, rise)
            scenes[index](painter)
            painter.restore()
        if self.previous == self.slide:
            scenes[self.slide](painter)

    def _paint_workspace(self, painter):
        if self.workspace.isNull():
            return
        w, h = self.width(), self.height()
        # Skip the captured menu bar (Workspace, View, Account, Help) and its rule: rows 0 to 21.
        menu_bar = 22
        source = QRectF(self.workspace.rect()).adjusted(0, menu_bar, 0, 0)
        # The window lies back on a desk, tipped toward the viewer, its far corner off the panel.
        target = QPolygonF(
            [
                QPointF(w * 0.27, h * 0.355),
                QPointF(w * 1.55, h * 0.66),
                QPointF(w * 1.10, h * 1.74),
                QPointF(w * -0.30, h * 1.07),
            ]
        )
        transform = QTransform()
        if not QTransform.quadToQuad(QPolygonF(source), target, transform):
            return
        painter.save()
        shape = QPainterPath()
        shape.addRoundedRect(source, 22, 22)
        for offset, alpha in ((54, 14), (34, 20), (18, 26)):
            painter.fillPath(
                transform.map(shape).translated(-offset * 0.25, offset), QColor(6, 26, 84, alpha)
            )
        painter.setTransform(transform, True)
        painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        painter.drawPixmap(source, self.workspace, source)
        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 150), 3))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(shape)
        painter.restore()

    def _float_card(self, painter, rect, radius=12, lift=1.0):
        """A white card resting above the panel: a wide soft shadow, then a crisp edge."""
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        for spread, alpha in ((28, 10), (16, 16), (7, 22)):
            shadow = QPainterPath()
            grown = rect.adjusted(-spread * 0.3, spread * 0.5, spread * 0.3, spread * 1.1)
            shadow.addRoundedRect(grown, radius + spread * 0.4, radius + spread * 0.4)
            painter.fillPath(shadow, QColor(6, 26, 84, round(alpha * lift)))
        painter.fillPath(path, QColor("#FFFFFF"))
        painter.setPen(QPen(QColor(255, 255, 255, 180), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        return path

    def _paint_decision(self, painter):
        """One pinned decision on its own card, with the earlier ones resting behind it."""
        w, h = self.width(), self.height()
        width = min(w * 0.76, 420)
        card = QRectF((w - width) / 2, h * 0.42, width, width * 0.52)
        # Earlier pins, stacked behind: shape only, so the eye stays on the front card.
        for step, alpha in ((2, 46), (1, 92)):
            behind = card.adjusted(step * 22, -step * 18, -step * 22, -step * 18)
            path = QPainterPath()
            path.addRoundedRect(behind, 16, 16)
            painter.fillPath(path, QColor(255, 255, 255, alpha))
        path = self._float_card(painter, card, radius=16, lift=1.3)
        pad = card.width() * 0.08
        x, right = card.left() + pad, card.right() - pad
        y = card.top() + pad
        painter.save()
        painter.setClipPath(path)

        # Pinned in #product
        badge = QRectF(x, y, 22, 22)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#EDF3FF"))
        painter.drawRoundedRect(badge, 8, 8)
        pin = QPen(ACCENT, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        pin.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pin)
        c = badge.center()
        painter.drawLine(c + QPointF(-3.5, 3.5), c + QPointF(3.5, -3.5))
        painter.drawPolyline(
            QPolygonF([c + QPointF(-1, -3.5), c + QPointF(3.5, -3.5), c + QPointF(3.5, 1)])
        )
        painter.setPen(QColor("#5B6573"))
        painter.setFont(system_font(12, QFont.Weight.Medium))
        painter.drawText(
            QRectF(x + 32, y, right - x - 32, 22),
            Qt.AlignmentFlag.AlignVCenter,
            self.tr("Pinned decision · #product"),
        )

        # The decision, said once and large.
        painter.setPen(QColor("#20242C"))
        painter.setFont(system_font(22, QFont.Weight.DemiBold, -0.3))
        painter.drawText(
            QRectF(x, y + 38, right - x, 32),
            Qt.AlignmentFlag.AlignLeft,
            self.tr("Three steps. Less friction."),
        )

        painter.setPen(QColor("#5B6573"))
        painter.setFont(system_font(13))
        painter.drawText(
            QRectF(x, y + 76, right - x, 40),
            Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
            self.tr("Optional invites and a clear path into the workspace."),
        )

        # Who decided it.
        rule_y = card.bottom() - pad - 40
        painter.setPen(QPen(QColor("#E4E7EC"), 1))
        painter.drawLine(QPointF(x, rule_y), QPointF(right, rule_y))
        avatar = QRectF(x, card.bottom() - pad - 26, 26, 26)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#EBEBEE"))
        painter.drawEllipse(avatar)
        painter.setPen(QColor("#414955"))
        painter.setFont(system_font(10, QFont.Weight.DemiBold))
        painter.drawText(avatar, Qt.AlignmentFlag.AlignCenter, "AM")
        painter.setPen(QColor("#20242C"))
        painter.setFont(system_font(13, QFont.Weight.DemiBold))
        name = QRectF(avatar.right() + 10, avatar.top(), right - avatar.right() - 10, 26)
        painter.drawText(name, Qt.AlignmentFlag.AlignVCenter, self.tr("Alex Morgan"))
        painter.setPen(QColor("#5B6573"))
        painter.setFont(system_font(12))
        painter.drawText(
            name,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
            self.tr("2 replies"),
        )
        painter.restore()

    def _paint_bud(self, painter):
        """A Bud with the work it just finished, the way it reports back in a channel."""
        from aedrova.desktop.bud_art import sprite

        w, h = self.width(), self.height()
        card = QRectF(w * 0.40, h * 0.38, min(w * 0.54, 340), 0)
        card.setHeight(card.width() * 0.66)
        path = self._float_card(painter, card, radius=16, lift=1.2)
        pad = card.width() * 0.07
        x, y = card.left() + pad, card.top() + pad
        painter.save()
        painter.setClipPath(path)
        painter.setPen(QColor("#20242C"))
        painter.setFont(system_font(15, QFont.Weight.DemiBold))
        painter.drawText(QRectF(x, y, card.width(), 22), self.tr("Navigator"))
        painter.setPen(QColor("#5B6573"))
        painter.setFont(system_font(12))
        painter.drawText(QRectF(x, y + 22, card.width() - pad * 2, 18), self.tr("in #product"))
        steps = (
            self.tr("Read the project"),
            self.tr("Changed 3 files"),
            self.tr("Checks passed"),
        )
        row = y + 54
        step = (card.bottom() - pad - 34 - row) / len(steps)
        for text in steps:
            tick = QRectF(x, row + 1, 16, 16)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#EDF3FF"))
            painter.drawEllipse(tick)
            mark = QPen(ACCENT, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            mark.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(mark)
            c = tick.center()
            painter.drawPolyline(
                QPolygonF([c + QPointF(-3.5, 0), c + QPointF(-1, 2.5), c + QPointF(3.5, -2.5)])
            )
            painter.setPen(QColor("#20242C"))
            painter.setFont(system_font(13))
            painter.drawText(QRectF(x + 26, row, card.width(), 18), text)
            row += step
        ready = QRectF(x, card.bottom() - pad - 26, 132, 26)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ACCENT)
        painter.drawRoundedRect(ready, 8, 8)
        painter.setPen(QColor("#FFFFFF"))
        painter.setFont(system_font(12, QFont.Weight.DemiBold))
        painter.drawText(ready, Qt.AlignmentFlag.AlignCenter, self.tr("Ready to review"))
        painter.restore()

        art = sprite("builder")
        if not art.isNull():
            side = min(w * 0.40, h * 0.40, 240)
            # Standing just in front of the card's corner, never over its words.
            target = QRectF(card.left() - side * 0.86, card.bottom() - side * 0.84, side, side)
            painter.save()
            shadow = QRectF(0, 0, side * 0.6, side * 0.1)
            shadow.moveCenter(QPointF(target.center().x(), target.bottom() - side * 0.07))
            glow = QRadialGradient(shadow.center(), shadow.width() / 2)
            glow.setColorAt(0, QColor(6, 26, 84, 70))
            glow.setColorAt(1, QColor(6, 26, 84, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            painter.drawEllipse(shadow)
            painter.drawPixmap(target, art, QRectF(art.rect()))
            painter.restore()


def _glyph(draw, color, size=16):
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(2 * size / 16, 2 * size / 16)
    pen = QPen(QColor(color), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    draw(painter)
    painter.end()
    return QIcon(pixmap)


def login_chevron(color):
    def draw(painter):
        painter.drawPolyline(QPolygonF([QPointF(6, 4), QPointF(10, 8), QPointF(6, 12)]))

    return _glyph(draw, color)


def apple_mark(color):
    """Apple's glyph in the colour its button style allows: black on white, white on black."""
    from PySide6.QtSvg import QSvgRenderer

    renderer = QSvgRenderer(str(ASSETS / "apple.svg"))
    image = QImage(48, 48, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(image.rect(), QColor(color))
    painter.end()
    return QIcon(QPixmap.fromImage(image))


class TrailingArrow(QWidget):
    """Draws a small arrow just after a centred button label; Qt's own icon placement can't."""

    GAP, SIZE = 8, 16

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.color = QColor("#FFFFFF")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        owner.installEventFilter(self)
        self.setGeometry(owner.rect())

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() == event.Type.Resize:
            self.setGeometry(watched.rect())
        return False

    def paintEvent(self, event):  # noqa: N802
        text = self.owner.text().replace("&&", "&")
        if not text:
            return
        width = self.owner.fontMetrics().horizontalAdvance(text)
        # The label is centred with extra right padding equal to the arrow and gap.
        x = (self.width() - (self.GAP + self.SIZE)) / 2 + width / 2 + self.GAP
        y = (self.height() - self.SIZE) / 2
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(self.color)
        if not self.owner.isEnabled():
            color.setAlpha(90)
        pen = QPen(color, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.translate(x, y)
        painter.drawLine(QPointF(3, 8), QPointF(13, 8))
        painter.drawPolyline(QPolygonF([QPointF(9, 4), QPointF(13, 8), QPointF(9, 12)]))
