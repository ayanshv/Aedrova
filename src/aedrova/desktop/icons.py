"""One compact native outline icon family. No emoji or font-dependent UI symbols."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QComboBox

SYMBOLS = {
    "+": "plus",
    "＋": "plus",
    "⌄": "chevron",
    "•••": "more",
    "Aa": "format",
    "×": "close",
    "☷": "sidebar",
    "◐": "appearance",
    "@": "mention",
    "☺": "smile",
    "↗": "arrow",
    "↑": "send",
}


def icon(name, color):
    pixmap = QPixmap(40, 40)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(2, 2)
    p.setPen(
        QPen(
            QColor(color),
            1.5,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    p.setBrush(Qt.BrushStyle.NoBrush)
    if name == "spaces":
        for x in (4, 11):
            for y in (4, 11):
                p.drawRoundedRect(QRectF(x, y, 5, 5), 1, 1)
    elif name == "camera":
        p.drawRoundedRect(QRectF(2, 6, 16, 12), 2, 2)
        p.drawEllipse(QRectF(7, 9, 6, 6))
        p.drawLine(6, 6, 8, 3)
        p.drawLine(8, 3, 13, 3)
        p.drawLine(13, 3, 15, 6)
    elif name == "pin":
        path = QPainterPath()
        path.moveTo(7, 3)
        path.lineTo(14, 3)
        path.lineTo(13, 9)
        path.lineTo(16, 12)
        path.lineTo(5, 12)
        path.lineTo(8, 9)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(10, 12, 10, 18)
    elif name == "terminal":
        p.drawRoundedRect(QRectF(2.5, 4, 15, 12), 2, 2)
        p.drawLine(5, 8, 8, 10)
        p.drawLine(8, 10, 5, 12)
        p.drawLine(10, 12, 14, 12)
    elif name == "scan":
        # Four corner brackets around two lines of text: an attached document.
        for x, y, dx, dy in ((3, 3, 1, 1), (17, 3, -1, 1), (3, 17, 1, -1), (17, 17, -1, -1)):
            p.drawLine(x, y, x + 3.5 * dx, y)
            p.drawLine(x, y, x, y + 3.5 * dy)
        p.drawLine(7, 8.5, 13, 8.5)
        p.drawLine(7, 11.5, 11, 11.5)
    elif name == "file_changes":
        p.drawRoundedRect(QRectF(4, 2.5, 12, 15), 2, 2)
        p.drawLine(7, 7, 13, 7)
        p.drawLine(10, 5, 10, 9)
        p.drawLine(7, 13, 13, 13)
    elif name == "edit":
        path = QPainterPath()
        path.moveTo(4, 16)
        path.lineTo(4.6, 12.8)
        path.lineTo(12.6, 4.8)
        path.quadTo(14, 3.4, 15.4, 4.8)
        path.quadTo(16.6, 6, 15.2, 7.4)
        path.lineTo(7.2, 15.4)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(11.4, 6, 14, 8.6)
    elif name == "trash":
        p.drawLine(4, 6, 16, 6)
        p.drawLine(8, 6, 8.6, 3.6)
        p.drawLine(8.6, 3.6, 11.4, 3.6)
        p.drawLine(11.4, 3.6, 12, 6)
        path = QPainterPath()
        path.moveTo(5.6, 6)
        path.lineTo(6.6, 16)
        path.lineTo(13.4, 16)
        path.lineTo(14.4, 6)
        p.drawPath(path)
        p.drawLine(8.6, 9, 8.8, 13)
        p.drawLine(11.4, 9, 11.2, 13)
    elif name == "copy":
        p.drawRoundedRect(QRectF(7, 7, 10, 10), 2, 2)
        path = QPainterPath()
        path.moveTo(4, 13)
        path.quadTo(3, 13, 3, 11)
        path.lineTo(3, 5)
        path.quadTo(3, 3, 5, 3)
        path.lineTo(11, 3)
        path.quadTo(13, 3, 13, 4)
        p.drawPath(path)
    elif name in {"thumb_up", "thumb_down"}:
        if name == "thumb_down":
            p.translate(0, 20)
            p.scale(1, -1)
        p.drawRoundedRect(QRectF(2, 8, 4, 8), 1, 1)
        path = QPainterPath()
        path.moveTo(6, 9)
        path.lineTo(10, 3)
        path.quadTo(13, 2, 12, 6)
        path.lineTo(11, 8)
        path.lineTo(16, 8)
        path.quadTo(18, 8, 17, 11)
        path.lineTo(16, 15)
        path.quadTo(16, 16, 14, 16)
        path.lineTo(6, 16)
        p.drawPath(path)
    elif name == "meeting_notes":
        p.drawRoundedRect(QRectF(3, 2, 14, 16), 3, 3)
        p.drawLine(6, 6, 14, 6)
        for x, height in ((6, 2), (8, 5), (10, 7), (12, 4), (14, 2)):
            p.drawLine(x, 12 - height // 2, x, 12 + height // 2)
    elif name == "stop":
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(5, 5, 10, 10), 2, 2)
    elif name == "plus":
        p.drawLine(10, 4, 10, 16)
        p.drawLine(4, 10, 16, 10)
    elif name == "chevron":
        p.drawLine(5, 8, 10, 13)
        p.drawLine(10, 13, 15, 8)
    elif name == "microphone":
        p.drawRoundedRect(QRectF(7.5, 2.5, 5, 9), 2.5, 2.5)
        p.drawArc(QRectF(4.5, 6, 11, 8), 180 * 16, 180 * 16)
        p.drawLine(10, 14, 10, 17)
        p.drawLine(7, 17, 13, 17)
    elif name == "screen":
        p.drawRoundedRect(QRectF(2.5, 3.5, 15, 10), 2, 2)
        p.drawLine(7, 17, 13, 17)
        p.drawLine(10, 13.5, 10, 17)
    elif name == "chevron_right":
        p.drawLine(8, 5, 13, 10)
        p.drawLine(13, 10, 8, 15)
    elif name == "more_chat":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        for x in (4.5, 10, 15.5):
            p.drawEllipse(QRectF(x - 1.2, 8.8, 2.4, 2.4))
    elif name == "more":
        for x in (5, 10, 15):
            p.drawPoint(x, 10)
    elif name == "format":
        p.drawLine(4, 16, 9, 4)
        p.drawLine(9, 4, 14, 16)
        p.drawLine(6, 12, 12, 12)
        p.drawLine(15, 9, 18, 9)
        p.drawLine(16, 9, 16, 16)
    elif name == "chevron_left":
        p.drawLine(12, 5, 7, 10)
        p.drawLine(7, 10, 12, 15)
    elif name == "chevron_right":
        p.drawLine(8, 5, 13, 10)
        p.drawLine(13, 10, 8, 15)
    elif name == "download":
        p.drawLine(10, 3, 10, 12)
        p.drawLine(6, 8.5, 10, 12.5)
        p.drawLine(14, 8.5, 10, 12.5)
        p.drawLine(4, 16.5, 16, 16.5)
    elif name == "close":
        p.drawLine(5, 5, 15, 15)
        p.drawLine(15, 5, 5, 15)
    elif name == "sidebar":
        p.drawRoundedRect(QRectF(3, 4, 14, 12), 2, 2)
        p.drawLine(8, 4, 8, 16)
    elif name == "appearance":
        p.drawEllipse(QRectF(3, 3, 14, 14))
        path = QPainterPath()
        path.moveTo(10, 3)
        path.arcTo(3, 3, 14, 14, 90, 180)
        path.closeSubpath()
        p.fillPath(path, QColor(color))
    elif name == "bell":
        path = QPainterPath()
        path.moveTo(4, 14)
        path.lineTo(16, 14)
        path.cubicTo(14.6, 12.6, 14.6, 11.4, 14.6, 9)
        path.cubicTo(14.6, 6, 12.6, 4, 10, 4)
        path.cubicTo(7.4, 4, 5.4, 6, 5.4, 9)
        path.cubicTo(5.4, 11.4, 5.4, 12.6, 4, 14)
        path.closeSubpath()
        p.drawPath(path)
        p.drawArc(QRectF(8, 14.5, 4, 3), 180 * 16, 180 * 16)
    elif name == "search":
        p.drawEllipse(QRectF(3, 3, 10, 10))
        p.drawLine(12, 12, 17, 17)
    elif name == "mention":
        p.drawEllipse(QRectF(7, 7, 6, 6))
        p.drawArc(QRectF(3, 3, 14, 14), 45 * 16, 290 * 16)
        p.drawLine(13, 7, 13, 12)
        p.drawArc(QRectF(13, 9, 4, 5), 180 * 16, 180 * 16)
    elif name == "smile":
        p.drawEllipse(QRectF(3, 3, 14, 14))
        p.drawPoint(7, 8)
        p.drawPoint(13, 8)
        p.drawArc(QRectF(6, 7, 8, 7), 205 * 16, 130 * 16)
    elif name == "send":
        p.drawLine(10, 16, 10, 4)
        p.drawLine(4, 10, 10, 4)
        p.drawLine(16, 10, 10, 4)
    elif name == "waveform":
        # The voice mark: four heavy rounded bars, short, tall, middling, short.
        pen = p.pen()
        pen.setWidthF(2.3)
        p.setPen(pen)
        for x, half in ((3.7, 2.2), (7.9, 6.6), (12.1, 4.4), (16.3, 1.8)):
            p.drawLine(QPointF(x, 10 - half), QPointF(x, 10 + half))
    elif name == "arrow":
        path = QPainterPath()
        path.moveTo(5, 14)
        path.lineTo(15, 4)
        path.moveTo(6, 4)
        path.lineTo(15, 4)
        path.lineTo(15, 13)
        p.drawPath(path)
    elif name == "refresh":
        p.drawArc(QRectF(4, 4, 12, 12), 35 * 16, 300 * 16)
        p.drawLine(16, 3, 16, 8)
        p.drawLine(12, 8, 16, 8)
    elif name == "globe":
        p.drawEllipse(QRectF(3.5, 3.5, 13, 13))
        p.drawEllipse(QRectF(7.5, 3.5, 5, 13))
        p.drawLine(3.5, 10, 16.5, 10)
    elif name == "back":
        p.drawLine(16, 10, 4, 10)
        p.drawLine(9, 5, 4, 10)
        p.drawLine(9, 15, 4, 10)
    elif name == "logout":
        p.drawLine(9, 3, 3, 3)
        p.drawLine(3, 3, 3, 17)
        p.drawLine(3, 17, 9, 17)
        p.drawLine(8, 10, 18, 10)
        p.drawLine(14, 6, 18, 10)
        p.drawLine(14, 14, 18, 10)
    elif name == "folder":
        path = QPainterPath()
        path.moveTo(2, 6)
        path.lineTo(2, 16)
        path.quadTo(2, 17, 3, 17)
        path.lineTo(17, 17)
        path.quadTo(18, 17, 18, 16)
        path.lineTo(18, 6)
        path.lineTo(10, 6)
        path.lineTo(8, 3)
        path.lineTo(3, 3)
        path.quadTo(2, 3, 2, 4)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "permission_ask":
        path = QPainterPath()
        path.moveTo(6, 15)
        path.lineTo(3, 17)
        path.lineTo(3, 6)
        path.quadTo(3, 3, 6, 3)
        path.lineTo(14, 3)
        path.quadTo(17, 3, 17, 6)
        path.lineTo(17, 12)
        path.quadTo(17, 15, 14, 15)
        path.closeSubpath()
        p.drawPath(path)
        question = QPainterPath()
        question.moveTo(8, 7)
        question.cubicTo(8, 4, 13, 5, 12, 8)
        question.quadTo(10, 9, 10, 10)
        p.drawPath(question)
        p.drawPoint(10, 12)
    elif name == "permission_auto":
        path = QPainterPath()
        path.moveTo(10, 2)
        path.lineTo(17, 5)
        path.lineTo(16, 11)
        path.quadTo(15, 15, 10, 18)
        path.quadTo(5, 15, 4, 11)
        path.lineTo(3, 5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(7, 10, 9, 12)
        p.drawLine(9, 12, 13, 8)
    elif name == "permission_full":
        p.drawRoundedRect(QRectF(4, 9, 12, 9), 2, 2)
        shackle = QPainterPath()
        shackle.moveTo(8, 9)
        shackle.lineTo(8, 6)
        shackle.cubicTo(8, 1, 16, 1, 16, 6)
        p.drawPath(shackle)
        p.drawLine(10, 12, 10, 15)
    elif name == "check":
        p.drawLine(4, 10, 8, 14)
        p.drawLine(8, 14, 16, 5)
    elif name == "link":
        p.drawRoundedRect(QRectF(2, 7, 9, 6), 3, 3)
        p.drawRoundedRect(QRectF(9, 7, 9, 6), 3, 3)
    elif name == "enter":
        p.drawLine(3, 10, 17, 10)
        p.drawLine(12, 5, 17, 10)
        p.drawLine(12, 15, 17, 10)
    elif name == "people":
        p.drawEllipse(QRectF(3, 3, 6, 6))
        p.drawEllipse(QRectF(12, 5, 4, 4))
        p.drawArc(QRectF(1, 10, 10, 12), 0, 180 * 16)
        p.drawArc(QRectF(11, 11, 8, 10), 0, 180 * 16)
    elif name == "home":
        p.drawLine(3, 10, 10, 3)
        p.drawLine(10, 3, 17, 10)
        p.drawRoundedRect(QRectF(5, 10, 10, 7), 1, 1)
    elif name == "invite":
        p.drawEllipse(QRectF(4, 3, 6, 6))
        p.drawArc(QRectF(2, 10, 10, 12), 0, 180 * 16)
        p.drawLine(15, 8, 15, 14)
        p.drawLine(12, 11, 18, 11)
    elif name == "settings":
        for y, x in ((5, 7), (10, 13), (15, 8)):
            p.drawLine(3, y, x - 2, y)
            p.drawLine(x + 2, y, 17, y)
            p.drawEllipse(QRectF(x - 2, y - 2, 4, 4))
    elif name in {"archive", "restore"}:
        p.drawRoundedRect(QRectF(3, 4, 14, 4), 1, 1)
        path = QPainterPath()
        path.moveTo(4, 8)
        path.lineTo(4, 17)
        path.lineTo(16, 17)
        path.lineTo(16, 8)
        p.drawPath(path)
        if name == "archive":
            p.drawLine(8, 11, 12, 11)
        else:
            p.drawLine(10, 15, 10, 10)
            p.drawLine(7, 13, 10, 10)
            p.drawLine(13, 13, 10, 10)
    elif name == "work":
        p.drawRoundedRect(QRectF(3, 6, 14, 11), 2, 2)
        p.drawRoundedRect(QRectF(7, 3, 6, 4), 1, 1)
        p.drawLine(3, 10, 17, 10)
    elif name == "context":
        p.drawRoundedRect(QRectF(4, 3, 12, 14), 2, 2)
        for y in (7, 10, 13):
            p.drawLine(7, y, 13, y)
    elif name == "saved":
        path = QPainterPath()
        path.moveTo(5, 3)
        path.lineTo(15, 3)
        path.lineTo(15, 17)
        path.lineTo(10, 13)
        path.lineTo(5, 17)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "activity":
        p.drawRoundedRect(QRectF(3, 4, 14, 12), 2, 2)
        p.drawLine(3, 11, 7, 11)
        p.drawLine(7, 11, 10, 14)
        p.drawLine(10, 14, 13, 11)
        p.drawLine(13, 11, 17, 11)
    p.end()
    return QIcon(pixmap)


def assign(button, name):
    button.setProperty("iconName", name)
    button.setIconSize(QSize(18, 18))
    button.setIcon(icon(name, button.palette().windowText().color().name()))
    if not button.toolTip():
        button.setToolTip(
            button.accessibleName() or button.text() or name.replace("_", " ").title()
        )


def refresh(root, theme):
    for button in root.findChildren(QAbstractButton):
        name = button.property("iconName")
        if name:
            color = theme.primary_text if button.property("role") == "primary" else theme.secondary
            button.setIcon(icon(name, color))

    for control in root.findChildren(QComboBox):
        for index, name in enumerate(control.property("itemIconNames") or []):
            if index < control.count():
                from aedrova.desktop.theme import permission_warning

                color = (
                    permission_warning(theme)[0] if name == "permission_full" else theme.secondary
                )
                control.setItemIcon(index, icon(name, color))
                if name == "permission_full":
                    control.setItemData(index, QColor(color), Qt.ItemDataRole.ForegroundRole)
