"""The painted stage for creating a Bud: the same six characters glide between screens.

Everything here is decoration on top of real controls, so it never takes focus from
them except to let a person pick a Bud with the mouse or the arrow keys. Motion follows
the app's curves and stops entirely when the stage is hidden or Reduce Motion is on.
"""

import math

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from aedrova.desktop import motion
from aedrova.desktop.bud_art import paint_bud
from aedrova.desktop.bud_intro_copy import ORDER, SPECIALTIES

GLIDE_MS = 600
GLOW_IN_MS, GLOW_GROW_MS, GLOW_OUT_MS = 1100, 1500, 350
GLOW_SIZE = (620.0, 480.0)
CONNECTED = "#3FB27F"


def ease_out(t):
    return motion.EASE.valueForProgress(t)


def ease_in_out(t):
    return _IN_OUT.valueForProgress(t)


_IN_OUT = motion.ease_in_out()


class Tween:
    """One number moving from where it is now to a target, on the stage's clock."""

    def __init__(self, value=0.0):
        self.start = self.end = float(value)
        self.begin, self.duration, self.curve = 0.0, 0.0, ease_out

    def to(self, end, now, duration, *, delay=0.0, curve=ease_out, animate=True):
        current = self.value(now)
        self.start, self.end = (current, float(end)) if animate else (float(end), float(end))
        self.begin, self.duration, self.curve = now + delay, duration if animate else 0.0, curve

    def jump(self, value):
        self.start = self.end = float(value)
        self.duration = 0.0

    def value(self, now):
        if self.duration <= 0 or now >= self.begin + self.duration:
            return self.end
        if now <= self.begin:
            return self.start
        t = (now - self.begin) / self.duration
        return self.start + (self.end - self.start) * self.curve(t)

    def moving(self, now):
        return self.duration > 0 and now < self.begin + self.duration


class Item:
    def __init__(self, **values):
        self.tweens = {name: Tween(value) for name, value in values.items()}

    def __getitem__(self, name):
        return self.tweens[name]


class BudStage(QWidget):
    picked = Signal(str)
    relaid = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Buds")
        self.scene, self.chosen, self.speaker, self.speech = "hidden", "builder", "builder", ""
        self.clock = QElapsedTimer()
        self.clock.start()
        self.frame = QTimer(self)
        self.frame.setInterval(16)
        self.frame.timeout.connect(self.tick)
        self.buds = {key: Item(x=0, y=0, size=84, opacity=0, hop=0) for key in ORDER}
        self.glows = {key: Item(opacity=0, scale=0.82) for key in ORDER}
        self.group = Item(opacity=0, x=0, y=0)
        self.tools, self.tool_states, self.tool_order = {}, {}, []
        self.blinks = {key: 1200 + index * 430 for index, key in enumerate(ORDER)}
        self.shown_once = False
        self.area = None  # where the scene is laid out; the whole widget unless set

    def layout_rect(self):
        return QRectF(self.area) if self.area is not None else QRectF(self.rect())

    def set_area(self, area):
        """Lay the scene out inside part of the widget, so glows can spill past it.

        Scrolling moves the area and a new screen can change its height. Neither may stop a
        Bud mid-glide: the motion in flight is carried along, and only a new width relays
        the scene from scratch.
        """
        old = self.layout_rect() if self.area is not None else None
        self.area = QRectF(area)
        if self.scene == "hidden":
            return
        if old is None:
            self.layout_scene(animate=False)
            self.set_tools(self.tool_order, animate=False, keep_states=True)
            return
        dx, dy = self.area.left() - old.left(), self.area.top() - old.top()
        if dx or dy:
            for item in (*self.buds.values(), *self.tools.values()):
                for name, delta in (("x", dx), ("y", dy)):
                    item[name].start += delta
                    item[name].end += delta
        if old.size() != self.area.size():
            # A new screen height, or a scrollbar coming or going: send everything to its new
            # spot without cutting short any glide in flight.
            now = self.now()
            moves = [
                (self.buds[key], (("x", point.x()), ("y", point.y()), ("size", size)))
                for key, (point, size, _opacity) in self.scene_targets().items()
            ]
            connected = [self.tool_states.get(key) == "connected" for key in self.tool_order]
            moves += [
                (self.tools[key], (("x", target.x()), ("y", target.y())))
                for index, key in enumerate(self.tool_order)
                if key in self.tools
                for target in (self.tool_layout(index, len(self.tool_order), connected[index]),)
            ]
            for item, values in moves:
                for name, value in values:
                    tween = item[name]
                    if abs(tween.end - value) < 0.5:
                        continue
                    if tween.moving(now):
                        left = tween.begin + tween.duration - now
                        tween.to(value, now, max(1.0, left), curve=tween.curve)
                    else:
                        tween.jump(value)
        self.relaid.emit()
        self.update()

    # ---- time -------------------------------------------------------------------------

    def now(self):
        return float(self.clock.elapsed())

    def still(self):
        return motion.reduced()

    def ambient(self):
        return self.isVisible() and not self.still() and self.scene != "hidden"

    def wake(self):
        if self.ambient():
            self.frame.start()
        else:
            self.frame.stop()
        self.update()

    def tick(self):
        if not self.ambient():
            self.frame.stop()
        now = self.now()
        for key, due in list(self.blinks.items()):
            if now > due + 140:
                self.blinks[key] = now + 3200 + (hash((key, int(now))) % 2600)
        self.update()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.wake()

    def hideEvent(self, event):  # noqa: N802
        self.frame.stop()
        super().hideEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.scene != "hidden":
            self.layout_scene(animate=False)
            self.set_tools(self.tool_order, animate=False, keep_states=True)

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        self.update()

    # ---- scenes -----------------------------------------------------------------------

    def set_scene(self, scene, chosen, *, animate=True):
        self.scene, self.chosen = scene, chosen
        self.speaker = "builder" if scene == "meet" else chosen
        animate = animate and not self.still() and self.isVisible()
        self.layout_scene(animate=animate, entry=scene == "meet" and not self.shown_once)
        if scene == "meet":
            self.shown_once = True
        if scene != "connect":
            self.set_tools([], animate=animate)
        self.wake()

    def scene_targets(self):
        area = self.layout_rect()
        width, height = area.width(), area.height()
        cx = area.left() + width / 2
        top = area.top()
        targets = {}
        if self.scene == "meet":
            gap = min(96.0, (width - 120) / 6)
            cy = top + min(200.0, height * 0.3)
            for k, key in enumerate(ORDER):
                off = k - 2.5
                targets[key] = (QPointF(cx + off * gap, cy + off * off * 5), 84.0, 1.0)
        elif self.scene == "pick":
            gap = min(104.0, (width - 100) / 6)
            cy = top + min(180.0, height * 0.27)
            for k, key in enumerate(ORDER):
                on = key == self.chosen
                point = QPointF(cx + (k - 2.5) * gap, cy - 10 if on else cy)
                targets[key] = (point, 92.0 if on else 70.0, 1.0 if on else 0.72)
        elif self.scene in ("connect", "name"):
            cy = top + (
                min(150.0, height * 0.22) if self.scene == "connect" else min(190.0, height * 0.28)
            )
            size = 96.0 if self.scene == "connect" else 120.0
            for key in ORDER:
                on = key == self.chosen
                targets[key] = (QPointF(cx, cy), size if on else 40.0, 1.0 if on else 0.0)
        else:
            for key in ORDER:
                item = self.buds[key]
                point = QPointF(item["x"].end, item["y"].end)
                targets[key] = (point, item["size"].end, 0.0)
        return targets

    def layout_scene(self, *, animate, entry=False):
        now = self.now()
        targets = self.scene_targets()
        for key in ORDER:
            point, size, opacity = targets[key]
            item = self.buds[key]
            if entry and animate:
                item["x"].jump(point.x())
                item["y"].jump(point.y() + 26)
                item["size"].jump(80)
                item["opacity"].jump(0)
                delay = 120 + ORDER.index(key) * 70
                for name, value in (("y", point.y()), ("size", size), ("opacity", opacity)):
                    item[name].to(value, now, GLIDE_MS, delay=delay, curve=ease_out)
                continue
            for name, value in (("x", point.x()), ("y", point.y()), ("size", size)):
                item[name].to(value, now, GLIDE_MS, curve=ease_in_out, animate=animate)
            item["opacity"].to(opacity, now, 450, curve=ease_out, animate=animate)
        for key in ORDER:
            glow = self.glows[key]
            lit = self.scene == "pick" and key == self.chosen
            if lit and glow["opacity"].end == 0:
                glow["scale"].jump(0.82)
            glow["opacity"].to(
                1.0 if lit else 0.0, now, GLOW_IN_MS if lit else GLOW_OUT_MS, animate=animate
            )
            glow["scale"].to(
                1.0 if lit else 0.82, now, GLOW_GROW_MS if lit else 500, animate=animate
            )
        group_on = self.scene in ("meet", "connect", "name")
        anchor = targets[self.chosen if self.scene != "meet" else "builder"][0]
        group_x = self.layout_rect().center().x() if self.scene == "meet" else anchor.x()
        self.group["x"].to(group_x, now, 700, curve=ease_in_out, animate=animate)
        self.group["y"].to(anchor.y(), now, 700, curve=ease_in_out, animate=animate)
        self.group["opacity"].to(1.0 if group_on else 0.0, now, 600, animate=animate)
        self.relaid.emit()

    def targets(self):
        return {
            key: (QPointF(item["x"].end, item["y"].end), item["size"].end, item["opacity"].end)
            for key, item in self.buds.items()
        }

    def glow_level(self, key):
        return self.glows[key]["opacity"].value(self.now())

    def glow_center(self, key):
        area = self.layout_rect()
        gap = min(104.0, (area.width() - 100) / 6)
        cy = area.top() + min(180.0, area.height() * 0.27)
        return QPointF(area.center().x() + (ORDER.index(key) - 2.5) * gap, cy + 20)

    # ---- speech -----------------------------------------------------------------------

    def say(self, text):
        self.speech = text
        self.update()

    def bubble_rect(self):
        if not self.speech or self.scene == "hidden":
            return QRectF()
        point, size, _ = self.targets()[self.speaker]
        metrics = self.fontMetrics()
        width = metrics.horizontalAdvance(self.speech) + 26
        height = metrics.height() + 14
        return QRectF(point.x() - 18, point.y() - size / 2 - height - 12, width, height)

    # ---- tools ------------------------------------------------------------------------

    def tool_layout(self, index, count, connected):
        point, _, _ = self.targets()[self.chosen]
        angles = {1: (-90.0,), 2: (-155.0, -25.0), 3: (-160.0, -20.0, 35.0)}.get(
            count, (-160.0, -20.0, 35.0)
        )
        angle = math.radians(angles[index % len(angles)])
        radius = (74.0 if index == 2 else 92.0) * (0.84 if connected else 1.0)
        return QPointF(
            point.x() + math.cos(angle) * radius, point.y() + math.sin(angle) * radius * 0.72
        )

    def set_tools(self, keys, *, animate=True, keep_states=False):
        now = self.now()
        animate = animate and not self.still() and self.isVisible()
        if not keep_states:
            self.tool_states = {key: self.tool_states.get(key, "ready") for key in keys}
        centre = self.targets()[self.chosen][0]
        for key in list(self.tools):
            if key not in keys:
                del self.tools[key]
        for index, key in enumerate(keys):
            connected = self.tool_states.get(key) == "connected"
            target = self.tool_layout(index, len(keys), connected)
            item = self.tools.get(key)
            if item is None:
                item = self.tools[key] = Item(
                    x=centre.x(), y=centre.y(), scale=0.6, opacity=0, badge=1 if connected else 0
                )
            delay = 260 + index * 80 if animate else 0
            item["x"].to(target.x(), now, 600, delay=delay, animate=animate)
            item["y"].to(target.y(), now, 600, delay=delay, animate=animate)
            item["scale"].to(1.0, now, 600, delay=delay, animate=animate)
            item["opacity"].to(1.0, now, 350, delay=delay, animate=animate)
        self.tool_order = list(keys)
        self.wake()

    def set_tool_state(self, key, state, *, animate=True):
        if key not in self.tools:
            return
        animate = animate and not self.still() and self.isVisible()
        self.tool_states[key] = state
        now = self.now()
        item = self.tools[key]
        index = self.tool_order.index(key)
        target = self.tool_layout(index, len(self.tool_order), state == "connected")
        item["x"].to(target.x(), now, 400, animate=animate)
        item["y"].to(target.y(), now, 400, animate=animate)
        item["badge"].to(1.0 if state == "connected" else 0.0, now, 350, animate=animate)
        item["opacity"].to(0.45 if state == "unavailable" else 1.0, now, 250, animate=animate)
        if state == "connected":
            self.hop()
        self.wake()

    def tool_state(self, key):
        return self.tool_states.get(key)

    def tool_center(self, key):
        item = self.tools[key]
        return QPointF(item["x"].end, item["y"].end)

    def hop(self):
        if self.still():
            return
        self.buds[self.chosen]["hop"].jump(0)
        self.buds[self.chosen]["hop"].begin = self.now()
        self.buds[self.chosen]["hop"].duration = 520
        self.wake()

    # ---- input ------------------------------------------------------------------------

    def bud_at(self, position):
        for key, (point, size, opacity) in self.targets().items():
            if opacity > 0 and (point - QPointF(position)).manhattanLength() < size * 0.6:
                return key
        return None

    def mousePressEvent(self, event):  # noqa: N802
        if self.scene == "pick":
            key = self.bud_at(event.position())
            if key:
                self.picked.emit(key)
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        over = self.scene == "pick" and self.bud_at(event.position()) is not None
        self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if self.scene == "pick" and event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = -1 if event.key() == Qt.Key.Key_Left else 1
            index = max(0, min(len(ORDER) - 1, ORDER.index(self.chosen) + step))
            self.picked.emit(ORDER[index])
            return
        super().keyPressEvent(event)

    # ---- painting ---------------------------------------------------------------------

    def dark(self):
        return self.palette().window().color().lightness() < 128

    def paintEvent(self, event):  # noqa: N802
        now = self.now()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = self.dark()
        self.paint_glows(painter, now, dark)
        self.paint_tools(painter, now, dark, behind=True)
        for key in ORDER:
            self.paint_bud(painter, key, now)
        self.paint_tools(painter, now, dark, behind=False)
        self.paint_bubble(painter, dark)

    def glow(self, painter, centre, color, opacity, scale):
        if opacity <= 0.001:
            return
        width, height = GLOW_SIZE[0] * scale, GLOW_SIZE[1] * scale
        gradient = QRadialGradient(centre, width / 2)
        tint = QColor(color)
        for stop, alpha in ((0.0, 1.0), (0.35, 0.55), (0.7, 0.12), (1.0, 0.0)):
            shade = QColor(tint)
            shade.setAlphaF(alpha * opacity)
            gradient.setColorAt(stop, shade)
        painter.save()
        painter.translate(centre)
        painter.scale(1.0, height / width)
        painter.translate(-centre)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(centre, width / 2, width / 2)
        painter.restore()

    def paint_glows(self, painter, now, dark):
        strength = 0.55 if dark else 0.38
        group = self.group["opacity"].value(now)
        colour = SPECIALTIES["builder" if self.scene == "meet" else self.chosen].glow
        self.glow(
            painter,
            QPointF(self.group["x"].value(now), self.group["y"].value(now)),
            colour,
            group * strength * 0.75,
            0.7,
        )
        for key in ORDER:
            item = self.glows[key]
            self.glow(
                painter,
                self.glow_center(key),
                SPECIALTIES[key].glow,
                item["opacity"].value(now) * strength,
                item["scale"].value(now),
            )

    def paint_bud(self, painter, key, now):
        item = self.buds[key]
        opacity = item["opacity"].value(now)
        if opacity <= 0.01:
            return
        size = item["size"].value(now)
        x, y = item["x"].value(now), item["y"].value(now)
        if not self.still():
            y += math.sin(now / 3400 * 2 * math.pi + ORDER.index(key) * 0.57 * 2) * 5 * (size / 84)
            hop = item["hop"]
            if hop.duration and now < hop.begin + hop.duration:
                t = (now - hop.begin) / hop.duration
                y -= math.sin(t * math.pi) * 9 * (1 - t * 0.4)
        blink = not self.still() and self.blinks[key] <= now <= self.blinks[key] + 140
        painter.save()
        painter.setOpacity(opacity)
        paint_bud(
            painter,
            QRectF(x - size / 2, y - size / 2, size, size),
            {"appearance": key, "color": getattr(self, "tint", None) or ""}
            if key == self.chosen
            else {"appearance": key},
            blink=blink,
        )
        if self.scene == "pick":
            font = QFont(self.font())
            font.setPixelSize(13 if key == self.chosen else 12)
            font.setWeight(QFont.Weight.DemiBold if key == self.chosen else QFont.Weight.Medium)
            painter.setFont(font)
            pen = self.palette().windowText().color()
            if key != self.chosen:
                pen = self.palette().placeholderText().color()
            painter.setPen(pen)
            painter.drawText(
                QRectF(x - 60, y + size / 2 + 6, 120, 20),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                SPECIALTIES[key].label,
            )
        painter.restore()

    def paint_tools(self, painter, now, dark, *, behind):
        from aedrova.desktop.connector_icons import connector_pixmap

        bud_y = self.buds[self.chosen]["y"].value(now)
        for index, key in enumerate(self.tool_order):
            item = self.tools.get(key)
            if item is None:
                continue
            y = item["y"].value(now)
            if (y > bud_y) == behind:
                continue
            opacity, scale = item["opacity"].value(now), item["scale"].value(now)
            if opacity <= 0.01:
                continue
            x = item["x"].value(now)
            if not self.still():
                y += math.sin(now / 3000 * 2 * math.pi + index * 1.7) * 3
            side = 38 * scale
            tile = QRectF(x - side / 2, y - side / 2, side, side)
            painter.save()
            painter.setOpacity(opacity)
            painter.setPen(QPen(QColor("#303030" if dark else "#E4E7EC"), 1))
            painter.setBrush(QColor("#222222" if dark else "#FFFFFF"))
            painter.drawRoundedRect(tile, 11 * scale, 11 * scale)
            icon = connector_pixmap(key, 48)
            if not icon.isNull():
                painter.drawPixmap(
                    QRectF(x - 13 * scale, y - 13 * scale, 26 * scale, 26 * scale),
                    icon,
                    QRectF(icon.rect()),
                )
            if self.tool_states.get(key) == "busy" and not self.still():
                pulse = (now % 1100) / 1100
                ring = QColor(self.palette().link().color())
                ring.setAlphaF(0.9 * (1 - pulse))
                painter.setPen(QPen(ring, 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                grow = side / 2 + 5 + pulse * 6
                painter.drawRoundedRect(QRectF(x - grow, y - grow, grow * 2, grow * 2), 15, 15)
            badge = item["badge"].value(now)
            if badge > 0.01:
                radius = 8.5 * (0.6 + 0.4 * badge)
                centre = QPointF(tile.right() - 2, tile.bottom() - 2)
                painter.setOpacity(opacity * badge)
                painter.setPen(QPen(self.palette().window().color(), 2))
                painter.setBrush(QColor(CONNECTED))
                painter.drawEllipse(centre, radius, radius)
                tick = QPainterPath(QPointF(centre.x() - 3.5, centre.y()))
                tick.lineTo(centre.x() - 1, centre.y() + 2.5)
                tick.lineTo(centre.x() + 3.8, centre.y() - 2.8)
                painter.setPen(
                    QPen(QColor("#FFFFFF"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                )
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(tick)
            painter.restore()

    def paint_bubble(self, painter, dark):
        rect = self.bubble_rect()
        if rect.isNull():
            return
        painter.save()
        painter.setPen(QPen(QColor("#3A3A3C" if dark else "#E4E7EC"), 1))
        painter.setBrush(QColor("#2C2C2E" if dark else "#FFFFFF"))
        painter.drawRoundedRect(rect, 14, 14)
        painter.drawEllipse(QPointF(rect.left() + 22, rect.bottom() + 6), 4, 4)
        painter.setPen(self.palette().windowText().color())
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.speech)
        painter.restore()
