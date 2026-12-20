"""Small line icons and keyboard-accessible choices for the personal DM."""

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QPushButton

from aedrova.desktop.bud_conversation import blend
from aedrova.desktop.bud_modes import MODES


def symbol(p, key, color):
    """Draw on a 20 point square centered at the origin."""
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(color), 1.55, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    def line(x, y, u, v):
        p.drawLine(QPointF(x, y), QPointF(u, v))

    def circle(x, y, r):
        p.drawEllipse(QPointF(x, y), r, r)

    if key == "general":
        circle(0, 0, 6.8)
        line(-2, 2, 2, -2)
        line(-2, 2, -1, -1)
        line(2, -2, 1, 1)
    elif key == "acquisition":
        circle(-2, -3, 3)
        p.drawArc(QRectF(-8, 2, 12, 10), 0, 180 * 16)
        line(4, -1, 9, -1)
        line(6.5, -3.5, 6.5, 1.5)
    elif key == "research":
        circle(-1.5, -1.5, 5.8)
        line(3, 3, 7.5, 7.5)
    elif key == "designer":
        path = QPainterPath(QPointF(-7, 7))
        for x, y in ((-6, 3), (4, -7), (7, -4), (-3, 6), (-7, 7)):
            path.lineTo(x, y)
        p.drawPath(path)
        line(1, -4, 4, -1)
    elif key == "engineering":
        for direction in (-1, 1):
            line(5 * direction, -4, 9 * direction, 0)
            line(5 * direction, 4, 9 * direction, 0)
        line(2, -7, -2, 7)
    elif key == "product":
        for direction in (-1, 1):
            line(-8, -3, 0, -3 + 4 * direction)
            line(8, -3, 0, -3 + 4 * direction)
        for y in (0, 3):
            line(-8, y, 0, y + 4)
            line(8, y, 0, y + 4)
    else:
        line(-8, 5, -2, -1)
        line(-2, -1, 1, 2)
        line(1, 2, 8, -5)
        line(3, -5, 8, -5)
        line(8, -5, 8, 0)
    p.restore()


class Choice(QPushButton):
    def __init__(self, key, owner, index):
        super().__init__()
        self.key = key
        self.owner = owner
        self.dark = owner.dark
        self.spec = spec = MODES[key]
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(True)
        self.setChecked(key == owner.mode)
        self.setAutoDefault(False)
        self.setAccessibleName(spec.title + " · " + spec.summary)
        self.setFixedSize(302, 39)
        self.clicked.connect(lambda: owner.choose(key))
        self.index = index
        self.offset = 0.0
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(180)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(self.slide)

    def slide(self, value):
        self.offset = value
        self.update()

    def highlight(self):
        self.owner.hint.setText(self.spec.summary)
        if not self.owner.chat.host.reduced_motion:
            self.motion.stop()
            self.motion.setStartValue(-2.0)
            self.motion.setEndValue(0.0)
            self.motion.start()

    def enterEvent(self, event):
        self.highlight()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.owner.hint.setText(MODES[self.owner.mode].summary)
        super().leaveEvent(event)

    def focusInEvent(self, event):
        self.highlight()
        super().focusInEvent(event)

    def keyPressEvent(self, event):
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -1, Qt.Key_Down: 1}.get(event.key())
        if step:
            options = list(self.owner.options.values())
            options[(self.index + step) % len(options)].setFocus()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
            active = self.isChecked()
            hot = self.underMouse() or self.hasFocus()
            tint = self.spec.color
            ink = "#f3f3f4" if self.dark else "#25252a"
            accent = tint if self.dark else blend(tint, "#202035", 0.38)
            if active or hot:
                bg = self.parentWidget().fill
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(blend(bg, tint, 0.14) if active else blend(bg, ink, 0.06)))
                p.drawRoundedRect(QRectF(0, 0, 302, 39), 12, 12)
            p.save()
            p.translate(21 + self.offset, 19.5)
            symbol(p, self.spec.icon, accent)
            p.restore()
            font = p.font()
            font.setPixelSize(14)
            font.setWeight(QFont.DemiBold if active else QFont.Normal)
            p.setFont(font)
            p.setPen(QColor(ink))
            p.drawText(QRectF(43, 0, 220, 39), Qt.AlignLeft | Qt.AlignVCenter, self.spec.title)
            if active:
                p.setPen(QPen(QColor(accent), 1.8, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(274, 20, 278, 24)
                p.drawLine(278, 24, 286, 15)
