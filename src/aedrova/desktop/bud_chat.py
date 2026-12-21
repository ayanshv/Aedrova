"""User-owned Bud conversations, outside shared channels and workspace search."""

from datetime import datetime
from uuid import uuid4

from PySide6.QtCore import QPoint, QRect, Qt, QThreadPool, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from aedrova.desktop import bud_conversation as companion
from aedrova.desktop.agent_activity import WorkNotes
from aedrova.desktop.bud_modes import MODES, connector_allowed, switch_request
from aedrova.desktop.bud_task_view import POLL_INTERVAL, BudTaskView, Call
from aedrova.desktop.controls import AppDialog
from aedrova.desktop.conversation import Composer
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.dot_analysis import QueryJob
from aedrova.desktop.dots import shelf_rows
from aedrova.desktop.notification_events import bud_task_state
from aedrova.desktop.projects import binding
from aedrova.dots.tasks import REQUEST_LIMIT, TERMINAL


def task_client(service):
    """The server task client when Bud chat runs as tasks here, otherwise None."""
    from aedrova.dots.client import client
    from aedrova.dots.tasks import TaskClient

    try:
        tasks = TaskClient(client(service))
    except Exception:
        return None
    return tasks if tasks.enabled() else None


def monitor_client(tasks):
    """The daily update client for the same signed-in service as `tasks`."""
    from aedrova.dots.monitors import MonitorClient

    return MonitorClient(tasks.api)


def profile_client(tasks):
    """The Bud profile client for the same signed-in service as `tasks`."""
    from aedrova.dots.profiles import ProfileClient

    return ProfileClient(tasks.api)


class BudChat(AppDialog):
    def __init__(self, window, bud, embedded=False):
        super().__init__(window)
        # Embedded: a page inside the main window's Bud shell instead of its own window.
        self.embedded = bool(embedded)
        if self.embedded:
            self.setWindowFlags(Qt.WindowType.Widget)
        self.host, self.bud = window, dict(bud)
        self.workspace, self.user = window.workspace_id, str(window.current_user().id)
        self.service = window.account_dialog.service
        self.history, self.job = [], None
        self.seen_ids = set()
        self.last_seen = companion.read_mark(window, bud["id"])
        self.closed, self.busy = False, False
        self.loaded = False
        self.unsaved_reply = None
        # None until checked once; False when this chat answers on this computer.
        self.tasks = False if bud.get("personal") else None
        self.task_view, self.task_question = None, None
        self.daily_tasks, self.daily_call, self.monitor_dialog = None, None, None
        self.profile_dialog = None
        self.setWindowTitle("Aedrova · " + bud["name"])
        if not self.embedded:
            self.resize(760, 760)
            self.setMinimumSize(520, 520)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.main = QWidget()
        self.main.setObjectName("BudMain")
        root.addWidget(self.main, 1)
        self.root_layout = root
        self.rail = None
        self.reader = None
        self.latest_reply = ""
        layout = QVBoxLayout(self.main)
        self.main_layout = layout
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(8)
        header = QHBoxLayout()
        companion.style(self)
        from aedrova.desktop.ai_teammates import Character

        avatar = Character(shelf_rows([bud])[0]["config"], reduced_motion=window.reduced_motion)
        self.avatar = avatar
        avatar.setFixedSize(48, 44)
        if bud.get("personal"):
            self.resize(876, 818)
            layout.setContentsMargins(38, 10, 38, 22)
            header.addSpacing(134)
            header.addStretch()
            from aedrova.desktop.bud_glass import identity

            header.addWidget(identity(self))
            from aedrova.desktop.bud_selector import ModeButton

            self.selector = ModeButton(self)
            self.selector.move(34, 26)
            self.presence = companion.caption("Connecting…", "quiet")
            self.presence.setParent(self)
            self.presence.setGeometry(44, 63, 160, 20)
            header.addStretch()
        else:
            # Dots-style header: the Bud centred, actions to the right. The name opens the
            # profile rail without leaving the conversation.
            avatar.setFixedSize(124, 124)
            right = QWidget()
            self.team_right = QHBoxLayout(right)
            self.team_right.setContentsMargins(0, 16, 0, 0)
            self.team_right.setAlignment(Qt.AlignTop)
            self.team_right.setSpacing(6)
            self.team_right.addStretch()
            centre = self.identity_layout = QVBoxLayout()
            centre.setSpacing(0)
            centre.addWidget(avatar, 0, Qt.AlignHCenter)
            centre.addStretch(1)  # the Bud stays at the top; its name is placed under it
            self.name_button = button(bud["name"], "Open " + bud["name"] + "’s profile", "outline")
            self.name_button.clicked.connect(self.toggle_rail)
            self.name_button.setProperty("part", "identity")
            self.name_button.setText("")
            chip = QVBoxLayout(self.name_button)
            chip.setContentsMargins(16, 30, 16, 8)  # the top tucks under the avatar
            chip.setSpacing(0)
            self.chip_name = QLabel(bud["name"])
            self.chip_name.setProperty("part", "chipname")
            self.chip_status = QLabel("")
            self.chip_status.setProperty("part", "quiet")
            for part in (self.chip_name, self.chip_status):
                part.setAlignment(Qt.AlignHCenter)
                part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                chip.addWidget(part)
            self.chip_status.hide()
            self.chip_timer = QTimer(self)
            self.chip_timer.setInterval(150)
            self.chip_timer.timeout.connect(self.sync_chip)
            self.chip_timer.start()
            from PySide6.QtGui import QColor
            from PySide6.QtWidgets import QGraphicsDropShadowEffect

            lift = QGraphicsDropShadowEffect(self.name_button)
            lift.setBlurRadius(18)
            lift.setOffset(0, 2)
            lift.setColor(QColor(0, 0, 0, 34))
            self.name_button.setGraphicsEffect(lift)
            # Placed by the header (it tucks under the Bud, which layouts cannot do).
            avatar.raise_()  # the Bud sits over the top edge of its name, as in the reference
            header.addStretch(1)
            header.addLayout(centre)
            header.addWidget(right, 1)
        bar = header if bud.get("personal") else self.team_right
        # Shown with "Daily update": the profile is read from the same task service.
        self.profile_action = button("Profile", bud["name"] + "’s profile", "outline")
        self.profile_action.clicked.connect(self.open_profile)
        self.profile_action.hide()
        bar.addWidget(self.profile_action)
        self.rail_action = button(
            "Activity", bud["name"] + "’s activity and customization", "outline"
        )
        self.rail_action.setCheckable(True)
        self.rail_action.clicked.connect(self.toggle_rail)
        self.rail_action.setVisible(False)
        # Shown once the server says Bud tasks are on; the daily update runs as tasks.
        self.daily_update = button("Daily update", bud["name"] + "’s daily update", "outline")
        self.daily_update.clicked.connect(self.open_daily_update)
        self.daily_update.hide()
        bar.addWidget(self.daily_update)
        if bud.get("personal"):
            missions = button("Missions", role="outline")
            missions.clicked.connect(lambda: self.missions())
            bar.addWidget(missions)
        if not bud.get("personal"):
            from aedrova.desktop.bud_shell import line_icon

            self.preview_action = button("", "Open latest reply alongside chat", "outline")
            self.preview_action.setToolTip(self.preview_action.accessibleName())
            self.preview_action.setIcon(line_icon("panel", companion.tokens_for_chat(self)["text"]))
            self.preview_action.setProperty("part", "circle")
            self.preview_action.setFixedSize(36, 36)
            self.preview_action.clicked.connect(self.show_reader)
            self.preview_action.hide()
            bar.addWidget(self.preview_action)
        settings = button("Configure", "Configure " + bud["name"], "outline")
        settings.clicked.connect(self.configure)
        bar.addWidget(settings)
        from aedrova.dots.roles import role_for

        if role_for(bud.get("role", "")) == "marketing":
            social = button("Social", "Social accounts, drafts and publishing", "outline")
            social.clicked.connect(self.open_social)
            bar.addWidget(social)
        close = button("Close", role="outline")
        close.clicked.connect(self.reject)
        bar.addWidget(close)
        if True:
            from aedrova.desktop.icons import assign, icon

            for control, key, description in (
                (settings, "settings", "Configure"),
                (close, "close", "Close"),
            ):
                control.setText("")
                size = 28 if bud.get("personal") else 36
                control.setFixedSize(size, size)
                control.setProperty("part", "small" if bud.get("personal") else "circle")
                control.setToolTip(description)
                assign(control, key)
                control.setIcon(icon(key, companion.tokens_for_chat(self)["text"]))
            if bud.get("personal"):
                missions.setProperty("part", "small")
        if bud.get("personal"):
            layout.addLayout(header)
        layout.addWidget(
            label(
                "Only you · Saved to your account · Replies use your AI provider",
                "muted",
                wrap=True,
            )
        )
        # The privacy line moves into tooltips so the conversation is the focus.
        privacy = layout.itemAt(layout.count() - 1).widget()
        privacy.hide()
        self.privacy_note = privacy.text()
        self.workspace_context = QCheckBox("Include workspace context for this reply")
        self.workspace_context.setToolTip(
            "Off by default. When enabled, permitted chats, files, product memory and "
            "approved meeting transcripts may be sent to your AI provider."
        )
        layout.addWidget(self.workspace_context)
        if not bud.get("personal"):
            self.workspace_context.hide()
            self.workspace_context.toggled.connect(self.workspace_context.setVisible)
        if bud.get("personal"):
            from PySide6.QtWidgets import QComboBox

            self.source = QComboBox()
            self.source.setAccessibleName("Authorized apps for the next reply")
            self.source.addItem("No connected apps for this reply", None)
            for item in window.account_dialog.snapshot.get("dots", []):
                if (
                    item.get("workspace_id") == self.workspace
                    and item.get("status") == "Connected"
                    and connector_allowed(item.get("provider", ""), bud["skills"])
                ):
                    self.source.addItem(
                        f"Read {item['name']} · {item['provider']} for this reply", item["id"]
                    )
            layout.addWidget(self.source)
        layout.addWidget(
            label(
                "Choose a source to allow read-only research for one question."
                if bud.get("personal")
                else "Uses this Bud’s authorized tools. Conversations aren’t shared. "
                "For code changes, use the Build studio in your workspace.",
                "muted",
                wrap=True,
            )
        )
        layout.itemAt(layout.count() - 1).widget().hide()
        if bud.get("personal"):
            self.source.hide()
            self.workspace_context.hide()
        self.feed = QScrollArea()
        self.feed.setWidgetResizable(True)
        self.feed.setObjectName("AgentStream")
        self.feed.setAccessibleName("Private conversation with " + bud["name"])
        self.feed.setAccessibleDescription(
            "Shows the latest 100 saved messages. Replies use up to 40 recent messages."
        )
        self.feed.setToolTip(self.privacy_note + "\n" + self.feed.accessibleDescription())
        content = QWidget()
        content.setObjectName("BudPaper")
        self.feed.setFrameShape(QScrollArea.NoFrame)
        self.rows = QVBoxLayout(content)
        self.rows.setContentsMargins(0, 4, 0, 4)
        self.rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.rows.setSpacing(10)
        self.feed.setWidget(content)
        layout.addWidget(self.feed, 1)
        if not bud.get("personal"):
            from aedrova.desktop.bud_chrome import ConversationTop

            self.top = ConversationTop(self, header)
        if bud.get("personal"):
            self.activity = companion.Activity(self)
            self.mission_note = companion.caption("", "quiet")
            self.mission_note.setWordWrap(True)
            self.mission_note.hide()
            layout.addWidget(self.mission_note)
            self.thinking = companion.Thinking(self)
            layout.addWidget(self.activity)
            self.thinking.setParent(content)
        if not bud.get("personal"):
            self.thinking = companion.Thinking(self)
            self.thinking.setParent(content)
        self.work_notes = WorkNotes()
        layout.addWidget(self.work_notes)
        self.status = label("", "muted", wrap=True)
        self.status.setProperty("part", "quiet")
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.retry = button("Retry", role="outline")
        self.retry.clicked.connect(self.retry_request)
        self.retry.hide()
        self.stop = button("Stop", "Stop Bud reply", "outline")
        self.stop.clicked.connect(self.cancel)
        self.stop.hide()
        actions.addWidget(self.retry)
        if bud.get("personal"):
            self.stop.setText("■")
            self.stop.setToolTip("Stop reply")
            self.stop.setFixedSize(32, 32)
        else:
            actions.addWidget(self.stop)
        actions.addStretch()
        layout.addLayout(actions)
        if bud.get("personal"):
            layout.setSpacing(5)
            self.rows.setSpacing(8)
            self.composer = companion.Input(self)
            self.composer.layout().addWidget(self.stop)
            from aedrova.desktop.bud_selector import add_tools

            add_tools(self, layout)
            self.mode_changed()
            self.status.setProperty("part", "quiet")
        else:
            self.composer = Composer(self, inline=True)
            self.composer.send.setObjectName("BudSend")
            self.composer.send.setIcon(icon("send", companion.bubble_ink(self.send_colors[0])))
            self.composer.send_mode = "send"
            self.composer.editor.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.composer.editor.document().setDocumentMargin(5)
            from PySide6.QtGui import QColor
            from PySide6.QtWidgets import QGraphicsDropShadowEffect

            shadow = QGraphicsDropShadowEffect(self.composer)
            shadow.setBlurRadius(18)
            shadow.setOffset(0, 2)
            shadow.setColor(QColor(0, 0, 0, 18))
            self.composer.setGraphicsEffect(shadow)
            self.composer.set_agent_name(bud["name"])
            # Approval mode and model choice do nothing in a private Bud chat: hide them
            # rather than imply a control that has no effect.
            self.composer.permissions.hide()
            self.composer.models.hide()
            self.composer.command_cue.hide()
            self.composer.editor.setPlaceholderText("Send a message")
            self.composer.mention.hide()
            self.add_context_menu()
            layout.removeWidget(self.workspace_context)
            layout.addWidget(self.workspace_context)
            self.jump = QPushButton("↓", self.feed.viewport())
            self.jump.setObjectName("Latest")
            self.jump.setFixedSize(32, 32)
            self.jump.setAutoDefault(False)
            self.jump.setAccessibleName("Jump to latest message")
            self.jump.setToolTip(self.jump.accessibleName())
            self.jump.clicked.connect(self.scroll_to_end)
            self.jump.hide()
            scroll = self.feed.verticalScrollBar()
            scroll.valueChanged.connect(self.update_jump)
            scroll.rangeChanged.connect(self.update_jump)
        self.composer.submitted.connect(self.send)
        layout.addWidget(self.composer)
        self.finished.connect(self.shutdown)
        window.account_dialog.session_closed.connect(self.reject)
        self.guard = QTimer(self)
        self.guard.timeout.connect(lambda: None if self.current() else self.reject())
        self.guard.start(250)
        if bud.get("personal"):
            self.inbox_pending = False
            self.inbox_timer = QTimer(self)
            self.inbox_timer.timeout.connect(self.refresh_inbox)
            self.inbox_timer.start(30000)
        self.load()

    def update_jump(self, *_):
        bar = self.feed.verticalScrollBar()
        view = self.feed.viewport()
        self.jump.move((view.width() - 32) // 2, view.height() - 42)
        self.jump.setVisible(
            not getattr(self, "starting", True) and bar.maximum() - bar.value() > 80
        )
        self.jump.raise_()

    def add_context_menu(self):
        plus = QPushButton("+")
        plus.setAutoDefault(False)
        plus.setObjectName("Plus")
        plus.setProperty("part", "small")
        plus.setAccessibleName("Context and apps")
        plus.setToolTip(plus.accessibleName())
        plus.setFixedSize(30, 30)
        menu = QMenu(plus)
        menu.setToolTipsVisible(True)
        action = menu.addAction(self.workspace_context.text())
        action.setToolTip(self.workspace_context.toolTip())
        action.setCheckable(True)
        action.toggled.connect(self.workspace_context.setChecked)
        self.workspace_context.toggled.connect(action.setChecked)
        menu.addAction("Manage apps", self.configure)
        menu.addAction("Activity and files", self.toggle_rail)
        plus.setMenu(menu)
        self.composer.inline_row.insertWidget(0, plus)
        self.composer.context = plus
        self.composer.inline_row.setSpacing(4)

    def refresh_inbox(self):
        if (
            not self.current()
            or not self.isVisible()
            or self.busy
            or self.job
            or self.inbox_pending
            or not self.loaded
            or self.unsaved_reply
            or getattr(self, "pending_message", None)
        ):
            return
        before = [row["id"] for row in self.history]

        def work():
            try:
                return self.chat_rpc("bud_conversation", {})
            except Exception:
                return None

        def done(rows):
            if not isValid(self) or not self.current():
                return
            self.inbox_pending = False
            if (
                not rows
                or self.busy
                or self.job
                or self.unsaved_reply
                or getattr(self, "pending_message", None)
                or before != [row["id"] for row in self.history]
                or before == [row["id"] for row in rows]
            ):
                return
            self.history = rows
            self.render()

        self.inbox_pending = True
        if not self.host.connected.enqueue("bud-inbox-" + str(uuid4()), work, done):
            self.inbox_pending = False

    def mode_changed(self):
        mode = self.selector.mode
        spec = MODES[mode]
        self.composer.editor.setPlaceholderText(
            "Message " + self.bud["name"] + "  ·  " + spec.title
        )
        if self.loaded and not self.busy and not self.job and not self.history:
            self.render()
        if self.loaded and not self.busy and not self.job and not self.unsaved_reply:
            missing = [k.title() for k in spec.skills if k not in self.bud["skills"]]
            self.status.setText(
                "Optional skills · " + ", ".join(missing) + "  ·  Open + → Skills"
                if missing
                else ""
            )

    def mode_for_reply(self, row):
        return row.get("specialist") or self.selector.mode

    def current(self):
        # Late results from background work can arrive after the chat was destroyed.
        return (
            not self.closed
            and isValid(self)
            and self.host.current_user()
            and str(self.host.current_user().id) == self.user
            and self.host.workspace_id == self.workspace
            and self.host.account_dialog.service is self.service
            and self.host.connected.active
        )

    def configure(self):
        from aedrova.desktop.dots import open_dots

        self.reject()
        if self.bud.get("personal"):
            from aedrova.desktop.personal_bud import open_personal

            open_personal(self.host, edit=True)
        else:
            open_dots(self.host, self.bud["id"])

    def rail_source(self):
        from aedrova.desktop.bud_rail import PersonalSource, ServerSource, connection_rows

        if self.bud.get("personal"):
            return PersonalSource(self)
        tasks = self.tasks or self.daily_tasks
        if tasks:
            return ServerSource(tasks, profile_client(tasks), self.workspace, self.bud)

        class Unsupported:
            """Bud tasks are off on this service: nothing to list, nothing to edit."""

            connections = connection_rows(self.bud.get("connections"))

            def activity(self):
                return []

            def detail(self, item_id):
                return None

            def profile(self):
                return None

        return Unsupported()

    def close_reader(self):
        if self.reader is not None:
            self.root_layout.removeWidget(self.reader)
            self.reader.hide()
            self.reader.deleteLater()
            self.reader = None
            self.fit_column()

    def show_reader(self, text=None):
        from aedrova.desktop.bud_reader import ReplyReader

        if self.reader is not None:
            self.close_reader()
            if not text:
                return
        if not self.current():
            return
        text = text or self.latest_reply
        if not text:
            return
        if self.rail is not None:
            self.close_rail()
        self.reader = ReplyReader(self, text)
        self.root_layout.addWidget(self.reader, 1)
        self.fit_column()

    CHIP_STATES = (
        ("is thinking…", "Thinking…"),
        ("Replying…", "Replying…"),
        ("Sending…", "Sending…"),
    )

    def sync_chip(self):
        """Under the name: only what this conversation is really doing right now."""
        text = self.status.text()
        word = next((short for tail, short in self.CHIP_STATES if text.endswith(tail)), "")
        if word != self.chip_status.text():
            self.chip_status.setText(word)
            self.chip_status.setVisible(bool(word))
        metrics = self.chip_name.fontMetrics()
        width = max(metrics.horizontalAdvance(self.chip_name.text()), 84 if word else 0) + 44
        self.name_button.setFixedSize(max(118, width), 90 if word else 64)
        if hasattr(self, "top"):
            self.top.place()

    def toggle_rail(self, *_):
        """Open or close the profile rail beside the conversation; the chat stays visible."""
        from aedrova.desktop.bud_rail import WIDTH, BudRail

        if self.rail is not None:
            self.close_rail()
            return
        if not self.current():
            return
        self.close_reader()
        self.rail = BudRail(self, self.rail_source())
        self.rail.closed.connect(self.close_rail)
        self.rail.configure_requested.connect(self.configure)
        self.root_layout.addWidget(self.rail)
        if self.embedded:
            # A drawer inside the page: slide it open, the conversation keeps its room.
            self.slide_rail(0, WIDTH)
        else:
            self.setMinimumWidth(self.minimumWidth() + WIDTH)
            screen = self.screen()
            room = screen.availableGeometry().width() if screen else 10_000
            # Grow beside the conversation when the screen allows; otherwise share its width.
            self.resize(min(self.width() + WIDTH, max(self.minimumWidth(), room)), self.height())
        self.rail_action.setChecked(True)
        self.rail_toggled()
        self.scroll_to_end()

    def rail_toggled(self):
        """Tell the shell the profile drawer opened or closed."""
        shell = getattr(self, "shell", None)
        if shell is not None:
            shell.drawer_changed(self.rail is not None)
        self.fit_column()

    def slide_rail(self, start, end):
        """Open the drawer over 200 ms on the calm curve; at once with reduced motion."""
        from PySide6.QtCore import QEasingCurve, QPropertyAnimation

        rail = self.rail
        if rail is None or self.host.reduced_motion or not self.isVisible():
            return
        rail.setMaximumWidth(start)
        animation = QPropertyAnimation(rail, b"maximumWidth", rail)
        animation.setDuration(200)
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setEasingCurve(QEasingCurve(QEasingCurve.Type.OutExpo))
        animation.finished.connect(lambda: rail.setMaximumWidth(16_777_215))
        animation.start()

    def fit_column(self):
        """Embedded: keep the conversation in a centred column, never wider than 740."""
        if not self.embedded:
            return
        from aedrova.desktop.bud_rail import WIDTH

        room = self.width() - (WIDTH if self.rail is not None else 0)
        if self.reader is not None:
            room //= 2
        side = max(16, (room - 740) // 2)
        self.main_layout.setContentsMargins(side, 0, side, 14)
        if hasattr(self, "jump"):
            QTimer.singleShot(0, self, self.update_jump)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.fit_column()

    def keyPressEvent(self, event):  # noqa: N802
        # Escape would close a dialog; a page stays where it is.
        if self.embedded and event.key() == Qt.Key.Key_Escape:
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event):  # noqa: N802
        if self.embedded:
            self.shown_once = True  # a page does not fade in as a window
        super().showEvent(event)

    def quote_reply(self, text):
        """Start a message that quotes this reply. Sent as ordinary text."""
        quoted = " ".join(str(text).split())
        if not quoted or self.busy or self.job:
            return
        shown = quoted if len(quoted) <= 160 else quoted[:159].rstrip() + "…"
        editor = self.composer.editor
        editor.setPlainText("> " + shown + "\n\n")
        editor.moveCursor(QTextCursor.MoveOperation.End)
        editor.setFocus()

    def apply_character(self, values):
        """A saved name, look or colour: the open chat and the app's Bud list follow it."""
        self.bud.update(
            name=values["p_name"],
            color=values["p_color"],
            shape=values.get("p_shape", self.bud.get("shape")),
            appearance=values["p_appearance"],
            version=values.get("version", self.bud.get("version", 0) + 1),
        )
        self.setWindowTitle("Aedrova · " + self.bud["name"])
        if hasattr(self, "name_button"):
            self.chip_name.setText(self.bud["name"])
            self.sync_chip()
        self.avatar.config.update(
            name=self.bud["name"],
            color=self.bud["color"],
            appearance=self.bud["appearance"],
        )
        self.avatar.update()
        account = self.host.account_dialog
        for row in account.snapshot.get("dots", []):
            if row["id"] == self.bud["id"]:
                row.update(
                    name=self.bud["name"],
                    color=self.bud["color"],
                    appearance=self.bud["appearance"],
                    version=self.bud["version"],
                )
        from aedrova.desktop.bud_dms import populate

        populate(self.host)
        companion.style(self)
        if not self.bud.get("personal"):
            from aedrova.desktop.icons import icon

            self.composer.send.setIcon(icon("send", companion.bubble_ink(self.send_colors[0])))
        if getattr(self, "shell", None):
            self.shell.nav.refresh()
        account.refresh()

    def close_rail(self):
        from aedrova.desktop.bud_rail import WIDTH

        rail, self.rail = self.rail, None
        self.rail_action.setChecked(False)
        if rail is None:
            return
        rail.shutdown()
        self.root_layout.removeWidget(rail)
        rail.deleteLater()
        if not self.embedded:
            self.setMinimumWidth(self.minimumWidth() - WIDTH)
            self.resize(max(self.minimumWidth(), self.width() - WIDTH), self.height())
        self.rail_toggled()
        if self.current():
            self.name_focus()

    def name_focus(self):
        target = getattr(self, "name_lens", None) or self.rail_action
        target.setFocus()

    def offer_daily_update(self):
        """Show "Daily update" when the server runs Bud tasks. Checked once, off the GUI thread."""
        if self.daily_call is not None:
            return
        service = self.service
        self.daily_call = Call(lambda: task_client(service))

        def checked(result):
            if self.closed or not self.current():
                return
            self.daily_tasks = result.get("value")
            self.daily_update.setVisible(bool(self.daily_tasks))
            self.profile_action.setVisible(bool(self.daily_tasks))

        self.daily_call.signals.result.connect(checked)
        QThreadPool.globalInstance().start(self.daily_call)

    def open_daily_update(self):
        from aedrova.desktop.bud_monitor_dialog import BudMonitorDialog

        if not self.daily_tasks or not self.current():
            return
        existing = self.monitor_dialog
        if existing is not None and not existing.closed:
            existing.raise_()
            existing.activateWindow()
            return
        self.monitor_dialog = BudMonitorDialog(
            self, self.bud, self.workspace, monitor_client(self.daily_tasks), self.daily_tasks
        )
        self.monitor_dialog.open()

    def open_profile(self):
        from aedrova.desktop.bud_profile_dialog import BudProfileDialog

        if not self.daily_tasks or not self.current():
            return
        existing = self.profile_dialog
        if existing is not None and not existing.closed:
            existing.raise_()
            existing.activateWindow()
            return
        tasks = self.daily_tasks
        self.profile_dialog = BudProfileDialog(
            self, self.bud, self.workspace, profile_client(tasks), tasks, monitor_client(tasks)
        )
        self.profile_dialog.open()

    def open_social(self):
        from aedrova.desktop.social import SocialDialog

        self.social_dialog = SocialDialog(self)
        self.social_dialog.show()

    def expression(self, state):
        if self.bud.get("personal"):
            self.presence.setText(
                {
                    "thinking": "Reading",
                    "working": "Typing…",
                    "researching": "Researching…",
                    "waiting": "Waiting for you",
                }.get(state, "Available")
            )
            self.avatar.config["state"] = state
            self.avatar.setAccessibleName(self.bud["name"] + " · " + state)
            self.avatar.update()
            self.name_lens.update()

    def waiting(self, active):
        self.busy = active
        enabled = (
            not active
            and self.loaded
            and not self.job
            and not self.task_running()
            and not self.unsaved_reply
            and not getattr(self, "pending_message", None)
        )
        if self.bud.get("personal"):
            self.composer.setEnabled(True)
            self.composer.editor.setReadOnly(not enabled)
            self.composer.web.setEnabled(enabled and "research" in self.bud["skills"])
            if "research" not in self.bud["skills"]:
                self.composer.web.setToolTip("Enable Research under + → Skills")
            self.tools.setEnabled(enabled)
            self.composer.context.setEnabled(enabled)
            self.composer.send.setVisible(not self.job)
            self.composer.send.setEnabled(
                enabled and bool(self.composer.editor.toPlainText().strip())
            )
        else:
            self.composer.setEnabled(enabled)
        self.workspace_context.setEnabled(not active)
        if hasattr(self, "source"):
            self.source.setEnabled(not active)

    def task_running(self):
        return bool(self.task_view and not self.task_view.settled)

    def request(self, operation, done):
        self.waiting(True)
        self.retry.hide()
        token = self.request_token = object()
        timer = QTimer(self)
        self.request_timer = timer
        timer.setSingleShot(True)

        def work():
            if self.closed:
                return {"error": True}
            try:
                value = operation()
                if self.closed and hasattr(value, "close_context"):
                    value.close_context()
                    return {"error": True}
                return {"value": value}
            except Exception:
                return {"error": True}

        def finished(result):
            if self.request_token is not token or not self.current():
                value = result.get("value")
                if hasattr(value, "close_context"):
                    value.close_context()
                return
            timer.stop()
            timer.deleteLater()
            if self.request_timer is timer:
                self.request_timer = None
            self.request_token = None
            self.waiting(False)
            if result.get("error"):
                self.set_loading(self.feed, False)
                self.thinking.hide()
                if self.bud.get("personal"):
                    self.expression("waiting")
                if getattr(self, "pending_message", None) and getattr(self, "last_user", None):
                    # Truthful: the message did not reach the server. The draft is kept.
                    self.last_user.receipt.setText("Not sent · Retry below")
                    self.last_user.receipt.setProperty("failed", True)
                    self.last_user.receipt.show()
                self.status.setText(
                    "Couldn’t save or load this private conversation. Check your connection "
                    "and access, then retry. Contact support if this continues."
                )
                self.retry.show()
                return
            done(result["value"])

        timer.timeout.connect(lambda: finished({"error": True}))
        timer.start(30000)
        if not self.host.connected.enqueue("bud-chat-" + str(uuid4()), work, finished):
            finished({"error": True})

    def chat_rpc(self, action, params):
        if not self.bud.get("personal"):
            return self.service.rpc(action, params)
        return self.service.rpc(
            "personal_work",
            {
                "p_workspace": self.workspace,
                "p_bud": self.bud["id"],
                "p_action": "history" if action == "bud_conversation" else "append",
                "p_data": params,
            },
        )

    def missions(self, objective="", hours=24):
        from aedrova.desktop.personal_missions import Missions

        if self.current() and not self.busy and not self.job:
            panel = Missions(self, objective)
            panel.interval.setCurrentIndex(panel.interval.findData(hours))
            panel.exec()
            events = panel.data.get("events", []) if self.current() else []
            if events:
                latest = events[0]
                title = latest["body"].partition("\n")[0][:80]
                self.mission_note.setText("Latest mission  ·  " + title)
                self.mission_note.setToolTip(latest["body"])
            self.mission_note.setVisible(bool(events))
            panel.deleteLater()

    def load(self):
        self.status.setText("")
        self.set_loading(self.feed, True, "feed")

        def loaded(rows):
            self.set_loading(self.feed, False)
            self.history = rows
            self.loaded = True
            if self.bud.get("personal"):
                self.presence.setText("Available")
            from aedrova.desktop.bud_dms import remember

            if not self.bud.get("personal"):
                remember(self.host, self.bud["id"])
            self.render()
            if self.bud.get("personal"):
                self.waiting(False)
            else:
                self.composer.setEnabled(True)
            self.composer.editor.setFocus()
            if self.bud.get("personal"):
                if self.history and self.history[-1]["role"] == "user":
                    self.offer_retry()
                return
            self.offer_daily_update()
            if self.history and self.history[-1]["role"] == "user":
                self.reattach(self.history[-1])
            elif self.history and not self.task_view:
                self.restore_handoff()

        self.request(lambda: self.chat_rpc("bud_conversation", {"p_bud": self.bud["id"]}), loaded)

    def offer_retry(self):
        self.status.setText("Your last question is saved. Retry to get a reply.")
        self.retry.show()

    def reattach(self, question):
        """Follow the server task still working on an unanswered question, if there is one.

        Closing the chat only stops following a task, so on reopening its state and any
        pending approval come back instead of a Retry that would assign it a second time."""
        if self.tasks is None:

            def checked(tasks):
                self.tasks = tasks or False
                self.reattach(question)

            self.request(lambda: task_client(self.service), checked)
            return
        if not self.tasks:
            self.offer_retry()
            return
        tasks, workspace, bud = self.tasks, self.workspace, self.bud["id"]

        def find():
            try:
                for task in tasks.listing(workspace, bud):
                    if task.get("reply_to") == question["id"]:
                        if task.get("state") in TERMINAL:
                            return None
                        return tasks.get(task["id"])
            except Exception:  # noqa: BLE001 - Retry stays safe: the server reuses the task
                return None
            return None

        def found(detail):
            if not detail or not isinstance(detail.get("task"), dict):
                self.offer_retry()
                return
            self.follow(detail["task"], question)
            if self.task_view and not self.task_view.settled:
                self.task_view.apply(detail)
                self.stop.setVisible(self.task_view.cancellable())

        self.request(find, found)

    def restore_handoff(self):
        """On reopening, show the last answered task's hand-off again, already finished.

        Only a completed task with a hand-off or a note comes back; its reply is already in
        the history, so nothing reloads."""
        question = next((row for row in reversed(self.history) if row["role"] == "user"), None)
        if not question:
            return
        if self.tasks is None:

            def checked(tasks):
                self.tasks = tasks or False
                self.restore_handoff()

            self.request(lambda: task_client(self.service), checked)
            return
        if not self.tasks:
            return
        tasks, workspace, bud = self.tasks, self.workspace, self.bud["id"]

        def find():
            try:
                for task in tasks.listing(workspace, bud):
                    if task.get("reply_to") != question["id"]:
                        continue
                    if task.get("state") == "completed" and (
                        task.get("handoff") or task.get("handoff_note")
                    ):
                        return tasks.get(task["id"])
                    return None
            except Exception:  # noqa: BLE001 - the hand-off is optional; the chat still works
                return None
            return None

        def found(detail):
            task = detail.get("task") if isinstance(detail, dict) else None
            if (
                not isinstance(task, dict)
                or task.get("state") != "completed"
                or self.task_view
                or not self.history
                or self.history[-1]["role"] == "user"
            ):
                return
            self.follow(task, question, restored=True)
            self.task_view.apply(detail)

        self.request(find, found)

    def render(self):
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget() is getattr(self, "thinking", None):
                item.widget().hide()
            elif item.widget() is not self.task_view:
                item.widget().deleteLater()
        pending = getattr(self, "pending_message", None)
        visible = self.history[-100:] + (
            [
                {
                    "role": "user",
                    "body": pending["p_body"],
                    "pending": True,
                    "created_at": datetime.now().astimezone().isoformat(),
                }
            ]
            if pending
            else []
        )
        self.rows.setAlignment(
            Qt.AlignBottom if visible or not self.bud.get("personal") else Qt.AlignTop
        )
        previous = None
        last_role = None
        new_shown = False
        from aedrova.desktop.bud_reactions import timeline

        visible = timeline(visible)
        if hasattr(self, "preview_action"):
            self.latest_reply = next(
                (r["body"] for r in reversed(visible) if r["role"] == "assistant"), ""
            )
            self.preview_action.setVisible(bool(self.latest_reply))
        for row in visible:
            if row.get("created_at"):
                stamp = datetime.fromisoformat(
                    row["created_at"].replace("Z", "+00:00")
                ).astimezone()
                separator = companion.separator(stamp, previous)
                if separator:
                    self.rows.addWidget(separator, 0, Qt.AlignHCenter)
                previous = stamp
                if (
                    row["role"] == "assistant"
                    and not new_shown
                    and self.last_seen
                    and row.get("id") not in self.seen_ids
                    and row["created_at"] > self.last_seen
                ):
                    new_shown = True
                    self.rows.addWidget(companion.new_divider())
            widget = companion.Message(self, row)
            if last_role and last_role != row["role"] and not row.get("reaction"):
                widget.layout().setContentsMargins(4, 7, 4, 0)
            last_role = row["role"]
            if last_role == "user":
                self.last_user = widget
                if row.get("pending"):
                    widget.receipt.setText("Sending…")
                    widget.receipt.show()
            self.rows.addWidget(widget)
            if self.task_view and row.get("id") == self.task_question:
                self.rows.addWidget(self.task_view)
        if self.task_view and self.rows.indexOf(self.task_view) < 0:
            self.rows.addWidget(self.task_view)
        self.paint_paper(not visible)
        self.starting = not visible
        if not visible and not self.bud.get("personal"):
            self.rows.addWidget(self.first_run())
        elif not visible:
            welcome = QWidget()
            stack = QVBoxLayout(welcome)
            stack.setContentsMargins(12, 22, 12, 18)
            stack.setSpacing(14)
            stack.addWidget(companion.avatar(self.bud, 140), 0, Qt.AlignHCenter)
            stack.addWidget(
                companion.caption("Hi, I’m " + self.bud["name"] + ".", "name"), 0, Qt.AlignHCenter
            )
            note = companion.caption(MODES[self.selector.mode].summary, "quiet")
            note.setWordWrap(True)
            note.setAlignment(Qt.AlignHCenter)
            stack.addWidget(note)
            for suggestion in MODES[self.selector.mode].prompts:
                choice = button(suggestion, role="outline")
                choice.clicked.connect(lambda _, q=suggestion: self.composer.editor.setPlainText(q))
                stack.addWidget(choice, 0, Qt.AlignHCenter)
            self.rows.addWidget(welcome)
        self.scroll_to_end()

    def paint_paper(self, empty):
        """Monochrome: no coloured wash behind a conversation that has not started."""
        self.main.setStyleSheet("")

    def first_run(self):
        """A first conversation: the Bud introduces itself in bubbles, not a settings page.

        These lines are product copy shown before any history exists; none is saved."""
        from aedrova.dots.roles import purpose_from

        page = QWidget()
        stack = QVBoxLayout(page)
        stack.setContentsMargins(4, 8, 4, 12)
        stack.setSpacing(10)
        purpose = " ".join(str(purpose_from(self.bud.get("role")) or "").split())
        for text in (
            "Hi, I’m " + self.bud["name"] + ".",
            purpose or "Ask me a question, or work through an idea together.",
        ):
            stack.addWidget(companion.Message(self, {"role": "assistant", "body": text}))
        holder = QHBoxLayout()
        holder.setContentsMargins(4, 0, 4, 0)
        holder.addWidget(self.first_run_card(), 1)
        holder.setAlignment(Qt.AlignLeft)
        stack.addLayout(holder)
        chips = QHBoxLayout()
        chips.setContentsMargins(4, 4, 4, 0)
        for suggestion in ("What can you help me with?", "How should I work with you?"):
            choice = button(suggestion, role="outline")
            choice.clicked.connect(lambda _, q=suggestion: self.composer.editor.setPlainText(q))
            chips.addWidget(choice)
        chips.addStretch()
        stack.addLayout(chips)
        return page

    def first_run_card(self):
        """What access means, before any app is connected. Connecting stays optional."""
        card = QFrame()
        card.setObjectName("Sources")
        card.setAccessibleName("Optional: connect apps")
        column = QVBoxLayout(card)
        column.setContentsMargins(16, 14, 16, 14)
        column.setSpacing(6)
        column.addWidget(companion.caption("Optional · Connect apps", "byline"))
        connected = [
            c for c in (self.bud.get("connections") or ()) if c.get("status") == "Connected"
        ]
        text = (
            "Choose which apps " + self.bud["name"] + " can read. You can disconnect them anytime."
        )
        if connected:
            text = (
                self.bud["name"]
                + " has "
                + str(len(connected))
                + " connected app"
                + ("s" if len(connected) != 1 else "")
                + ". Manage them any time."
            )
        note = companion.caption(text, "quiet")
        note.setWordWrap(True)
        note.setMaximumWidth(388)
        note.setMinimumHeight(note.heightForWidth(388))
        column.addWidget(note)
        choose = button("Choose apps", "Choose apps for " + self.bud["name"], "outline")
        choose.clicked.connect(self.configure)
        column.addWidget(choose, 0, Qt.AlignLeft)
        card.setMaximumWidth(420)
        return card

    def public_search(self):
        if "research" not in self.bud["skills"]:
            self.status.setText("Enable Research under + → Skills.")
            return
        from PySide6.QtWidgets import QInputDialog

        from aedrova.desktop.bud_web import PREFIX, public_topic

        topic = self.composer.editor.toPlainText().strip()
        if not topic:
            topic, accepted = QInputDialog.getText(
                self, "Research public sources", "What public topic should I look up?"
            )
            if not accepted:
                return
        if not self.current():
            return
        if not public_topic(topic):
            self.status.setText("Use up to 160 public characters without links or credentials.")
            return
        self.send(PREFIX + topic.strip())

    def web_event(self, job, event):
        if self.current() and self.job is job and not job.runner.cancelled.is_set():
            if event["status"] == "Searching":
                self.thinking.source(event)
                self.expression("researching")
            self.latest_search = event
            self.activity.update_source(event)

    def send(self, text):
        text = text.strip()
        if (
            not self.current()
            or not self.loaded
            or self.busy
            or self.job
            or self.task_running()
            or not text
            or self.unsaved_reply
            or getattr(self, "pending_message", None)
        ):
            return
        if len(text) > 20000:
            self.status.setText("Keep your message under 20,000 characters.")
            return
        from aedrova.security.credentials import credential_rules

        if credential_rules(text.encode()):
            self.status.setText("Remove credentials before sending this message.")
            return
        if self.bud.get("personal"):
            switch = switch_request(text)
            if switch:
                self.composer.clear_submission(text)
                self.selector.choose(switch)
                return
        self.pending_message = {
            "p_id": str(uuid4()),
            "p_bud": self.bud["id"],
            "p_body": text,
        }
        if self.bud.get("personal"):
            self.pending_message["specialist"] = self.selector.mode
        editor = self.composer.editor
        self.fly_from = (
            None
            if self.host.reduced_motion or not self.isVisible()
            else QRect(editor.mapTo(self, QPoint(0, 0)), editor.size())
        )
        self.composer.clear_submission(text)
        self.render()
        self.save_question()

    def save_question(self):
        message = self.pending_message
        self.status.setText("" if self.bud.get("personal") else "Sending…")

        def saved(row):
            if self.bud.get("personal"):
                row.setdefault("specialist", message["specialist"])
            self.history.append(row)
            self.pending_message = None
            if not self.bud.get("personal"):
                self.render()
            self.answer(row)

        self.request(lambda: self.chat_rpc("append_bud_message", message), saved)

    def retry_request(self):
        if self.busy or self.job or self.task_running():
            return
        if self.unsaved_reply:
            self.save_answer(self.unsaved_reply)
        elif getattr(self, "pending_message", None):
            self.save_question()
        elif self.history and self.history[-1]["role"] == "user":
            self.answer(self.history[-1])
        else:
            self.load()

    def answer(self, question):
        self.waiting(True)
        self.retry.hide()
        if self.bud.get("personal"):
            self.turn_mode = self.mode_for_reply(question)
        if getattr(self, "last_user", None):
            self.last_user.receipt.setText("Sent")
            self.last_user.receipt.show()
        if self.bud.get("personal"):
            self.rows.removeWidget(self.thinking)
            self.rows.addWidget(self.thinking, 0, Qt.AlignLeft)
            self.rows.setAlignment(Qt.AlignBottom)
            self.activity.hide()
            self.activity.deleteLater()
            self.activity = companion.Activity(self)
            column = self.main.layout()
            column.insertWidget(column.indexOf(self.mission_note), self.activity)
        self.expression("thinking")
        self.status.setText("" if self.bud.get("personal") else self.bud["name"] + " is thinking…")
        include_workspace = self.workspace_context.isChecked()
        self.workspace_context.setChecked(False)
        if self.bud.get("personal"):
            self.reply_source = self.source.currentData()
            if self.reply_source:
                self.expression("researching")
            self.source.setCurrentIndex(0)
        if self.bud.get("personal"):
            from aedrova.desktop.bud_watch import handle

            if handle(self, question):
                return
            from aedrova.desktop.bud_web import PREFIX, PublicSearch, public_topic, search_request

            topic = search_request(question["body"])
            if question["body"].startswith(PREFIX):
                topic = question["body"][len(PREFIX) :]
            if topic is not None:
                if "research" not in self.bud["skills"] or not public_topic(topic):
                    self.waiting(False)
                    self.thinking.hide()
                    self.status.setText(
                        "Enable Research and use a short public topic without private details."
                    )
                    return

                def verified(profile):
                    if (
                        profile["id"] != self.bud["id"]
                        or profile["revision"] != self.bud["version"]
                        or "research" not in profile["settings"]["capabilities"]
                    ):
                        self.expression("waiting")
                        self.status.setText("Reopen your Bud and check Research under + → Skills.")
                        return
                    self.start_reply(PublicSearch(topic, self.turn_mode), question)

                self.request(
                    lambda: self.service.rpc("personal_bud", {"p_workspace": self.workspace}),
                    verified,
                )
                return
        if self.tasks is None:

            def checked(tasks):
                self.tasks = tasks or False
                self.answer_with(question, include_workspace)

            self.request(lambda: task_client(self.service), checked)
        else:
            self.answer_with(question, include_workspace)

    def answer_with(self, question, include_workspace):
        if self.tasks and len(question["body"]) <= REQUEST_LIMIT:
            self.answer_as_task(question)
        else:
            self.answer_locally(question, include_workspace)

    def answer_as_task(self, question):
        """Hand the question to the server; the reply arrives with the saved conversation."""
        tasks, bud = self.tasks, self.bud["id"]
        self.waiting(True)
        self.retry.hide()

        def create():
            try:
                task = tasks.create(self.workspace, bud, question["body"], question["id"])
                return {"task": task}
            except Exception as error:
                if getattr(error, "status", None) == 404 and not tasks.enabled():
                    return {"off": True}  # the server switched tasks off: answer here
                return {"error": str(error)}

        def created(result):
            if result.get("off"):
                self.tasks = False
                self.answer_locally(question, False)
                return
            if "error" in result:
                self.status.setText(
                    result["error"]
                    or "Couldn’t reach " + self.bud["name"] + ". Your question is saved. Retry."
                )
                self.retry.show()
                return
            self.follow(result["task"], question)

        self.request(create, created)

    def follow(self, task, question, *, restored=False):
        if self.task_view:
            self.task_view.stop()
            self.rows.removeWidget(self.task_view)
            self.task_view.deleteLater()
        view = BudTaskView(self.tasks, task, self.bud, interval=POLL_INTERVAL)
        self.task_view, self.task_question = view, question["id"]
        view.settled_signal.connect(lambda task, v=view: self.task_settled(v, task))
        view.changed.connect(lambda _state, v=view: self.task_changed(v))
        view.changed.connect(lambda state, v=view: self.task_read(v, state))
        view.changed.connect(
            lambda state, v=view: bud_task_state(self.host, self.bud, v.task, state)
        )
        view.build_requested.connect(lambda text: build_handoff(self.host, text))
        view.ask_requested.connect(self.ask_handoff)
        self.status.setText("")
        self.stop.setEnabled(True)
        self.stop.setVisible(view.cancellable())
        self.waiting(False)
        self.render()
        if view.settled and not restored:
            self.task_settled(view, view.task)

    def ask_handoff(self, bud_id, text):
        """Open the other Bud's chat with the request in its composer; the person sends it."""
        if not self.current():
            return
        open_bud_chat(self.host, bud_id)
        chat = getattr(self.host, "bud_chat", None)
        if chat is self or not chat or chat.closed or chat.bud["id"] != bud_id:
            return
        chat.composer.editor.setPlainText(text)
        chat.composer.editor.moveCursor(QTextCursor.MoveOperation.End)

    def task_read(self, view, state):
        """A server task starting work is the real signal that the Bud has the message."""
        user = getattr(self, "last_user", None)
        if view is self.task_view and user and state in ("planning", "running"):
            if not user.receipt.text().startswith("Read"):
                stamp = datetime.now().strftime("%I:%M %p").lstrip("0")
                user.receipt.setText("Read " + stamp)
                user.receipt.show()

    def task_changed(self, view):
        if view is not self.task_view or not self.current():
            return
        self.stop.setVisible(view.cancellable())
        self.scroll_to_end()

    def scroll_to_end(self):
        bar = self.feed.verticalScrollBar()
        if getattr(self, "starting", False):
            # A conversation that has not started reads from its top.
            QTimer.singleShot(0, bar, lambda: bar.setValue(0))
            return
        # Tied to the scrollbar, so Qt drops it if the chat closes first.
        QTimer.singleShot(0, bar, lambda: bar.setValue(bar.maximum()))
        QTimer.singleShot(60, bar, lambda: bar.setValue(bar.maximum()))

    def task_settled(self, view, task):
        """Following ended. A blocked task can still be stopped; anything else is final."""
        if view is not self.task_view or not self.current():
            return
        self.stop.setVisible(view.cancellable())
        if task.get("state") == "completed" and not view.lost:
            self.load()
            return
        self.retry.show()
        self.waiting(False)

    def answer_locally(self, question, include_workspace):
        self.waiting(True)

        def ready(service):
            if not self.current():
                service.close_context()
                return
            job = QueryJob(
                service,
                self.workspace,
                "",
                question["body"],
                binding(self.host).get("provider", "codex"),
                bud=(
                    dict(
                        self.bud,
                        specialist=self.turn_mode,
                        read_source=getattr(self, "reply_source", None),
                    )
                    if self.bud.get("personal")
                    else self.bud
                ),
                private_history=list(self.history),
                include_workspace=include_workspace,
            )
            self.start_reply(job, question)

        self.request(self.service.fork_for_context, ready)

    def start_reply(self, job, question):
        if self.bud.get("personal"):
            job.signals.live.connect(lambda event: self.web_event(job, event))
        if True:

            def reading():
                if not self.current() or self.job is not job or job.runner.cancelled.is_set():
                    return
                self.rows.removeWidget(self.thinking)
                self.rows.addWidget(self.thinking, 0, Qt.AlignLeft)
                self.last_user.receipt.setText(
                    "Read " + datetime.now().strftime("%I:%M %p").lstrip("0")
                )
                self.last_user.receipt.show()
                self.scroll_to_end()

                def typing():
                    if (
                        self.current()
                        and self.job is job
                        and self.reply_preview is None
                        and not job.runner.cancelled.is_set()
                    ):
                        self.thinking.begin(question["body"])
                        if self.bud.get("personal") and self.activity.items:
                            self.thinking.source(self.latest_search)
                        self.scroll_to_end()

                QTimer.singleShot(160, self, typing)

            job.signals.started_reading.connect(reading)
        self.job = job
        self.reply_preview = None
        self.work_notes.clear()
        if not self.bud.get("personal"):
            self.work_notes.record("Preparing response")
        self.waiting(True)
        self.stop.show()
        job.signals.reply.connect(lambda text: self.preview_reply(job, text))
        job.signals.progress.connect(lambda text: self.show_work(job, text))
        job.signals.finished.connect(
            lambda result: self.answered(question, result) if self.job is job else None
        )
        QThreadPool.globalInstance().start(job)

    def show_work(self, job, text):
        if (
            self.current()
            and self.job is job
            and self.reply_preview is None
            and not job.runner.cancelled.is_set()
        ):
            if not self.bud.get("personal"):
                self.work_notes.record(text)

    def preview_reply(self, job, text):
        if not self.current() or self.job is not job or job.runner.cancelled.is_set():
            return
        from aedrova.desktop.bud_reactions import split_reaction

        _, text = split_reaction(text)
        if self.reply_preview is None:
            self.work_notes.clear()
            self.thinking.hide()
            self.reply_preview = companion.Message(self, dict(role="assistant", body=text))
            self.rows.addWidget(self.reply_preview)
        else:
            self.reply_preview.set_message(text)
        bar = self.feed.verticalScrollBar()
        if bar.maximum() - bar.value() < 90:
            self.scroll_to_end()
        self.expression("working")
        self.status.setText("" if self.bud.get("personal") else "Replying…")

    def answered(self, question, result):
        cancelled = self.job.runner.cancelled.is_set()
        self.job = None
        if not isValid(self):
            return
        self.stop.hide()
        self.work_notes.clear()
        if not self.current():
            return
        self.waiting(False)
        self.thinking.hide()
        if self.bud.get("personal"):
            self.activity.finish(
                "Stopped" if cancelled else "Unavailable" if result.get("error") else "Ended"
            )
        if cancelled or result.get("error"):
            self.expression("waiting")
            self.render()
            self.status.setText("Reply stopped." if cancelled else result["text"])
            self.retry.show()
            return
        self.unsaved_reply = {
            "p_id": str(uuid4()),
            "p_bud": self.bud["id"],
            "p_body": result["text"],
            "p_reply_to": question["id"],
        }
        if self.bud.get("personal"):
            self.unsaved_reply["specialist"] = self.turn_mode
        self.save_answer(self.unsaved_reply)

    def save_answer(self, message):
        def saved(row):
            self.expression("completed")
            self.unsaved_reply = None
            self.history.append(row)
            self.seen_ids.add(row.get("id"))
            self.status.setText("")
            self.waiting(False)
            self.render()
            self.composer.editor.setFocus()

        self.request(lambda: self.chat_rpc("append_bud_message", message), saved)

    def cancel(self):
        if self.job:
            self.job.runner.cancel()
            if self.bud.get("personal"):
                self.thinking.hide()
                self.activity.finish("Stopped")
                self.stop.hide()
                self.status.setText("Stopping…")
        if self.task_view and self.task_view.cancellable():
            self.stop.setEnabled(False)
            self.task_view.cancel(lambda _result: self.stop.setEnabled(True))

    def shutdown(self, *_):
        if self.closed:
            return
        self.closed = True
        self.work_notes.clear()
        self.host.account_dialog.session_closed.disconnect(self.reject)
        timer = getattr(self, "request_timer", None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()
            self.request_timer = None
        self.set_loading(self.feed, False)
        self.guard.stop()
        if self.rail is not None:
            self.rail.shutdown()
        if self.monitor_dialog is not None and not self.monitor_dialog.closed:
            self.monitor_dialog.reject()
        if self.profile_dialog is not None and not self.profile_dialog.closed:
            self.profile_dialog.reject()
        if self.task_view:
            # Closing the chat stops following the task; the task itself keeps running.
            self.task_view.stop()
            self.rows.removeWidget(self.task_view)
            self.task_view.deleteLater()
            self.task_view = None
        self.cancel()
        companion.write_mark(self.host, self.bud["id"], self.history)
        self.history.clear()
        self.composer.clear()
        self.unsaved_reply = None
        self.pending_message = None
        self.render()


def build_handoff(window, text):
    """Open the build dialog with a Bud's hand-off request. It never starts a build.

    With background builds on, a named request would start a run at once, so the dialog
    opens without one and the request is placed in it for the person to review."""
    from aedrova.desktop import builds

    text = text[:REQUEST_LIMIT]
    existing = getattr(window, "build_dialog", None)
    if existing and existing.clarification and existing.workspace == window.workspace_id:
        # The open build is asking a question; the request would be dropped, so say so.
        builds.open_build(window)
        window.notify("Finish the open build first, then try again.")
        return
    if not binding(window).get("background_build"):
        builds.open_build(window, task=text)
        return
    if not builds.open_build(window):
        return
    dialog = getattr(window, "build_dialog", None)
    if dialog and not dialog.pending and not dialog.clarification:
        dialog.request.setPlainText(text)
        dialog.request_toggle.setChecked(True)


def open_bud_chat(window, bud_id, embedded=True):
    if not window.current_user() or not window.connected or not window.connected.active:
        window.notify("Sign in to talk privately with a Bud.")
        return
    bud = next(
        (
            r
            for r in window.account_dialog.snapshot.get("dots", [])
            if r["id"] == bud_id and r["workspace_id"] == window.workspace_id
        ),
        None,
    )
    if not bud:
        window.notify("This Bud is no longer available in your workspace.")
        return
    from aedrova.desktop.bud_dms import remember

    remember(window, bud_id)
    existing = getattr(window, "bud_chat", None)
    if existing and not existing.closed:
        if existing.bud["id"] == bud_id and existing.current():
            if existing.embedded:
                from aedrova.desktop.bud_shell import show_shell

                show_shell(window, existing)
            existing.show()
            existing.raise_()
            existing.composer.editor.setFocus()
            return
        if getattr(existing, "shell", None) is not None:
            existing.shell = None  # switching Buds keeps the shell page open
        existing.reject()
    if not embedded:
        window.bud_chat = BudChat(window, bud)
        window.bud_chat.open()
        return
    from aedrova.desktop.bud_shell import show_shell

    window.bud_chat = BudChat(window, bud, embedded=True)
    show_shell(window, window.bud_chat)
