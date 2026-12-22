"""After a Bud is created: it arcs into the conversation and introduces itself to everyone.

The introduction is fixed copy, never generated, so it costs nothing and cannot claim a
tool that is not connected. The server posts it once per Bud for everyone; if the
server cannot, the person who added the Bud still sees it introduce itself.
"""

import logging
import math
from datetime import UTC, datetime

from PySide6.QtCore import QAbstractAnimation, QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid

from aedrova.desktop import motion
from aedrova.desktop.bud_art import appearance, original_color, paint_bud
from aedrova.desktop.bud_intro_copy import SPECIALTIES, introduction_text
from aedrova.dots.roles import NAMES

log = logging.getLogger(__name__)


# The arrival is a rare, first-time moment, so it may take its time: lift, travel, land.
APPEAR = 240  # it lifts into view where setup left it
TRAVEL = 640  # an arc down to where its first message will be
LAND = 360  # a light settle and a ripple in its own color
LEAVE = 200  # then the message itself takes over
TOTAL = APPEAR + TRAVEL + LAND + LEAVE
QUIET = 420  # reduced motion: a fade in place, no travel
HOLD_LIMIT = 2500  # it waits at its spot this long at most for its message to arrive
START_SIZE = 112
# Where a message row draws its author (conversation.py): from the row's left and top.
AVATAR_LEFT, AVATAR_ROW_TOP, AVATAR_SIZE = 28, 14, 28
INTRO_ROW = 149 + 32  # an introduction message (141, wrapped to a fixed width), the space below it, and the date line above
ARC = 0.16  # how far the path lifts, as a share of the distance travelled


def arc_point(start, end, t):
    """A point on a gentle arc from start to end that lifts above the straight path."""
    middle = (start + end) / 2
    distance = math.hypot(end.x() - start.x(), end.y() - start.y())
    control = QPointF(middle.x(), middle.y() - distance * ARC)
    return start * (1 - t) ** 2 + control * (2 * (1 - t) * t) + end * t**2


def phase(elapsed, begin, length):
    return min(1.0, max(0.0, (elapsed - begin) / length))


class Glide(QWidget):
    """A see-through layer over the window that carries the Bud to its first message."""

    def __init__(self, window, row, start, end, *, reduced=False):
        super().__init__(window)
        self.setObjectName("BudHandoff")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setGeometry(window.rect())
        self.look = appearance(row)
        chosen = str(row.get("color", "") or "")
        custom = QColor(chosen).isValid() and chosen.upper() != "#4388F5"
        self.color = QColor(chosen if custom else original_color(row))
        self.reduced = reduced
        self.start, self.end = (end, end) if reduced else (start, end)
        self.elapsed = 0.0
        self.released = False
        self.out, self.across = motion.ease_out(), motion.ease_in_out()
        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.setDuration(QUIET if reduced else TOTAL)
        self.animation.valueChanged.connect(self.advance)
        self.animation.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        self.animation.start()
        QTimer.singleShot(HOLD_LIMIT, self, self.release)

    def advance(self, value):
        self.elapsed = float(value) * self.animation.duration()
        held = self.animation.duration() - (QUIET / 2 if self.reduced else LEAVE)
        if not self.released and self.elapsed >= held:
            # It stays where its message will be until that message is drawn under it.
            self.elapsed = held
            self.animation.pause()
        self.update()

    def release(self):
        """Its introduction is on screen (or will not come): hand over to the message."""
        self.released = True
        if self.animation.state() == QAbstractAnimation.State.Paused:
            self.animation.resume()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.reduced:
            half = QUIET / 2
            opacity = self.out.valueForProgress(phase(self.elapsed, 0, half)) * (
                1 - self.out.valueForProgress(phase(self.elapsed, half, half))
            )
            self.draw_bud(painter, self.end, AVATAR_SIZE, opacity)
            return
        ms = self.elapsed
        lift = self.out.valueForProgress(phase(ms, 0, APPEAR))
        move = self.across.valueForProgress(phase(ms, APPEAR, TRAVEL))
        land = phase(ms, APPEAR + TRAVEL, LAND)
        leave = self.out.valueForProgress(phase(ms, APPEAR + TRAVEL + LAND, LEAVE))
        point = arc_point(self.start, self.end, move)
        size = START_SIZE + (AVATAR_SIZE - START_SIZE) * move
        size *= 0.9 + 0.1 * lift  # it arrives from slightly smaller, never from nothing
        size *= 1 + 0.06 * math.sin(math.pi * land)  # a light settle, never a bounce
        opacity = lift * (1 - leave)
        if land > 0:
            self.draw_ripple(painter, self.out.valueForProgress(land))
        # A soft glow in its own color, strongest while it is large and close to you.
        glow = QColor(self.color)
        glow.setAlphaF(0.34 * opacity * (1 - 0.7 * move))
        clear = QColor(self.color)
        clear.setAlphaF(0.0)
        halo = QRadialGradient(point, size)
        halo.setColorAt(0.0, glow)
        halo.setColorAt(1.0, clear)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(point, size, size)
        # A ground shadow that tightens as it comes down to the conversation.
        shade = QColor(20, 24, 40)
        shade.setAlphaF(0.14 * opacity * (1 - 0.6 * move))
        under = QPointF(point.x(), point.y() + size * 0.5)
        shadow = QRadialGradient(under, size * 0.4)
        shadow.setColorAt(0.0, shade)
        shade.setAlphaF(0.0)
        shadow.setColorAt(1.0, shade)
        painter.setBrush(shadow)
        painter.drawEllipse(under, size * 0.4, size * 0.1)
        self.draw_bud(painter, point, size, opacity)

    def draw_ripple(self, painter, progress):
        ring = QColor(self.color)
        ring.setAlphaF(0.55 * (1 - progress))
        pen = QPen(ring, 2.0 * (1 - progress) + 0.75)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        radius = AVATAR_SIZE / 2 * (1 + 1.3 * progress)
        painter.drawEllipse(self.end, radius, radius)

    def draw_bud(self, painter, point, size, opacity):
        if opacity <= 0:
            return
        painter.setOpacity(opacity)
        paint_bud(
            painter,
            QRectF(point.x() - size / 2, point.y() - size / 2, size, size),
            {"appearance": self.look},
        )
        painter.setOpacity(1.0)


def extra_text_height(view, text):
    """How much taller than INTRO_ROW's two-line calibration the introduction wraps at this width."""
    from aedrova.desktop.conversation import TWO_LINES_HEIGHT
    from aedrova.desktop.state import Message

    delegate = view.itemDelegate()
    document = getattr(delegate, "document", None)
    if document is None:
        return 0
    message = Message("intro", "", "", "", text)
    return max(0, document(message, view.viewport().width() - 94).size().height() - TWO_LINES_HEIGHT)


def glide(window, row, text=""):
    view = getattr(window, "messages", None)
    if view is None or not window.isVisible():
        return None
    area = view.viewport()
    top_left = area.mapTo(window, area.rect().topLeft())
    rect = QRectF(top_left.x(), top_left.y(), area.width(), area.height())
    start = QPointF(rect.center())
    extra = extra_text_height(view, text) if text else 0
    end = QPointF(rect.left() + AVATAR_LEFT + AVATAR_SIZE / 2, landing_y(rect) - extra)
    return Glide(window, row, start, end, reduced=motion.reduced())


def landing_y(rect):
    """Where the introduction's author will be drawn.

    The conversation is anchored to the bottom, so the new message ends where the list ends
    now and everything above moves up to make room for it.
    """
    return rect.bottom() - INTRO_ROW + AVATAR_ROW_TOP + AVATAR_SIZE / 2


def connected_names(row):
    names = []
    for connection in row.get("connections", []):
        if connection.get("status") == "Connected":
            provider = connection.get("provider", "")
            name = NAMES.get(provider, provider.title())
            if name and name not in names:
                names.append(name)
    return names


def play_handoff(window, row, owner_first_name):
    controller = getattr(window, "connected", None)
    if controller is None or not getattr(controller, "active", False):
        return
    if not window.channel_id:
        window.switch_channel(window.workspace.channels[0].id)
    window.select_tab(0)
    workspace, channel = window.workspace_id, window.channel_id
    look = appearance(row)
    text = introduction_text(
        owner_first_name, row["name"], SPECIALTIES[look].label, connected_names(row)
    )
    avatar = {"appearance": look, "color": row.get("color", "")}
    arrival = glide(window, row, text)

    def arrived():
        if arrival is not None and isValid(arrival):
            arrival.release()

    service = controller.account.service

    def work():
        if not hasattr(service, "post_bud_introduction"):
            return None
        try:
            return service.post_bud_introduction(workspace, channel, row["id"], text, avatar)
        except Exception:  # the Bud exists either way; the introduction is a courtesy
            log.warning("Bud introduction could not be posted", exc_info=True)
            return None

    def done(reply):
        replies = controller.agent_replies.setdefault((workspace, channel), [])
        # Without the server's copy (not installed yet, or offline) it still speaks here,
        # for the person who added it; only the server's copy reaches everyone else.
        identifier = "agent-" + str(reply) if reply else "agent-intro-" + str(row["id"])
        if any(existing["id"] == identifier for existing in replies):
            arrived()
            return
        replies.append(
            {
                "id": identifier,
                "sender_id": "agent:" + row["name"],
                "agent_name": row["name"],
                "_bud_avatar": avatar,
                "body": text,
                "channel_id": channel,
                "parent_id": None,
                "created_at": datetime.now(UTC).isoformat(),
                "sequence": 0,
                "_reply_to": None,
            }
        )
        if window.workspace_id == workspace and window.channel_id == channel:
            controller.render_local_messages()
        arrived()

    controller.enqueue(("bud-intro", row["id"]), work, done)
