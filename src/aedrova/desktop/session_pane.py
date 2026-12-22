"""The session docked beside its channel: Preview, Changes, Logs and Context."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

TABS = ("preview", "changes", "logs", "context")
GLYPHS = {"message": "💬", "decision": "✓", "file": "▤", "thread": "💬"}


class ContextRow(QFrame):
    def __init__(self, item, on_remove):
        super().__init__()
        self.setObjectName("ContextRow")
        self.ref = item.ref
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)
        glyph = QLabel(GLYPHS.get(item.kind, "•"))
        glyph.setObjectName("ContextGlyph")
        glyph.setFixedSize(26, 26)
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(2)
        title = QLabel(item.label + (" · just added" if item.live else ""))
        title.setObjectName("ContextTitle")
        preview = QLabel(item.preview)
        preview.setObjectName("ContextPreview")
        preview.setWordWrap(True)
        text.addWidget(title)
        text.addWidget(preview)
        layout.addLayout(text, 1)
        self.remove = QPushButton("✕")
        self.remove.setObjectName("ContextRemove")
        self.remove.setFlat(True)
        self.remove.setAccessibleName("Remove from context")
        self.remove.setFixedSize(24, 24)
        self.remove.clicked.connect(lambda: on_remove(self.ref))
        layout.addWidget(self.remove, 0, Qt.AlignmentFlag.AlignTop)
        if item.live:
            self.setProperty("live", True)


class SessionPane(QFrame):
    following_toggled = Signal(bool)
    tab_changed = Signal(str)
    review_requested = Signal()
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SessionPane")
        self.setMinimumWidth(420)
        self.context = None
        self.session_id = ""
        self.tab = "context"
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(16, 10, 16, 10)
        header.setSpacing(6)
        self.title = QLabel("")
        self.title.setObjectName("SessionTitle")
        header.addWidget(self.title)
        self.tab_buttons = {}
        for name in TABS:
            button = QPushButton(name.capitalize())
            button.setObjectName("SessionTab")
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, n=name: self.set_tab(n))
            self.tab_buttons[name] = button
            header.addWidget(button)
        header.addStretch(1)
        self.posted_in = QLabel("")
        self.posted_in.setObjectName("PostedIn")
        header.addWidget(self.posted_in)
        self.close_button = QPushButton("✕")
        self.close_button.setFlat(True)
        self.close_button.setAccessibleName("Close session")
        self.close_button.clicked.connect(self.close_session)
        header.addWidget(self.close_button)
        root.addLayout(header)
        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        preview = QLabel("The running app appears here once the agent starts it.")
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setObjectName("SessionEmpty")
        self.pages.addWidget(preview)
        changes = QWidget()
        changes_layout = QVBoxLayout(changes)
        changes_layout.setContentsMargins(20, 24, 20, 20)
        self.changes_note = QLabel(
            "No changes yet. They appear here when the agent proposes a diff."
        )
        self.changes_note.setObjectName("SessionEmpty")
        self.changes_note.setWordWrap(True)
        changes_layout.addWidget(self.changes_note)
        self.open_review = QPushButton("Open review")
        self.open_review.setObjectName("SessionTab")
        self.open_review.setEnabled(False)
        self.open_review.clicked.connect(self.review_requested.emit)
        changes_layout.addWidget(self.open_review, 0, Qt.AlignmentFlag.AlignLeft)
        changes_layout.addStretch(1)
        self.pages.addWidget(changes)
        logs = QWidget()
        logs_layout = QVBoxLayout(logs)
        logs_layout.setContentsMargins(20, 20, 20, 20)
        self.log_lines = QVBoxLayout()
        self.log_lines.setSpacing(6)
        logs_layout.addLayout(self.log_lines)
        logs_layout.addStretch(1)
        self.pages.addWidget(logs)
        context_page = QWidget()
        page = QVBoxLayout(context_page)
        page.setContentsMargins(20, 16, 20, 8)
        page.setSpacing(10)
        follow = QHBoxLayout()
        self.follow_label = QLabel("Following # channel")
        self.follow_label.setObjectName("ContextTitle")
        follow.addWidget(self.follow_label, 1)
        self.follow_switch = QPushButton("On")
        self.follow_switch.setObjectName("FollowSwitch")
        self.follow_switch.setCheckable(True)
        self.follow_switch.setChecked(True)
        self.follow_switch.setAccessibleName("Follow the channel")
        self.follow_switch.toggled.connect(self._toggle_follow)
        follow.addWidget(self.follow_switch)
        page.addLayout(follow)
        caption = QLabel("Pulled from the channel")
        caption.setObjectName("ContextCaption")
        page.addWidget(caption)
        self.list = QVBoxLayout()
        self.list.setSpacing(8)
        holder = QWidget()
        holder.setLayout(self.list)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(holder)
        page.addWidget(scroll, 1)
        stays = QLabel("Direct messages and other channels stay out.")
        stays.setObjectName("ContextCaption")
        page.addWidget(stays)
        self.pages.addWidget(context_page)
        self.footer = QLabel("")
        self.footer.setObjectName("SessionFooter")
        self.footer.setContentsMargins(20, 8, 20, 12)
        root.addWidget(self.footer)
        self.hide()

    def open(self, session_id, title, context, channel_name):
        if session_id != self.session_id:
            while self.log_lines.count():
                widget = self.log_lines.takeAt(0).widget()
                if widget:
                    widget.deleteLater()
        self.session_id, self.context = session_id, context
        self.title.setText(title)
        self.posted_in.setText(f"Posted in # {channel_name}")
        self.follow_label.setText(f"Following # {channel_name}")
        self.follow_switch.blockSignals(True)
        self.follow_switch.setChecked(context.following)
        self.follow_switch.setText("On" if context.following else "Off")
        self.follow_switch.blockSignals(False)
        self.refresh()
        self.set_tab("context")
        self.show()

    def log(self, text):
        line = QLabel(text)
        line.setObjectName("ContextPreview")
        line.setWordWrap(True)
        self.log_lines.addWidget(line)

    def set_review_available(self, available):
        self.open_review.setEnabled(available)
        self.changes_note.setText(
            "The agent proposed changes. Open the review to read and approve them."
            if available
            else "No changes yet. They appear here when the agent proposes a diff."
        )

    def set_tab(self, name):
        self.tab = name
        for key, button in self.tab_buttons.items():
            button.setChecked(key == name)
        self.pages.setCurrentIndex(TABS.index(name))
        self.tab_changed.emit(name)

    def rows(self):
        return [
            self.list.itemAt(i).widget()
            for i in range(self.list.count())
            if isinstance(self.list.itemAt(i).widget(), ContextRow)
        ]

    def refresh(self):
        while self.list.count():
            widget = self.list.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        items = self.context.items if self.context else ()
        for item in items:
            self.list.addWidget(ContextRow(item, self.remove_item))
        if not items:
            empty = QLabel("No channel context. The Bud will only read what you type.")
            empty.setObjectName("ContextPreview")
            self.list.addWidget(empty)
        self.list.addStretch(1)
        count = len(items)
        words = self.context.words if self.context else 0
        self.footer.setText(
            f"{count} {'item' if count == 1 else 'items'} · "
            f"{words} {'word' if words == 1 else 'words'}"
        )

    def remove_item(self, ref):
        self.context.remove(ref)
        self.refresh()

    def _toggle_follow(self, on):
        self.context.following = on
        self.follow_switch.setText("On" if on else "Off")
        self.following_toggled.emit(on)

    def on_message(self, message):
        if not self.context:
            return None
        item = self.context.follow(message)
        if item:
            self.log(f"Added {item.label}'s message from the channel")
            self.refresh()
        return item

    def close_session(self):
        self.hide()
        self.closed.emit()
