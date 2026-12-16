"""Chat actions and shared collaboration surfaces; transport stays off the UI thread."""

import http.client
import math
import re
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from PySide6.QtCore import QEvent, QObject, QPointF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QIcon,
    QImageReader,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
)
from shiboken6 import isValid

from aedrova.desktop.controls import AppDialog, AppMenu, ChoiceBox
from aedrova.desktop.conversation import SafeDocument
from aedrova.desktop.dialogs import button, label

INVENTORY_PATIENCE = 20  # seconds before a silent request is asked again
INVENTORY_KEPT = 40


class TypingBubble(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("TypingBubble")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(11, 5, 36, 5)
        self.caption = label("", "muted")
        layout.addWidget(self.caption)
        self.phase = 0
        self.animation = QTimer(self)
        self.animation.setInterval(45)
        self.animation.timeout.connect(self.advance)
        self.hide()

    def text(self):
        return self.accessibleName()

    def setText(self, text):  # noqa: N802
        self.caption.setText(text.removesuffix("…"))
        self.setAccessibleName(text)
        self.setVisible(bool(text))
        self.sync_motion()

    def sync_motion(self):
        if self.isVisible() and not QApplication.instance().property("reduceMotion"):
            if not self.animation.isActive():
                self.animation.start()
        else:
            self.animation.stop()
            self.phase = 0
            self.update()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.sync_motion()

    def hideEvent(self, event):  # noqa: N802
        self.animation.stop()
        super().hideEvent(event)

    def advance(self):
        self.phase = (self.phase + 1) % 24
        self.update()

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        from aedrova.desktop.theme import LIGHT

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(LIGHT.accent))
        for index in range(3):
            offset = (
                max(0, math.sin((self.phase - index * 3) * math.tau / 24)) * 4
                if self.animation.isActive()
                else 0
            )
            painter.drawEllipse(
                QPointF(self.width() - 27 + index * 8, self.height() / 2 - offset), 2, 2
            )


def availability_label(value):
    return {
        "online": "Online",
        "away": "Away",
        "busy": "Do not disturb",
        "offline": "Offline",
    }.get(value, "Offline")


def presence_icon(value):
    """Filled availability indicators; Offline stays an unmistakable hollow ring."""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = QColor(
        {"online": "#238850", "away": "#B57A12", "busy": "#D54A50"}.get(value, "#87919D")
    )
    painter.setPen(QPen(color, 3))
    painter.setBrush(color if value in ("online", "away", "busy") else Qt.BrushStyle.NoBrush)
    painter.drawEllipse(5, 5, 22, 22)
    if value == "busy":
        painter.setPen(QPen(QColor("white"), 3))
        painter.drawLine(10, 16, 22, 16)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def snippet(body):
    body = re.sub(r"<@(?:dot:|ai:)?([a-f0-9-]{36})\|([^>\n]{1,80})>", lambda m: "@" + m[2], body)
    document = SafeDocument()
    from html import escape

    document.setMarkdown(escape(body, quote=False))
    return " ".join(document.toPlainText().split())[:190]


def message_link(workspace, channel, message):
    return f"aedrova://chat/{workspace}/{channel}/{message}"


class ChatPanel(AppDialog):
    """One searchable surface for activity, saved content, files and workspace search."""

    def __init__(self, owner, section, channel=None):
        super().__init__(owner.window)
        self.owner, self.section, self.channel = owner, section, channel
        self.empty_spot = None  # the Files tab adds one
        self.generation = 0
        self.setWindowTitle(
            {
                "search": "Search your workspace",
                "saved": "Saved for later",
                "pinned": "Pinned messages",
                "files": "Workspace files",
                "activity": "Activity",
                "recent": "Recent activity",
                "people": "People & presence",
            }[section]
        )
        if section == "people" and channel:
            self.setWindowTitle("People in this conversation")
        self.resize(760, 620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(16)
        layout.addWidget(label(self.windowTitle(), "title"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search messages, people, channels and files…")
        self.search.setAccessibleName("Search workspace")
        if section == "people":
            self.search.setAccessibleName("Find people")
        layout.addWidget(self.search)
        self.notice = label("", "muted", wrap=True)
        layout.addWidget(self.notice)
        self.results = QListWidget()
        self.results.setObjectName("ChatResults")
        self.results.setAccessibleName(
            {
                "files": "Shared files",
                "people": "People",
                "search": "Search results",
                "saved": "Saved messages",
                "pinned": "Pinned messages",
                "activity": "Activity",
                "recent": "Recent activity",
            }[section]
        )
        self.results.setSpacing(6)
        self.results.setIconSize(QSize(16, 16))
        self.results.setWordWrap(True)
        self.results.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.itemActivated.connect(self.open_item)
        self.results.itemClicked.connect(self.open_item)
        layout.addWidget(self.results, 1)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.load)
        self.search.textChanged.connect(lambda: self.timer.start())
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(5000)
        self.refresh_timer.timeout.connect(self.load)
        if section in ("activity", "people", "recent"):
            self.refresh_timer.start()
        self.finished.connect(lambda _: self.timer.stop())
        self.finished.connect(lambda _: self.refresh_timer.stop())
        account = getattr(owner.window, "account_dialog", None)
        if account is not None:
            account.operation_failed.connect(self.load_failed)
        QTimer.singleShot(0, self.load)

    def load_failed(self):
        if not isValid(self):
            return
        self.generation += 1
        self.set_loading(self.results, False)
        self.results.clear()
        self.notice.setText("Could not refresh this view. Check your access and try again.")

    def reject(self):

        if self.isWindow():
            super().reject()

    def load(self):
        if not isValid(self) or not self.isVisible():
            return
        self.generation += 1
        generation = self.generation
        self.notice.clear()

        known = self.owner.known_inventory(self.search.text(), self.section, self.channel)
        cached = known or self.owner.local_inventory(self.search.text(), self.section, self.channel)
        if known is not None or any(cached.get(key) for key in ("messages", "channels", "people")):
            self.loaded(cached)
            if known is None:
                self.notice.setText("Updating results…")
        else:
            self.results.show()
            self.set_loading(self.results, True, "feed")
            self.results.clear()
        self.owner.inventory(
            self.search.text(),
            self.section,
            self.channel,
            lambda data: (
                self.loaded(data)
                if isValid(self) and generation == self.generation and self.isVisible()
                else None
            ),
        )

    def loaded(self, data):
        self.set_loading(self.results, False)
        self.results.clear()
        if data.get("setup_required"):
            self.notice.setText(
                "Chat collaboration needs the latest Supabase migration. "
                "Existing conversations remain available."
            )
            return
        if self.section in ("search", "people"):
            for person in data.get("people", []):
                self.add(
                    f"{person['display_name']} · {availability_label(person.get('availability'))}\n"
                    f"{person.get('status_emoji') or ''} "
                    f"{person.get('status') or person.get('role', 'Member').capitalize()}".strip(),
                    {"person": person},
                )
        if self.section == "search":
            for channel in data.get("channels", []):
                self.add(
                    f"{'🔒' if channel.get('private') else '#'} {channel['name']}\n"
                    f"{channel.get('topic') or 'Conversation'}",
                    {"channel": channel["id"]},
                )
        if self.section != "people":
            for message in data.get("messages", []):
                prefix = (message.get("notification") or "").capitalize()
                unseen = (
                    " · New" if self.section == "activity" and not message.get("seen_at") else ""
                )
                when = message["created_at"].replace("T", " ")[:16]
                if self.section == "files" and message.get("filename"):
                    # The name is what you are looking for, so it comes first.
                    text = (
                        f"{message['filename']}\n"
                        f"{message['author']} · #{message['channel']} · {when}"
                    )
                else:
                    shown = message.get("filename") or snippet(message["body"])
                    text = (
                        f"{prefix}{unseen}   {message['author']} · {when}\n"
                        f"#{message['channel']} · {shown}"
                    )
                self.add(text.strip(), {"message": message})
        empty = "Nothing here yet."
        if self.section == "files":
            empty = (
                "No file matches that search."
                if self.search.text().strip()
                else "No files shared yet. Attach one from the message box."
            )
        self.notice.setText(
            f"{self.results.count()} results · Click to open" if self.results.count() else empty
        )
        if self.section == "files":
            self.results.setVisible(bool(self.results.count()))
            if self.empty_spot is not None:
                self.empty_spot.setVisible(
                    not self.results.count() and not self.search.text().strip()
                )

    def add(self, text, value):
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, value)
        item.setToolTip(text)
        if "person" in value:
            item.setIcon(presence_icon(value["person"].get("availability")))
        self.results.addItem(item)

    def open_item(self, item):
        data = item.data(Qt.ItemDataRole.UserRole)
        if "person" in data:
            self.owner.profile(data["person"])
        elif "channel" in data:
            self.owner.window.switch_channel(data["channel"])
            self.accept()
        else:
            message = data["message"]
            if self.section == "files":
                self.owner.open_attachment(message["attachment_id"], message["filename"])
            else:
                self.owner.open_message(message)
                self.accept()


class Collaboration(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.data = {}
        self.avatar_images = {}
        self.avatar_pending = set()
        self.avatar_failed = set()
        for view in (window.messages, window.thread_messages):
            view.avatar_images = self.avatar_images
            view.avatar_paths = {}
        from aedrova.desktop.attachment_previews import AttachmentPreviews

        self.previews = AttachmentPreviews(
            window, self.connected, lambda: self.dictation_scope(window.composer)
        )
        self.manual_unread = set()
        self.dialogs = []
        self.local_saved = set()
        self.last_typing = 0
        self.typing_channel = None
        self.last_heartbeat = 0
        self.channel_seen = None
        self.notification_ids = set()
        self.pending_link = None
        self.scope_workspace = None
        self.allowed_channels = set()
        self.inventory_known = {}
        self.inventory_waiting = {}
        self.listening_to = None

        for title, section in [("Activity", "activity"), ("Saved", "saved")]:
            control = button(title, role="outline")
            control.clicked.connect(lambda checked=False, s=section: self.panel(s))
            window.workspace_tools_layout.addWidget(control)
            if section == "activity":
                self.activity_button = control
        self.more_button = button("", "More chat tools", "tab")
        self.more_button.setObjectName("MoreChatTools")
        self.more_button.setFixedWidth(44)
        self.more_button.setToolTip("More chat tools")
        from aedrova.desktop.icons import assign

        assign(self.more_button, "more_chat")
        self.more_button.setIconSize(QSize(18, 18))
        self.more_button.clicked.connect(self.menu)
        window.primary_tabs_layout.addWidget(self.more_button)
        self.typing_label = TypingBubble()
        window.composition.insertWidget(0, self.typing_label, alignment=Qt.AlignmentFlag.AlignLeft)
        self.peer_agent_activity = TypingBubble()
        window.composition.insertWidget(
            0, self.peer_agent_activity, alignment=Qt.AlignmentFlag.AlignLeft
        )
        self.thread_agent_activity = TypingBubble()
        window.thread_composition.insertWidget(
            0, self.thread_agent_activity, alignment=Qt.AlignmentFlag.AlignLeft
        )
        from aedrova.desktop.channel_tasks import ChannelTaskStrip

        self.task_strip = ChannelTaskStrip()
        window.composition.insertWidget(0, self.task_strip)
        self.thread_task_strip = ChannelTaskStrip()
        window.thread_composition.insertWidget(0, self.thread_task_strip)
        self.task_client = None  # (service, TaskClient), rebuilt when the account changes
        self.typing_expiry = QTimer(self)
        self.typing_expiry.setSingleShot(True)
        self.typing_expiry.setInterval(8000)
        self.typing_expiry.timeout.connect(lambda: self.typing_label.setText(""))
        for view in (window.messages, window.thread_messages):
            view.action_requested.connect(lambda a, i, v=view: self.action(a, i, view=v))
            view.link_requested.connect(self.preview_link)
            view.files_dropped.connect(lambda paths, v=view: self.drop_files(paths, v))
        for composer in (window.composer, window.thread_composer):
            composer.edit_submitted.connect(self.save_edit)
            composer.edit_last_requested.connect(lambda c=composer: self.edit_latest(c))
            from aedrova.desktop.voice_messages import VoiceMessage

            composer.dictation = VoiceMessage(
                composer,
                lambda c=composer: self.dictation_scope(c),
                lambda name, data, parent, completed, cancelled: bool(
                    self.connected()
                    and self.connected().upload(
                        name,
                        parent=parent,
                        voice_data=data,
                        completed=completed,
                        cancelled=cancelled,
                    )
                ),
            )
            attach = button("＋", "Attach files or images", "icon")
            attach.setFixedSize(30, 29)
            attach.clicked.connect(lambda checked=False, c=composer: self.attach(c))
            composer.layout().itemAt(composer.layout().count() - 1).layout().insertWidget(0, attach)
            from aedrova.desktop.agent_permissions import change

            composer.permissions.currentIndexChanged.connect(
                lambda _index, c=composer: change(window, c.permissions.currentData())
            )
            composer.editor.textChanged.connect(lambda c=composer: self.typing(c))
            # Dropped, pasted and chosen files wait on the composer until Send.
            composer.publisher = lambda path, c=composer: self.draft_publisher(path, c)
            more = button("", "More message tools", "icon")
            more.setFixedSize(30, 29)
            more.setToolTip("More message tools")
            assign(more, "more_chat")
            more.clicked.connect(lambda checked=False, c=composer, b=more: self.composer_menu(c, b))
            composer.layout().itemAt(composer.layout().count() - 1).layout().insertWidget(3, more)
        self.shortcut = QShortcut(QKeySequence("Ctrl+F"), window)
        self.shortcut.activated.connect(window.open_switcher)
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.pulse)
        self.timer.start()
        from aedrova.desktop.appfilters import install

        install(self, self.read_pointer)
        self.pointer = None
        self.last_input = time.monotonic()
        self.last_availability = "online"

    def read_pointer(self):
        """Stand-in for input events, while application filters are paused."""
        from PySide6.QtGui import QCursor

        position = QCursor.pos()
        if position != self.pointer:
            self.pointer = position
            self.last_input = time.monotonic()

    def eventFilter(self, watched, event):
        if event.type() in (
            QEvent.Type.KeyPress,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseMove,
        ):
            self.last_input = time.monotonic()
        return False

    def connected(self):
        return (
            self.window.connected
            if self.window.connected and self.window.connected.active
            else None
        )

    def request(self, action, data, done=None):
        connected = self.connected()
        if not connected:
            self.window.notify("Sign in to use shared collaboration tools.")
            return
        service = connected.account.service
        if getattr(service, "collaboration_available", None) is False:
            self.window.notify("Run the chat collaboration SQL migration, then restart Aedrova.")
            return
        connected.enqueue(
            ("chat", action, str(data)),
            lambda: service.rpc("chat_action", {"p_action": action, "p_data": data}),
            lambda result: self.completed(action, result, done),
        )

    def completed(self, action, result, done):
        connected = self.connected()
        if connected:
            connected.last_view = None
        if action not in ("typing", "heartbeat", "profile", "seen"):
            self.window.notify("Updated.")
        if done:
            done(result)

    def inventory_key(self, query, section, channel):
        return ("inventory", self.window.workspace_id, query, section, channel)

    def known_inventory(self, query, section, channel):
        """The last answer for this exact request, to show while a fresh one is fetched."""
        return self.inventory_known.get(self.inventory_key(query, section, channel))

    def forget_inventory(self):
        self.inventory_known.clear()
        self.inventory_waiting.clear()

    def inventory(self, query, section, channel, done):
        self.request_inventory(query, section, channel, done, urgent=True)

    def request_inventory(self, query, section, channel, done, *, urgent):
        connected = self.connected()
        if not connected:
            done(self.local_inventory(query, section, channel))
            return
        service, workspace = connected.account.service, self.window.workspace_id
        if not hasattr(service, "chat_inventory"):
            done({"setup_required": True})
            return
        if connected.account is not self.listening_to:
            # A failed request never calls back, so do not keep waiting for it.
            self.listening_to = connected.account
            connected.account.operation_failed.connect(self.inventory_waiting.clear)
        key = self.inventory_key(query, section, channel)
        waiting = self.inventory_waiting.get(key)
        if waiting is not None and time.monotonic() - waiting[0] < INVENTORY_PATIENCE:
            waiting[1].append(done)  # one request, everyone who asked gets the answer
            return
        listeners = [done]
        self.inventory_waiting[key] = (time.monotonic(), listeners)

        def completed(data):
            self.inventory_waiting.pop(key, None)
            if not self.connected() or self.window.workspace_id != workspace:
                return
            if not data.get("setup_required"):
                self.inventory_known[key] = data
                while len(self.inventory_known) > INVENTORY_KEPT:
                    self.inventory_known.pop(next(iter(self.inventory_known)))
            for listener in listeners:
                listener(data)

        queued = connected.enqueue(
            key,
            lambda: service.chat_inventory(workspace, query, section, channel),
            completed,
            priority=urgent,  # someone is looking at an empty list
        )
        if queued is None:
            self.inventory_waiting.pop(key, None)

    def prefetch(self, channel):
        """Files and People are asked for early, so their tabs open with something in them."""
        for section, where in (("files", None), ("people", channel)):
            self.request_inventory("", section, where, lambda data: None, urgent=False)

    def local_inventory(self, query, section, channel):
        rows = []
        workspace = next(
            (w for w in self.window.store.workspaces if w.id == self.window.workspace_id), None
        )
        if not workspace:
            return {"messages": [], "channels": [], "people": []}
        for c in workspace.channels:
            if channel and c.id != channel:
                continue
            for root in c.messages:
                for m in [root, *root.replies]:
                    if m.unsent or query.casefold() not in (m.body + m.attachment).casefold():
                        continue
                    if (
                        section == "saved"
                        and not m.saved
                        or section == "pinned"
                        and not m.pinned
                        or section == "files"
                        and not m.attachment
                    ):
                        continue
                    if section in ("people", "activity"):
                        continue
                    rows.append(
                        {
                            "id": m.id,
                            "body": m.body,
                            "author": m.author,
                            "created_at": m.time,
                            "channel": c.name,
                            "channel_id": c.id,
                            "parent_id": root.id if m is not root else None,
                            "filename": m.attachment,
                            "attachment_id": m.attachment_id,
                        }
                    )
        return {
            "messages": rows,
            "channels": [
                vars(c)
                for c in self.window.workspace.channels
                if query.casefold() in c.name.casefold()
            ],
            "people": [],
        }

    def panel(self, section, channel=None):
        dialog = ChatPanel(self, section, channel)
        self.keep(dialog)
        dialog.show()
        dialog.search.setFocus()

    def keep(self, dialog):
        self.dialogs.append(dialog)
        dialog.finished.connect(
            lambda _: self.dialogs.remove(dialog) if dialog in self.dialogs else None
        )

    def load_avatar(self, path, done):
        if path in self.avatar_images:
            done(self.avatar_images[path])
            return
        account = getattr(self.window, "account_dialog", None)
        if (
            path in self.avatar_pending
            or path in self.avatar_failed
            or not account
            or not account.service
            or not account.service.user
        ):
            return
        service = account.service
        user_id = str(service.user.id)

        def fetch():
            try:
                return service.avatar_bytes(path)
            except Exception:
                return b""

        def loaded(data):
            self.avatar_pending.discard(path)
            if (
                not account.service
                or not account.service.user
                or str(account.service.user.id) != user_id
            ):
                return
            QImageReader.setAllocationLimit(64)
            image = QPixmap()
            if data and image.loadFromData(data, "PNG"):
                if len(self.avatar_images) >= 128:
                    self.avatar_images.clear()
                self.avatar_images[path] = image
                done(image)
            else:
                self.avatar_failed.add(path)

        connected = self.connected()
        if connected:
            self.avatar_pending.add(path)
            if not connected.enqueue(("avatar", path), fetch, loaded):
                self.avatar_pending.discard(path)
        elif not account.busy:
            self.avatar_pending.add(path)
            account.run(fetch, loaded)

    def sync(self, snapshot):
        data = snapshot.get("chat", {})
        scope = data.get("workspace_id", self.window.workspace_id)
        allowed = {c["id"] for c in snapshot.get("channels", [])}
        if self.scope_workspace and (
            scope != self.scope_workspace or self.allowed_channels - allowed
        ):
            for dialog in list(self.dialogs):
                dialog.reject()
            self.forget_inventory()  # never show what is no longer allowed
        first_look = self.scope_workspace != scope
        self.scope_workspace = scope
        self.allowed_channels = allowed
        previous = self.data
        if not previous:
            self.last_availability = snapshot.get("user_profile", {}).get("availability", "online")
        self.data = data
        window = self.window
        if first_look and scope == window.workspace_id:
            self.prefetch(window.channel_id)
        fresh = {
            r["id"]
            for r in data.get("messages", [])
            if r.get("notification") and not r.get("seen_at")
        }
        own = next(
            (
                p
                for p in data.get("people", [])
                if self.connected()
                and p["user_id"] == str(self.connected().account.service.user.id)
            ),
            {},
        )
        if (
            previous
            and fresh - self.notification_ids
            and own.get("availability") != "busy"
            and window.settings.value("notifyActivity", True, type=bool)
        ):
            QTimer.singleShot(
                0,
                lambda: (
                    window.notify(
                        "New activity · Open Activity to see mentions, messages and replies."
                    )
                    if self.connected()
                    else None
                ),
            )
        self.notification_ids = fresh
        people = data.get("people", [])
        paths = {p["user_id"]: p["avatar_path"] for p in people if p.get("avatar_path")}
        for view in (window.messages, window.thread_messages):
            view.avatar_paths = paths
        unloaded = [
            p
            for p in dict.fromkeys(paths.values())
            if p not in self.avatar_images
            and p not in self.avatar_pending
            and p not in self.avatar_failed
        ]
        for path in unloaded[:12]:
            self.load_avatar(
                path,
                lambda image: (
                    window.messages.viewport().update(),
                    window.thread_messages.viewport().update(),
                ),
            )
        for composer in (window.composer, window.thread_composer):
            composer.people = people
        self.activity_button.setText(
            "Activity" + (f" · {data['unseen']}" if data.get("unseen") else "")
        )
        window.workspace_tools_toggle.setText(
            "Workspace tools" + (f" · {data['unseen']}" if data.get("unseen") else "")
        )
        self.typing_expiry.start()
        self.render_typing()
        user = window.current_user()
        progress_labels = {
            "thinking": "Agent is thinking…",
            "context": "Agent is finding context…",
            "responding": "Agent is preparing a reply…",
        }
        peer_progress = {
            row["parent_id"]: progress_labels.get(row["phase"], "")
            for row in reversed(data.get("agent_progress", []))
            if user and row["author_id"] != str(user.id)
        }
        self.peer_agent_activity.setText(peer_progress.get(None, ""))
        thread_progress = peer_progress.get(window.thread_id, "") if window.thread_id else ""
        self.thread_agent_activity.setText(thread_progress)
        self.sync_task_strips(snapshot, data, user)
        self.sync_card_loader()
        if self.channel_seen != window.channel_id:
            self.manual_unread.clear()
            self.channel_seen = window.channel_id
        if self.pending_link and people:
            link, self.pending_link = self.pending_link, None
            QTimer.singleShot(0, lambda: self.open_link(link))

    def tasks_for(self, service):
        if not self.task_client or self.task_client[0] is not service:
            from aedrova.dots.client import client
            from aedrova.dots.tasks import TaskClient

            try:
                self.task_client = (service, TaskClient(client(service)))
            except RuntimeError:  # no shared service here: everyone sees the plain line
                self.task_client = (service, None)
        return self.task_client[1]

    def sync_card_loader(self):
        """File cards in the message lists fetch their previews through the Bud service."""
        window, connected = self.window, self.connected()
        service = connected.account.service if connected else None
        tasks = self.tasks_for(service) if service else None
        workspace = window.workspace_id
        loader = (
            (lambda file_id, slide, t=tasks, w=workspace: t.preview_image(w, file_id, slide))
            if tasks
            else None
        )
        window.messages.card_loader = window.thread_messages.card_loader = loader

    def sync_task_strips(self, snapshot, data, user):
        """Draw this channel's Bud tasks above both message boxes, each in its own place."""
        window, connected = self.window, self.connected()
        service = connected.account.service if connected else None
        rows = [r for r in data.get("bud_tasks", []) if r.get("channel_id") == window.channel_id]
        if not (user and service and rows):
            self.task_strip.clear()
            self.thread_task_strip.clear()
            return
        from aedrova.desktop.channel_tasks import ChannelTaskContext

        me = str(user.id)
        context = ChannelTaskContext(
            user_id=me,
            admin=any(
                m.get("user_id") == me and m.get("role") in ("owner", "admin")
                for m in snapshot.get("members", [])
                if m.get("workspace_id") == window.workspace_id
            ),
            people={p["user_id"]: p["display_name"] for p in data.get("people", [])},
            buds={
                b["id"]: b
                for b in snapshot.get("dots", [])
                if b.get("workspace_id") == window.workspace_id
            },
            tasks=self.tasks_for(service),
            workspace=window.workspace_id,
        )
        self.task_strip.configure(context)
        self.task_strip.show_rows(rows)
        if window.thread_id:
            self.thread_task_strip.thread = window.thread_id
            self.thread_task_strip.configure(context)
            self.thread_task_strip.show_rows(rows)
        else:
            self.thread_task_strip.clear()

    def render_typing(self):
        user = self.window.current_user()
        if (
            not user
            or not self.typing_expiry.isActive()
            or self.scope_workspace != self.window.workspace_id
        ):
            self.typing_label.setText("")
            return
        names = {p["user_id"]: p["display_name"] for p in self.data.get("people", [])}
        writers = list(
            dict.fromkeys(
                t["user_id"]
                for t in self.data.get("typing", [])
                if t["channel_id"] == self.window.channel_id and t["user_id"] != str(user.id)
            )
        )
        if not writers:
            self.typing_label.setText("")
            return
        shown = [names.get(writer, "A teammate")[:24] for writer in writers[:2]]
        if len(writers) > 2:
            shown.append(f"{len(writers) - 2} more")
        self.typing_label.setText(
            ", ".join(shown) + (" is typing…" if len(writers) == 1 else " are typing…")
        )

    def reset(self):
        self.window.search_button.dismiss()
        self.window.search_button.clear()
        self.window.search_button.dismiss()
        people = self.window.pages.widget(4)
        if isinstance(people, ChatPanel):
            people.generation += 1
            people.results.clear()
            people.search.clear()
            people.notice.clear()
        self.previews.clear()
        if hasattr(self, "voice_playback"):
            self.voice_playback.clear()
        self.avatar_images.clear()
        self.avatar_pending.clear()
        self.avatar_failed.clear()
        for view in (self.window.messages, self.window.thread_messages):
            view.avatar_paths = {}
            view.viewport().update()
        self.data = {}
        self.notification_ids.clear()
        self.pending_link = None
        self.manual_unread.clear()
        self.channel_seen = None
        self.scope_workspace = None
        self.allowed_channels.clear()
        self.forget_inventory()
        self.activity_button.setText("Activity")
        self.window.workspace_tools_toggle.setText("Workspace tools")
        self.typing_expiry.stop()
        self.typing_channel = None
        self.typing_label.setText("")
        self.peer_agent_activity.setText("")
        self.thread_agent_activity.setText("")
        self.task_strip.clear()
        self.thread_task_strip.clear()
        for composer in (self.window.composer, self.window.thread_composer):
            composer.people = []
            composer.mention_tokens.clear()
        for dialog in list(self.dialogs):
            dialog.reject()

    def pulse(self):
        connected = self.connected()
        if not connected:
            return
        if getattr(connected.account.service, "collaboration_available", None) is not True:
            return
        now = time.monotonic()
        if now - self.last_heartbeat > 30:
            self.last_heartbeat = now
            own = next(
                (
                    p
                    for p in self.data.get("people", [])
                    if p["user_id"] == str(connected.account.service.user.id)
                ),
                {},
            )
            away = (
                now - self.last_input > 300
                or not self.window.isVisible()
                or self.window.isMinimized()
            )
            availability = (
                "busy"
                if self.last_availability == "busy"
                else ("away" if away else self.last_availability)
            )
            if own.get("availability") == availability:
                self.request("heartbeat", {})
            else:
                self.request(
                    "profile", {"status": own.get("status", ""), "availability": availability}
                )

    def typing(self, composer):
        if not self.window.settings.value("shareTyping", True, type=bool):
            return
        if (
            not self.connected()
            or getattr(self.connected().account.service, "collaboration_available", None)
            is not True
        ):
            return
        now = time.monotonic()
        active = bool(composer.editor.toPlainText().strip()) and composer.editor.hasFocus()
        channel = self.window.channel_id
        if active and self.typing_channel == channel and now - self.last_typing < 3:
            return
        if not active and self.typing_channel != channel:
            return
        self.last_typing = now
        self.typing_channel = channel if active else None
        self.request("typing", {"channel": channel, "active": active})

    def menu(self):
        menu = AppMenu(self.window)
        for title, callback in [
            ("People & presence", lambda: self.panel("people")),
            ("Channel details & members", self.channel_details),
            ("Pinned messages", lambda: self.panel("pinned", self.window.channel_id)),
            ("Recent activity", lambda: self.panel("recent")),
            ("Start group DM…", self.group_dm),
            ("Set your status…", self.set_status),
            ("Notification preferences…", self.preferences),
        ]:
            menu.addAction(title, callback)
        menu.exec(self.more_button.mapToGlobal(self.more_button.rect().bottomLeft()))

    def action(self, action, identifier, view=None):
        if action == "cancel-local":
            connected = self.connected()
            if connected:
                connected.cancel_local_upload(identifier)
            return
        if action == "dismiss-local":
            connected = self.connected()
            if connected:
                connected.dismiss_local_message(identifier)
            return
        message = self.window._local_message(identifier)
        if not message:
            return
        if action == "quote":
            composer = (
                self.window.thread_composer
                if self.window.thread_messages.hasFocus()
                else self.window.composer
            )
            composer.editor.textCursor().insertText(
                "> "
                + message.author
                + "\n"
                + "\n".join("> " + line for line in message.body.splitlines())
                + "\n\n"
            )
            composer.editor.setFocus()
        elif action == "link":
            QApplication.clipboard().setText(
                message_link(self.window.workspace_id, self.window.channel_id, identifier)
            )
            self.window.notify("Message link copied. Access still requires workspace membership.")
        elif action in ("saved", "pinned"):
            connected = self.connected()
            if not connected:
                setattr(message, action, not getattr(message, action))
                self.window._refresh_interactions()
            elif action == "pinned":
                connected.set_pin(identifier, not message.pinned)
            else:
                self.request(
                    action, {"message": identifier, "present": not getattr(message, action)}
                )
        elif action == "edit":
            self.edit(message, view)
        elif action == "forward":
            self.forward(message)
        elif action == "unread":
            self.manual_unread.add(self.window.channel_id)
            if self.connected():
                self.connected().read_marked.pop(self.window.channel_id, None)
            self.request("unread", {"message": identifier})
        elif action == "profile":
            row = (
                self.connected().cache.get(self.window.channel_id, {}).get(identifier, {})
                if self.connected()
                else {}
            )
            person = next(
                (p for p in self.data.get("people", []) if p["user_id"] == row.get("sender_id")),
                {"display_name": message.author},
            )
            self.profile(person)
        elif action == "attachment":
            self.open_attachment(message.attachment_id, message.attachment)

    def composer_for(self, message, view=None):
        """The thread composer for a reply in the open thread, else the channel composer."""
        w = self.window
        if view is w.thread_messages:
            return w.thread_composer
        if view is None and w.thread_id and message.id != w.thread_id:
            parent = w._local_message(w.thread_id)
            if parent and any(reply.id == message.id for reply in parent.replies):
                return w.thread_composer
        return w.composer

    def edit(self, message, view=None):
        """Edit a sent message in the composer; Save there calls save_edit."""
        if not message.mine or message.unsent or message.delivery:
            return
        composer = self.composer_for(message, view)
        composer.begin_edit(message.id, message.body)

    def edit_latest(self, composer):
        """Up in an empty composer: edit your most recent message in that conversation."""
        w = self.window
        if composer is w.thread_composer:
            parent = w._local_message(w.thread_id) if w.thread_id else None
            messages = [parent, *parent.replies] if parent else []
        else:
            messages = list(w.channel.messages) if w.channel else []
        agent = getattr(w.messages, "agent_message_id", None)
        latest = next(
            (
                m
                for m in reversed(messages)
                if m.mine and not m.unsent and not m.delivery and m.id != agent
            ),
            None,
        )
        if latest:
            composer.begin_edit(latest.id, latest.body)

    def save_edit(self, identifier, body):
        """Save new words for a sent message: shown at once, then confirmed by the server."""
        body = body.strip()
        message = self.window._local_message(identifier)
        if not 1 <= len(body) <= 10000:
            return
        if self.connected():
            if message:
                message.body, message.edited = body, True
                self.window._refresh_interactions()
            self.request("edit", {"message": identifier, "body": body})
        elif message and message.mine:
            message.body = body
            message.edited = True
            self.window._refresh_interactions()

    def forward(self, message):
        dialog = AppDialog(self.window)
        dialog.setWindowTitle("Forward message")
        dialog.resize(480, 280)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(16)
        layout.addWidget(label("Share with a conversation", "title"))
        layout.addWidget(
            label(
                "Forwards the message text. Files stay in their original conversation.",
                "muted",
                wrap=True,
            )
        )
        choice = ChoiceBox()
        layout.addWidget(choice)
        for channel in self.window.workspace.channels:
            choice.addItem(channel.name, channel.id)
        submit = button("Forward", role="primary")
        layout.addWidget(submit)

        def send():
            if self.connected():
                self.request(
                    "forward",
                    {
                        "message": message.id,
                        "destination": choice.currentData(),
                        "id": str(uuid4()),
                    },
                    lambda _: dialog.accept(),
                )
            else:
                self.window.store.send(
                    self.window.workspace_id,
                    choice.currentData(),
                    "Forwarded message\n\n" + message.body,
                )
                self.window._load_channel()
                dialog.accept()

        submit.clicked.connect(send)
        self.keep(dialog)
        dialog.show()

    def open_message(self, message):
        self.window.switch_channel(message["channel_id"])
        connected = self.connected()
        if connected:
            service = connected.account.service
            channel = message["channel_id"]
            parent = message.get("parent_id")

            def fetch():
                rows = service.thread_context(channel, parent or message["id"])
                files = service.attachments_for([r["id"] for r in rows])
                return rows, files

            def loaded(result):
                rows, files = result
                connected.cache.setdefault(channel, {}).update({r["id"]: r for r in rows})
                connected.files.update({f["message_id"]: f for f in files})
                if self.window.channel_id != channel:
                    return
                connected.apply(
                    connected.account.snapshot,
                    list(connected.cache[channel].values()),
                    self.window.workspace_id,
                    channel,
                )
                if parent:
                    self.window.open_thread(parent)
                self.focus_message(message["id"], bool(parent))
                if message.get("notification"):
                    self.request("seen", {"message": message["id"]})

            connected.enqueue(("open-message", message["id"]), fetch, loaded)
        else:
            if message.get("parent_id"):
                self.window.open_thread(message["parent_id"])
            self.focus_message(message["id"], bool(message.get("parent_id")))

    def focus_message(self, identifier, thread=False):
        view = self.window.thread_messages if thread else self.window.messages
        for i, m in enumerate(view.conversation_model.messages):
            if m.id == identifier:
                index = view.model().index(i)
                view.setCurrentIndex(index)
                view.scrollTo(index)
                view.setFocus()
                break

    def open_link(self, link):
        parsed = urlsplit(link)
        parts = parsed.path.strip("/").split("/")
        if parsed.scheme != "aedrova" or parsed.netloc != "chat" or len(parts) != 3:
            return
        try:
            for value in parts:
                UUID(value)
        except ValueError:
            return
        if not self.connected():
            self.pending_link = link
            self.window.show_account()
            return
        workspace, channel, message = parts
        allowed = any(
            w.id == workspace and any(c.id == channel for c in w.channels)
            for w in self.window.store.workspaces
        )
        if not allowed:
            self.window.notify("This conversation is unavailable to your account.")
            return
        self.window.switch_workspace(workspace)

        connected = self.connected()
        service = connected.account.service

        def fetched(rows):
            if rows:
                self.open_message(rows[0])
            else:
                self.window.notify("Message unavailable.")

        connected.enqueue(
            ("link", message), lambda: service.thread_context(channel, message), fetched
        )

    def attach(self, composer=None):
        if self.connected():
            self.connected().upload(
                parent=self.window.thread_id if composer is self.window.thread_composer else None
            )
        else:
            self.window.notify("Sign in to upload files securely.")

    def draft_publisher(self, path, composer):
        connected = self.connected()
        if not connected:
            self.window.notify("Sign in to upload files securely.")
            return None
        return connected.draft_publisher(path, self.window.thread_id if composer.thread else None)

    def drop_files(self, paths, view):
        """Files dropped on a conversation wait on its composer, like pasted ones."""
        if len(paths) > 10:
            self.window.notify("Drop up to 10 files at a time. Each file can be up to 10 MB.")
            return
        thread = view is self.window.thread_messages
        composer = self.window.thread_composer if thread else self.window.composer
        composer.stage_files(paths)

    def dictation_scope(self, composer):
        connected = self.connected()
        if not connected or not self.window.channel_id:
            return None
        service = connected.account.service
        return (
            service,
            str(service.user.id),
            self.window.workspace_id,
            self.window.channel_id,
            self.window.thread_id if composer.thread else None,
        )

    def open_attachment(self, identifier, filename):
        connected = self.connected()
        if not connected or not identifier:
            self.window.notify("This sample file has no uploaded content.")
            return
        service = connected.account.service
        if Path(filename).suffix.lower() == ".wav":
            from aedrova.desktop.voice_messages import VoicePlayback

            if not hasattr(self, "voice_playback"):
                self.voice_playback = VoicePlayback(
                    self.window,
                    self.connected,
                    lambda: self.dictation_scope(self.window.composer),
                )
            self.voice_playback.toggle(identifier)
            return

        def loaded(data):
            dialog = AppDialog(self.window)
            dialog.setWindowTitle(filename)
            dialog.resize(760, 600)
            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(24, 24, 24, 24)
            layout.addWidget(label(filename, "title"))
            QImageReader.setAllocationLimit(64)
            pixmap = QPixmap()
            if Path(filename).suffix.lower() in (
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
                ".gif",
            ) and pixmap.loadFromData(data):
                image = QLabel()
                image.setAlignment(Qt.AlignmentFlag.AlignCenter)
                image.setPixmap(
                    pixmap.scaled(
                        700,
                        480,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                scroll = QScrollArea()
                scroll.setWidgetResizable(True)
                scroll.setWidget(image)
                layout.addWidget(scroll)
            else:
                text = QPlainTextEdit()
                text.setReadOnly(True)
                try:
                    content = data[:200000].decode("utf-8")
                except UnicodeDecodeError:
                    content = (
                        "Preview is unavailable for this file type. "
                        "Save a copy to open it in another app."
                    )
                text.setPlainText(content)
                layout.addWidget(text)
            save = button("Save a copy…", role="outline")
            layout.addWidget(save)

            def save_file():
                from PySide6.QtWidgets import QFileDialog

                from aedrova.identity.transfers import save_download

                path, _ = QFileDialog.getSaveFileName(dialog, "Save attachment", filename)
                if path:
                    save_download(path, data)

            save.clicked.connect(save_file)
            self.keep(dialog)
            dialog.show()

        connected.enqueue(
            ("preview-file", identifier), lambda: service.download_attachment(identifier), loaded
        )

    def group_dm(self):
        self.inventory("", "people", None, self.group_picker)

    def group_picker(self, data):
        if data.get("setup_required") or not self.connected():
            self.window.notify("Sign in and apply the chat collaboration migration first.")
            return
        dialog = AppDialog(self.window)
        dialog.setWindowTitle("Group message")
        dialog.resize(480, 480)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(16)
        layout.addWidget(label("Bring your people together", "title"))
        layout.addWidget(
            label(
                "Choose 2–20 teammates. Only these people can read this conversation.",
                "muted",
                wrap=True,
            )
        )
        people = QListWidget()
        people.setObjectName("ChatResults")
        layout.addWidget(people, 1)
        me = str(self.connected().account.service.user.id)
        for person in data.get("people", []):
            if person["user_id"] == me:
                continue
            item = QListWidgetItem(person["display_name"])
            item.setData(Qt.ItemDataRole.UserRole, person["user_id"])
            item.setCheckState(Qt.CheckState.Unchecked)
            people.addItem(item)
        submit = button("Start group conversation", role="primary")
        layout.addWidget(submit)

        def start():
            members = [
                people.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(people.count())
                if people.item(i).checkState() == Qt.CheckState.Checked
            ]
            if not 2 <= len(members) <= 20:
                self.window.notify("Choose 2–20 teammates.")
                return
            self.request(
                "group_dm",
                {"workspace": self.window.workspace_id, "members": members, "id": str(uuid4())},
                lambda result: self.group_opened(result, dialog),
            )

        submit.clicked.connect(start)
        self.keep(dialog)
        dialog.show()

    def group_opened(self, result, dialog):
        connected = self.connected()
        if not connected:
            return
        workspace = self.window.workspace_id
        connected.enqueue(
            ("group-refresh", result["channel"]),
            connected.account.service.snapshot,
            lambda snapshot: connected.apply(snapshot, [], workspace, result["channel"]),
        )
        dialog.accept()

    def channel_details(self):
        self.inventory("", "people", self.window.channel_id, self.details_loaded)

    def details_loaded(self, data):
        channel = self.window.channel
        dialog = AppDialog(self.window)
        dialog.setWindowTitle("Channel details")
        dialog.resize(560, 640)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)
        layout.addWidget(label(channel.name, "title"))
        layout.addWidget(
            label(
                "Private · members only" if channel.private else "Public · workspace members",
                "muted",
            )
        )
        topic = QLineEdit(channel.topic)
        topic.setMaxLength(240)
        topic.setPlaceholderText("Channel topic")
        layout.addWidget(topic)
        description = QPlainTextEdit(channel.description)
        description.setPlaceholderText("Channel description")
        description.setMaximumHeight(100)
        layout.addWidget(description)
        posting = ChoiceBox()
        posting.addItem("Everyone can post", "members")
        posting.addItem("Only owners and admins can post", "admins")
        posting.setCurrentIndex(max(0, posting.findData(channel.posting)))
        layout.addWidget(posting)
        layout.addWidget(label("Members", "section"))
        members = QListWidget()
        members.setObjectName("ChatResults")
        layout.addWidget(members, 1)
        for person in data.get("people", []):
            item = QListWidgetItem(
                f"{person['display_name']} · {availability_label(person.get('availability'))} · "
                f"{person.get('role', 'member')}"
            )
            item.setData(Qt.ItemDataRole.UserRole, person)
            members.addItem(item)
        members.itemActivated.connect(
            lambda item: self.profile(item.data(Qt.ItemDataRole.UserRole))
        )
        role = self.own_role()
        editable = role in ("owner", "admin") and not channel.direct
        for control in (topic, description, posting):
            control.setEnabled(editable)
        save = button("Save channel details", role="primary")
        save.setEnabled(editable)
        layout.addWidget(save)
        save.clicked.connect(
            lambda: self.request(
                "channel",
                {
                    "channel": channel.id,
                    "topic": topic.text(),
                    "description": description.toPlainText(),
                    "posting": posting.currentData(),
                },
                lambda _: dialog.accept(),
            )
        )
        manage = button("Manage members and permissions…", role="outline")
        layout.addWidget(manage)
        manage.clicked.connect(lambda: self.manage_members(dialog))
        self.keep(dialog)
        dialog.show()

    def own_role(self):
        connected = self.connected()
        if not connected:
            return "member"
        return next(
            (
                r["role"]
                for r in connected.account.snapshot.get("members", [])
                if r["workspace_id"] == self.window.workspace_id
                and r["user_id"] == str(connected.account.service.user.id)
            ),
            "member",
        )

    def manage_members(self, dialog):
        dialog.accept()

        self.window.show_account()

    def profile(self, person):
        dialog = AppDialog(self.window)
        dialog.setWindowTitle("Profile")
        dialog.resize(480, 480)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(32, 32, 32, 32)
        layout.setSpacing(16)
        from aedrova.desktop.profile import Avatar

        avatar = Avatar(72)
        avatar.initials = "".join(p[0] for p in person.get("display_name", "T").split()[:2])
        layout.addWidget(avatar)
        if person.get("avatar_path"):
            self.load_avatar(
                person["avatar_path"],
                lambda image: (setattr(avatar, "pixmap", image), avatar.update()),
            )
        layout.addWidget(label(person.get("display_name", "Teammate"), "heading"))
        if person.get("username"):
            layout.addWidget(label("@" + person["username"], "muted"))
        for field in ("title", "bio"):
            if person.get(field):
                layout.addWidget(label(person[field], wrap=True))
        layout.addWidget(
            label(
                person.get("role", "Member").capitalize()
                + " · "
                + availability_label(person.get("availability")),
                "muted",
            )
        )
        layout.addWidget(
            label(
                (person.get("status_emoji") or "")
                + " "
                + (person.get("status") or "No status set."),
                wrap=True,
            )
        )
        if (
            person.get("user_id")
            and self.connected()
            and person["user_id"] != str(self.connected().account.service.user.id)
        ):
            dm = button("Message", role="primary")
            layout.addWidget(dm)

            def start():
                connected = self.connected()
                service = connected.account.service
                workspace = self.window.workspace_id
                finish = connected.dm_feedback(person.get("display_name", ""))

                def opened(result):
                    finish()
                    connected.apply(result[1], [], workspace, result[0])

                if not connected.enqueue(
                    ("profile-dm", person["user_id"]),
                    lambda: (
                        service.rpc(
                            "start_direct_message",
                            {"p_workspace": workspace, "p_user": person["user_id"]},
                        ),
                        service.snapshot(),
                    ),
                    opened,
                ):
                    finish()
                dialog.accept()

            dm.clicked.connect(start)
        self.keep(dialog)
        dialog.show()

    def set_status(self):
        dialog = AppDialog(self.window)
        dialog.setWindowTitle("Your status")
        dialog.resize(440, 320)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(16)
        layout.addWidget(label("How are you working today?", "title"))
        own = next(
            (
                p
                for p in self.data.get("people", [])
                if self.connected()
                and p["user_id"] == str(self.connected().account.service.user.id)
            ),
            {},
        )
        status = QLineEdit(own.get("status", ""))
        status.setMaxLength(120)
        status.setPlaceholderText("e.g. Focus time until 2 pm")
        layout.addWidget(status)
        availability = ChoiceBox()
        for text, value in [("Online", "online"), ("Away", "away"), ("Do not disturb", "busy")]:
            availability.addItem(text, value)
        availability.setCurrentIndex(
            max(0, availability.findData(own.get("availability", "online")))
        )
        layout.addWidget(availability)
        save = button("Save status", role="primary")
        layout.addWidget(save)

        def update():
            chosen = availability.currentData()
            text = status.text()

            def saved(_):
                self.remember_status({"status": text, "availability": chosen})
                dialog.accept()

            self.request(
                "profile",
                {"status": text, "availability": chosen},
                saved,
            )

        save.clicked.connect(update)
        self.keep(dialog)
        dialog.show()

    def remember_status(self, profile):
        """Keep confirmed personal intent separate from automatic idle presence."""
        self.last_availability = profile["availability"]
        connected = self.connected()
        if connected:
            connected.account.snapshot.setdefault("user_profile", {}).update(profile)
            for person in self.data.get("people", []):
                if person["user_id"] == str(connected.account.service.user.id):
                    person.update(profile)

    def preferences(self):
        dialog = AppDialog(self.window)
        dialog.setWindowTitle("Notifications")
        dialog.resize(460, 300)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(16)
        layout.addWidget(label("Notifications for " + self.window.channel.name, "title"))
        mode = ChoiceBox()
        for title, value in [
            ("All messages", "all"),
            ("Mentions, DMs and thread replies", "mentions"),
            ("Muted", "none"),
        ]:
            mode.addItem(title, value)
        current = next(
            (
                p["mode"]
                for p in self.data.get("preferences", [])
                if p["channel_id"] == self.window.channel_id
            ),
            "mentions",
        )
        mode.setCurrentIndex(max(0, mode.findData(current)))
        layout.addWidget(mode)
        save = button("Save preference", role="primary")
        layout.addWidget(save)
        save.clicked.connect(
            lambda: self.request(
                "notification_mode",
                {"channel": self.window.channel_id, "mode": mode.currentData()},
                lambda _: dialog.accept(),
            )
        )
        self.keep(dialog)
        dialog.show()

    def mention_menu(self, composer):
        menu = AppMenu(self.window)
        section = None
        for group, name, token, detail, config in composer.mention_entries():
            if section != group:
                menu.addSection(group)
                section = group
            action = menu.addAction(
                "@" + name + " · " + str(detail or "Teammate"),
                lambda checked=False, t=token, n=name: self.insert_person(composer, n, t),
            )
            if group == "Buds":
                from PySide6.QtGui import QIcon

                from aedrova.desktop.bud_art import appearance, sprite

                action.setIcon(QIcon(sprite(appearance(config), str(config.get("color", "")))))
        menu.exec(composer.mention.mapToGlobal(composer.mention.rect().topLeft()))
        composer.editor.setFocus()

    def composer_menu(self, composer, anchor):
        menu = AppMenu(self.window)
        menu.addAction("Mention a teammate or channel", lambda: self.mention_menu(composer))
        menu.addAction("Insert emoji", composer.insert_emoji)
        formatting = AppMenu(menu)
        formatting.setTitle("Formatting")
        menu.addMenu(formatting)
        for name, before, after in [
            ("Bold", "**", "**"),
            ("Italic", "*", "*"),
            ("Inline code", "`", "`"),
            ("Code block", "\n```\n", "\n```\n"),
            ("List", "\n- ", ""),
            ("Link", "[", "](https://)"),
        ]:
            formatting.addAction(
                name, lambda checked=False, b=before, a=after: self.format(composer, b, a)
            )
        menu.exec(anchor.mapToGlobal(anchor.rect().topLeft()))

    def format(self, composer, before, after):
        cursor = composer.editor.textCursor()
        selected = cursor.selectedText().replace("\u2029", "\n")
        cursor.insertText(before + selected + after)
        composer.editor.setFocus()

    def insert_person(self, composer, name, token):
        if token.startswith("<@"):
            composer.mention_tokens[name] = token
        composer.editor.textCursor().insertText("@" + name + " ")

    def preview_link(self, url):
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return
        dialog = AppDialog(self.window)
        dialog.setWindowTitle("Link preview")
        dialog.resize(520, 340)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(16)
        title = label(parsed.hostname, "title", wrap=True)
        description = label(url, "muted", wrap=True)
        layout.addWidget(title)
        layout.addWidget(description)
        metadata = button("Load page preview", role="outline")
        layout.addWidget(metadata)
        open_button = button("Open in browser", role="primary")
        layout.addWidget(open_button)
        open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))

        def fetch():
            from aedrova.identity.link_preview import fetch_preview

            try:
                return fetch_preview(url)
            except (OSError, ValueError, http.client.HTTPException):
                return {
                    "title": parsed.hostname,
                    "description": "This page does not provide a preview.",
                }

        def loaded(data):
            if not dialog.isVisible():
                return
            dialog.set_loading(description, False)
            title.setText(data["title"])
            description.setText(data["description"])
            metadata.hide()

        def load():
            connected = self.connected()
            if not connected:
                description.setText("Sign in to load page metadata.")
                return
            metadata.setEnabled(False)
            dialog.set_loading(description, True, "feed")
            if not connected.enqueue(("preview-link", url), fetch, loaded):
                load_failed()

        def load_failed():
            skeleton = getattr(dialog, "_loading_skeleton", None)
            if skeleton is not None and skeleton.isVisible():
                dialog.set_loading(description, False)
                description.setText("Could not load this preview. Try again.")
                metadata.setEnabled(True)

        self.window.account_dialog.operation_failed.connect(load_failed)
        metadata.clicked.connect(load)
        self.keep(dialog)
        dialog.show()
