"""The in-app notification center: a bell with an unread count and a calm, grouped feed."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from aedrova.notifications.model import CATEGORIES, CATEGORY_LABELS, Notification

GROUP_GAP = timedelta(minutes=30)


@dataclass
class Entry:
    """One row in the feed: a notification, or a run of the same kind in the same place."""

    items: list[Notification]

    @property
    def latest(self):
        return self.items[0]

    @property
    def keys(self):
        return [n.key for n in self.items]

    @property
    def unread(self):
        return any(not n.read for n in self.items)

    @property
    def title(self):
        n, count = self.latest, len(self.items)
        if count == 1:
            return n.title
        if n.type == "people.mention":
            return f"{count} mentions"
        if n.type == "people.message":
            return f"{count} new messages"
        return f"{n.title} · {count} updates"


def group_feed(items):
    """Collapse neighbouring notifications of one kind in one place into a single entry.

    `items` is newest first. Items join an entry while each is within 30 minutes of the
    one before it, so a busy thread reads as one row and an old one stays separate.
    """
    entries: list[Entry] = []
    open_entries: dict[tuple, Entry] = {}
    for n in items:
        entry = open_entries.get(n.group_key)
        if entry and entry.items[-1].created_at - n.created_at <= GROUP_GAP:
            entry.items.append(n)
            continue
        entry = Entry([n])
        entries.append(entry)
        open_entries[n.group_key] = entry
    return entries


def day_label(moment, now=None):
    now = (now or datetime.now(UTC)).astimezone()
    local = moment.astimezone()
    if local.date() == now.date():
        return "Today"
    if local.date() == (now - timedelta(days=1)).date():
        return "Yesterday"
    return "Earlier"


def ago(moment, now=None):
    seconds = max(0, int(((now or datetime.now(UTC)) - moment).total_seconds()))
    if seconds < 60:
        return "now"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


def theme_of(widget):
    while widget is not None:
        theme = getattr(widget, "theme", None)
        if theme is not None and hasattr(theme, "accent"):
            return theme
        widget = widget.parentWidget()
    from aedrova.desktop.theme import LIGHT

    return LIGHT


class NotificationBell(QPushButton):
    """The top bar's bell. A small accent count appears only when something is unread."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.count = 0
        self.setProperty("role", "icon")
        self.setFixedSize(34, 34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        from aedrova.desktop.icons import assign

        self.setAccessibleName("Notifications")
        self.setToolTip("Notifications")
        assign(self, "bell")

    def set_count(self, count):
        self.count = max(0, int(count))
        text = "Notifications" + (f" · {self.count} unread" if self.count else "")
        self.setToolTip(text)
        self.setAccessibleName(text)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        if not self.count:
            return
        theme = theme_of(self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        text = "9+" if self.count > 9 else str(self.count)
        font = QFont(self.font())
        font.setPixelSize(9)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        width = max(14, painter.fontMetrics().horizontalAdvance(text) + 8)
        rect = QRectF(self.width() - width - 2, 3, width, 14)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.accent))
        painter.drawRoundedRect(rect, 7, 7)
        painter.setPen(QColor(theme.primary_text))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.end()


class EntryRow(QFrame):
    opened = Signal(object)
    dismissed = Signal(object)
    read = Signal(object)

    def __init__(self, entry: Entry, theme, now=None):
        super().__init__()
        self.entry = entry
        self.setObjectName("NotificationRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        n = entry.latest
        self.setAccessibleName(("Unread. " if entry.unread else "") + entry.title)
        self.setAccessibleDescription(n.body)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 8, 10)
        layout.setSpacing(10)
        dot = QLabel()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(
            f"background: {theme.accent if entry.unread else 'transparent'}; border-radius: 4px;"
        )
        layout.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(2)
        title = QLabel(entry.title)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        weight = "600" if entry.unread else "500"
        title.setStyleSheet(f"color: {theme.text}; font-weight: {weight}; font-size: 13px;")
        text.addWidget(title)
        if n.body:
            body = QLabel(n.body if len(n.body) <= 160 else n.body[:157].rstrip() + "…")
            body.setTextFormat(Qt.TextFormat.PlainText)
            body.setWordWrap(True)
            body.setStyleSheet(f"color: {theme.secondary}; font-size: 12px;")
            body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            text.addWidget(body)
        meta = " · ".join(
            part for part in (n.source, CATEGORY_LABELS[n.category], ago(n.created_at, now)) if part
        )
        info = QLabel(meta)
        info.setTextFormat(Qt.TextFormat.PlainText)
        info.setStyleSheet(f"color: {theme.muted}; font-size: 11px;")
        text.addWidget(info)
        layout.addLayout(text, 1)
        actions = QVBoxLayout()
        actions.setSpacing(2)
        self.dismiss_button = QPushButton()
        self.dismiss_button.setProperty("role", "icon")
        self.dismiss_button.setFixedSize(24, 24)
        self.dismiss_button.setAccessibleName("Dismiss notification")
        self.dismiss_button.setToolTip("Dismiss")
        from aedrova.desktop.icons import assign

        assign(self.dismiss_button, "close")
        self.dismiss_button.setIconSize(QSize(12, 12))
        self.dismiss_button.clicked.connect(lambda: self.dismissed.emit(self.entry))
        actions.addWidget(self.dismiss_button)
        if entry.unread:
            self.read_button = QPushButton()
            self.read_button.setProperty("role", "icon")
            self.read_button.setFixedSize(24, 24)
            self.read_button.setAccessibleName("Mark as read")
            self.read_button.setToolTip("Mark as read")
            assign(self.read_button, "check")
            self.read_button.setIconSize(QSize(12, 12))
            self.read_button.clicked.connect(lambda: self.read.emit(self.entry))
            actions.addWidget(self.read_button)
        actions.addStretch(1)
        layout.addLayout(actions)
        self.setStyleSheet(
            "QFrame#NotificationRow { border-radius: 12px; background: transparent; }"
            f"QFrame#NotificationRow:hover {{ background: {theme.hover}; }}"
            f"QFrame#NotificationRow:focus {{ background: {theme.hover}; }}"
        )

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.opened.emit(self.entry)
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.opened.emit(self.entry)
            return
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.dismissed.emit(self.entry)
            return
        super().keyPressEvent(event)


class NotificationCenter(QFrame):
    """A popover under the bell: newest first, grouped by day and by burst, with filters."""

    def __init__(self, window, controller):
        super().__init__(window, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.window = window
        self.controller = controller
        self.category = None
        self.setObjectName("NotificationCenter")
        self.setAccessibleName("Notifications")
        self.setFixedWidth(380)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(8)
        header = QHBoxLayout()
        header.setContentsMargins(4, 0, 0, 0)
        self.heading = QLabel("Notifications")
        self.heading.setAccessibleName("Notifications")
        header.addWidget(self.heading)
        header.addStretch(1)
        from aedrova.desktop.dialogs import button

        self.mark_all = button("Mark all read", "Mark all notifications as read", "outline")
        self.mark_all.clicked.connect(self.read_all)
        header.addWidget(self.mark_all)
        self.settings_button = button("", "Notification settings", "icon")
        from aedrova.desktop.icons import assign

        assign(self.settings_button, "settings")
        self.settings_button.setFixedSize(28, 28)
        self.settings_button.clicked.connect(self.open_settings)
        header.addWidget(self.settings_button)
        outer.addLayout(header)
        filters = QHBoxLayout()
        filters.setSpacing(4)
        self.filter_buttons = {}
        for key, text in [(None, "All")] + [(c, CATEGORY_LABELS[c]) for c in CATEGORIES]:
            chip = QPushButton(text)
            chip.setCheckable(True)
            chip.setChecked(key is None)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setAccessibleName(f"Show {text.lower()} notifications")
            chip.clicked.connect(lambda _=False, k=key: self.set_category(k))
            self.filter_buttons[key] = chip
            filters.addWidget(chip)
        filters.addStretch(1)
        outer.addLayout(filters)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setMinimumHeight(120)
        self.scroll.setMaximumHeight(480)
        self.body = QWidget()
        self.rows = QVBoxLayout(self.body)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(2)
        self.scroll.setWidget(self.body)
        outer.addWidget(self.scroll)
        controller.changed.connect(self.refresh)
        self.apply_theme()
        self.refresh()

    @property
    def theme(self):
        return theme_of(self.window)

    def apply_theme(self):
        t = self.theme
        surface = t.bg if t.name == "light" else t.elevated
        self.setStyleSheet(
            f"QFrame#NotificationCenter {{ background: {surface}; border: 1px solid {t.border};"
            " border-radius: 16px; }"
            f"QLabel {{ color: {t.text}; }}"
            "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }"
            f'QPushButton[checkable="true"] {{ border: none; border-radius: 8px;'
            f" padding: 4px 10px; color: {t.secondary}; background: transparent;"
            " font-size: 12px; }"
            f'QPushButton[checkable="true"]:hover {{ background: {t.hover}; }}'
            f'QPushButton[checkable="true"]:checked {{ background: {t.accent_bg};'
            f" color: {t.accent_text}; font-weight: 600; }}"
        )
        self.heading.setStyleSheet(f"color: {t.text}; font-size: 15px; font-weight: 600;")
        self.mark_all.setStyleSheet(
            f"QPushButton {{ border: none; background: transparent; color: {t.accent_text};"
            " font-size: 12px; font-weight: 600; padding: 4px 8px; border-radius: 8px; }"
            f"QPushButton:hover {{ background: {t.hover}; }}"
            f"QPushButton:disabled {{ color: {t.muted}; }}"
        )
        for chip in self.filter_buttons.values():
            chip.setProperty("checkable", "true")

    def set_category(self, key):
        self.category = key
        for other, chip in self.filter_buttons.items():
            chip.setChecked(other == key)
        self.refresh()

    def entries(self):
        return group_feed(self.controller.feed(self.category))

    def refresh(self):
        while self.rows.count():
            item = self.rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()  # off screen now, not after the deferred delete
                widget.setParent(None)
                widget.deleteLater()
        theme = self.theme
        entries = self.entries()
        self.mark_all.setEnabled(any(e.unread for e in entries))
        if not entries:
            empty = QLabel(
                "You’re all caught up."
                if self.category is None
                else f"No {CATEGORY_LABELS[self.category].lower()} notifications."
            )
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"color: {theme.muted}; font-size: 13px; padding: 32px 0;")
            self.rows.addWidget(empty)
            self.rows.addStretch(1)
            return
        now = datetime.now(UTC)
        current = None
        for entry in entries:
            day = day_label(entry.latest.created_at, now)
            if day != current:
                current = day
                heading = QLabel(day)
                heading.setStyleSheet(
                    f"color: {theme.muted}; font-size: 11px; font-weight: 600;"
                    " padding: 8px 12px 2px 12px;"
                )
                self.rows.addWidget(heading)
            row = EntryRow(entry, theme, now)
            row.opened.connect(self.open_entry)
            row.dismissed.connect(lambda e: self.controller.dismiss(e.keys))
            row.read.connect(lambda e: self.controller.mark_read(e.keys))
            self.rows.addWidget(row)
        self.rows.addStretch(1)

    def read_all(self):
        self.controller.mark_all_read()

    def open_entry(self, entry):
        self.controller.mark_read(entry.keys)
        self.hide()
        self.controller.open(entry.latest)

    def open_settings(self):
        self.hide()
        open_settings(self.window)

    def open(self, anchor=None):
        self.apply_theme()
        self.refresh()
        self.adjustSize()
        anchor = anchor or getattr(self.window, "notification_bell", None)
        if anchor is not None and anchor.isVisible():
            point = anchor.mapToGlobal(QPoint(anchor.width(), anchor.height() + 6))
            self.move(point.x() - self.width(), point.y())
        else:
            frame = self.window.frameGeometry()
            self.move(frame.right() - self.width() - 16, frame.top() + 56)
        self.show()
        self.raise_()


def open_settings(window):
    """Open Settings at the Notifications section."""
    window.show_settings()
    dialog = getattr(window, "preferences_dialog", None)
    view = getattr(dialog, "view", None)
    if view is not None and "notifications" in getattr(view, "pages", {}):
        view.show_section("notifications")


def install(window, layout, index=None):
    """Add the bell to the top bar and wire it to the notification controller."""
    from aedrova.desktop.notifications import controller

    target = controller(window)
    bell = NotificationBell()
    if index is None:
        layout.addWidget(bell)
    else:
        layout.insertWidget(index, bell)
    window.notification_bell = bell
    window.notification_center = None

    def center():
        if window.notification_center is None:
            window.notification_center = NotificationCenter(window, target)
        return window.notification_center

    class Opener:
        def open(self):
            center().open()

    window.notification_center_opener = Opener()
    bell.clicked.connect(lambda: center().open(bell))

    def update():
        bell.set_count(target.unread())

    target.changed.connect(update)
    update()
    return bell
