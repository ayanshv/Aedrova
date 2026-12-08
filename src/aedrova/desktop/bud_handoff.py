"""After a Bud is created: it glides into the conversation and introduces itself to everyone.

The introduction is fixed copy, never generated, so it costs nothing and cannot claim a
tool that is not connected. The server posts it once per Bud; if the server does not
have that function yet, nothing extra appears and nothing complains.
"""

import logging
from datetime import UTC, datetime

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from aedrova.desktop import motion
from aedrova.desktop.bud_art import appearance, paint_bud
from aedrova.desktop.bud_intro_copy import SPECIALTIES, introduction_text
from aedrova.dots.roles import NAMES

log = logging.getLogger(__name__)


class Glide(QWidget):
    """A see-through layer over the window that carries the Bud to its first message."""

    def __init__(self, window, look, start, end):
        super().__init__(window)
        self.setObjectName("BudHandoff")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setGeometry(window.rect())
        self.look, self.start, self.end = look, start, end
        self.progress, self.fade = 0.0, 1.0
        self.move_animation = QVariantAnimation(self)
        self.move_animation.setStartValue(0.0)
        self.move_animation.setEndValue(1.0)
        self.move_animation.setDuration(600)
        self.move_animation.setEasingCurve(motion.ease_in_out())
        self.move_animation.valueChanged.connect(self.moved)
        self.fade_animation = QVariantAnimation(self)
        self.fade_animation.setStartValue(1.0)
        self.fade_animation.setEndValue(0.0)
        self.fade_animation.setDuration(150)
        self.fade_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fade_animation.valueChanged.connect(self.faded)
        self.fade_animation.finished.connect(self.deleteLater)
        self.move_animation.finished.connect(self.fade_animation.start)
        self.show()
        self.raise_()
        self.move_animation.start()

    def moved(self, value):
        self.progress = float(value)
        self.update()

    def faded(self, value):
        self.fade = float(value)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        t = self.progress
        x = self.start.x() + (self.end.x() - self.start.x()) * t
        y = self.start.y() + (self.end.y() - self.start.y()) * t
        size = 120 + (34 - 120) * t
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(self.fade)
        paint_bud(
            painter, QRectF(x - size / 2, y - size / 2, size, size), {"appearance": self.look}
        )


def glide(window, look):
    view = getattr(window, "messages", None)
    if view is None or motion.reduced() or not window.isVisible():
        return None
    area = view.viewport()
    top_left = area.mapTo(window, area.rect().topLeft())
    rect = QRectF(top_left.x(), top_left.y(), area.width(), area.height())
    start = QPointF(rect.center())
    end = QPointF(rect.left() + 34, rect.bottom() - 40)
    return Glide(window, look, start, end)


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
    glide(window, look)
    service = controller.account.service
    if not hasattr(service, "post_bud_introduction"):
        return

    def work():
        try:
            return service.post_bud_introduction(workspace, channel, row["id"], text, avatar)
        except Exception:  # the Bud exists either way; the introduction is a courtesy
            log.warning("Bud introduction could not be posted", exc_info=True)
            return None

    def done(reply):
        if not reply:
            return
        replies = controller.agent_replies.setdefault((workspace, channel), [])
        identifier = "agent-" + str(reply)
        if any(existing["id"] == identifier for existing in replies):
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

    controller.enqueue(("bud-intro", row["id"]), work, done)
