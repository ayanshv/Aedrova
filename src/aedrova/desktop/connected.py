"""Real chat orchestration. Existing desktop controls keep their layout and styling."""

import time
from collections import deque
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from uuid import UUID, uuid4

from PySide6.QtCore import QEvent, QObject, Qt, QThreadPool, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog
from shiboken6 import isValid

from aedrova.desktop.conversation import MESSAGE_ROLE
from aedrova.desktop.conversation_picker import choose_conversation
from aedrova.desktop.state import Channel, DemoStore, Message, Workspace
from aedrova.identity.realtime import RealtimeWakeups
from aedrova.identity.transfers import save_download

PAGE_SIZE = 100
CHAT_IDLE_SECONDS = 120
ACTIVITY_EVENTS = {
    QEvent.Type.KeyPress,
    QEvent.Type.MouseButtonPress,
    QEvent.Type.MouseMove,
    QEvent.Type.Wheel,
    QEvent.Type.TouchBegin,
}


def with_reaction(row, emoji, present):
    """Apply our desired membership without mutating authoritative counts."""
    row = {**row, "reactions": [dict(r) for r in row.get("reactions", [])]}
    if row.get("unsent_at"):
        return row
    reaction = next((r for r in row["reactions"] if r["emoji"] == emoji), None)
    if reaction is None and present:
        row["reactions"].append({"emoji": emoji, "count": 1, "mine": True})
    elif reaction is not None and bool(reaction.get("mine")) != present:
        reaction["count"] += 1 if present else -1
        reaction["mine"] = present
    row["reactions"] = [r for r in row["reactions"] if r["count"] > 0]
    return row


def workspaces_from_snapshot(snapshot, user_id=None):
    names = {
        (x["workspace_id"], x["user_id"]): x["display_name"] for x in snapshot.get("directory", [])
    }
    result = []
    for row in snapshot["workspaces"]:
        channels = []
        for c in snapshot["channels"]:
            if c["workspace_id"] != row["id"]:
                continue
            direct = c.get("kind") in ("dm", "group_dm")
            other = c.get("dm_high") if c.get("dm_low") == user_id else c.get("dm_low")
            name = (
                names.get((row["id"], other), "Direct conversation")
                if c.get("kind") == "dm"
                else c["name"]
            )
            if c.get("kind") == "group_dm":
                name = c.get("display_name") or "Group conversation"
            channels.append(
                Channel(
                    c["id"],
                    name,
                    c.get("topic") or "Private conversation"
                    if direct
                    else (
                        c.get("topic") or ("Private channel" if c["private"] else "Team channel")
                    ),
                    direct=direct,
                    private=c.get("private", False),
                    description=c.get("description", ""),
                    posting=c.get("posting", "members"),
                )
            )
        if not channels:
            channels = [Channel("", "No channels yet", "Ask an admin for channel access.")]
        initials = "".join(word[0] for word in row["name"].split())[:2].upper()
        result.append(Workspace(row["id"], row["name"], initials, channels))
    return result


def message_tree(rows, user_id, *, directory=None, attachments=None):
    directory, attachments = directory or {}, attachments or {}
    by_id = {}
    sent = {
        r["id"]: datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).timestamp()
        for r in rows
    }

    ordered = sorted(
        rows,
        key=lambda r: (
            max(sent[r["id"]], sent.get(r.get("_reply_to"), 0) + 0.000001),
            r.get("sequence", 0),
        ),
    )
    for row in ordered:
        mine = row["sender_id"] == user_id
        author = (
            "You"
            if mine
            else row.get("agent_name")
            or directory.get(row["sender_id"], "Teammate " + row["sender_id"][:6])
        )
        file = attachments.get(row["id"], row.get("_attachment", {}))
        by_id[row["id"]] = Message(
            row["id"],
            author,
            "".join(word[0] for word in author.split())[:2],
            datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
            .astimezone()
            .strftime("%Y-%m-%d %H:%M"),
            row["body"],
            attachment=file.get("filename", ""),
            attachment_id=file.get("id", ""),
            sequence=row.get("sequence", 0),
            delivery=row.get("delivery", ""),
            mine=mine,
            unsent=bool(row.get("unsent_at")),
            reactions=row.get("reactions", []),
            edited=bool(row.get("edited_at")),
            saved=bool(row.get("saved")),
            pinned=bool(row.get("pinned")),
            sender_id=row["sender_id"],
            agent=bool(row.get("agent_name")),
            bud_avatar=row.get("_bud_avatar"),
        )
    roots = []
    for row in ordered:
        if row["parent_id"] is None:
            roots.append(by_id[row["id"]])
        elif row["parent_id"] in by_id:
            by_id[row["parent_id"]].replies.append(by_id[row["id"]])
    return roots


def passive_action(key):
    """Presence/read receipts should not interrupt a read or delay user actions."""
    return isinstance(key, tuple) and (
        key[0] == "read"
        or key[0] == "chat"
        and len(key) > 1
        and key[1] in {"heartbeat", "typing", "seen"}
    )


from aedrova.desktop.openai_look import UNREAD_ROLE  # noqa: E402


class ConnectedDashboard(QObject):
    def __init__(self, window, account):
        super().__init__(window)
        self.window, self.account = window, account
        self.active = False
        self.pending = {}
        self.upload_jobs = {}
        self.upload_pool = QThreadPool(self)
        self.upload_pool.setMaxThreadCount(2)
        self.outbox = {}
        self.agent_replies = {}
        self.saved_agent_replies = {}
        self.reaction_edits = {}
        self.reaction_jobs = set()
        self.pending_pins = {}
        self.queue = deque()
        self.sync_interrupt = Event()
        self.current_action = None
        self.last_view = None
        self.cache = {}
        self.files = {}
        self.history_done = set()
        self.opened_channels = set()
        self.pages_ready = False
        self.retry_at = 0
        self.failures = 0
        self.read_marked = {}
        self.last_activity = time.monotonic()
        self.away = False
        self.catchup = False
        self.unread_visit = None
        self.unread_message = ""
        self.failed_key = None  # which queued request failed last; None for a sync
        self.realtime = None
        self.timer = QTimer(self)
        self.timer.setInterval(3000)
        self.timer.timeout.connect(self.refresh)
        account.session_closed.connect(self.disconnect)
        account.operation_failed.connect(self.failed)
        account.snapshot_loaded.connect(self.account_changed)
        account.operation_finished.connect(self.drain_queue)
        QApplication.instance().aboutToQuit.connect(self.stop_realtime)
        window.notice_timer.timeout.disconnect(window._reset_notice)
        window.notice_timer.timeout.connect(self.reset_notice)
        self.shortcuts = []
        for keys, callback in [
            ("Ctrl+Shift+M", self.start_dm),
            ("Ctrl+Shift+U", self.upload),
            ("Ctrl+Shift+S", self.download),
            ("Ctrl+Shift+H", self.load_older),
        ]:
            shortcut = QShortcut(QKeySequence(keys), window)
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)
        window.dm_list.setToolTip("Start a direct message: ⌘⇧M")
        app = QApplication.instance()
        # Never an application-wide Python filter: PySide dereferences a bad wrapper pointer when
        # one is asked about an object it cannot wrap. Watch only the objects that matter, and
        # read the pointer on a timer for movement anywhere else.
        for target in (
            window,
            window.messages.viewport(),
            window.thread_messages.viewport(),
            window.composer.editor,
        ):
            target.installEventFilter(self)
        self.pointer = None
        self.pointer_timer = QTimer(window)
        self.pointer_timer.setInterval(2000)
        self.pointer_timer.timeout.connect(self.read_pointer)
        self.pointer_timer.start()
        app.applicationStateChanged.connect(self.application_state_changed)
        window.messages.thread_requested.connect(lambda _: QTimer.singleShot(0, self.refresh))

    def eventFilter(self, watched, event):  # noqa: N802
        kind = event.type()
        if self.active:
            if watched is self.window and kind == QEvent.Type.WindowDeactivate:
                self.note_away()
            elif (watched is self.window and kind == QEvent.Type.WindowActivate) or (
                kind in ACTIVITY_EVENTS and self.window.isActiveWindow()
            ):
                self.note_activity()
        if self.active and kind == QEvent.Type.Wheel and event.angleDelta().y() > 0:
            for view in (self.window.messages, self.window.thread_messages):
                if watched is view.viewport() and view.verticalScrollBar().value() == 0:
                    parent = self.window.thread_id if view is self.window.thread_messages else None
                    QTimer.singleShot(0, lambda p=parent: self.load_older(p))
        return False

    def read_pointer(self):
        from PySide6.QtGui import QCursor

        position = QCursor.pos()
        if position != self.pointer:
            self.pointer = position
            if self.active and self.window.isActiveWindow():
                self.note_activity()

    def application_state_changed(self, state):
        if self.active:
            if state == Qt.ApplicationState.ApplicationActive:
                self.note_activity()
            else:
                self.note_away()

    def note_away(self):
        if not self.away:
            self.catchup = True
            self.away = True

    def note_activity(self):
        now = time.monotonic()
        if now - self.last_activity >= CHAT_IDLE_SECONDS:
            self.note_away()
        self.last_activity = now
        if self.away:
            self.away = False
            QTimer.singleShot(0, self.refresh)

    def chat_present(self):
        if (
            not self.window.isActiveWindow()
            or time.monotonic() - self.last_activity >= CHAT_IDLE_SECONDS
        ):
            self.note_away()
        return not self.away and self.window.pages.currentIndex() == 0

    FAILED_ACTIONS = {
        "older": "Couldn't load earlier messages.",
        "send": "Couldn't send that message. Your draft is kept.",
        "pin": "Couldn't change the pin.",
        "reaction": "Couldn't save that reaction.",
        "dm": "Couldn't open that conversation.",
    }

    @classmethod
    def failure_notice(cls, kind):
        """Say which action failed, so the notice is not a guess at what went wrong."""
        what = cls.FAILED_ACTIONS.get(kind, "That action didn't finish.")
        return f"{what} Check your access and try again."

    def reset_notice(self):
        self.window._reset_notice()

    def waiting_for_messages(self):
        """True until the open conversation's messages have arrived for the first time.

        A reload after an error keeps the composer open, so a failed message can be retried.
        """
        channel = self.window.channel_id
        return bool(
            self.active
            and channel
            and channel not in self.cache
            and channel not in self.opened_channels
        )

    def hold_conversation(self, waiting):
        """Show the loader and lock the composer together, so nothing is typed or sent early."""
        from aedrova.desktop.loading import set_loading

        w = self.window
        w.composer.setEnabled(bool(w.channel_id))
        w.composer.set_locked(waiting)
        set_loading(self, w.message_stack, waiting, "feed")

    def stop_realtime(self):
        from aedrova.desktop.loading import set_loading

        set_loading(self, self.window.message_stack, False)
        if self.realtime:
            self.realtime.stop()
            self.realtime = None

    def activate(self):
        if not self.account.service or not self.account.service.user:
            self.window.show_account()
            return
        if not self.active:
            self.window.store = DemoStore()
            self.window.store.workspaces = []
            self.window.store.drafts.clear()
            self.window.last_channels.clear()
            self.realtime = RealtimeWakeups(self)
            source = self.realtime
            source.changed.connect(
                lambda: self.refresh() if self.active and self.realtime is source else None
            )
        self.active = True
        self.last_activity = time.monotonic()
        self.apply(self.account.snapshot, [], self.account.workspace_id(), None)
        if not self.active:
            return
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        self.timer.start()
        QTimer.singleShot(0, self.refresh)

    def account_changed(self):
        if self.active:
            self.cache.clear()
            self.files.clear()
            self.last_view = None
            self.apply(self.account.snapshot, [], self.window.workspace_id, self.window.channel_id)

    def disconnect(self):
        if getattr(self, "bud_device", None):
            self.bud_device.stop()
            self.bud_device.deleteLater()
            self.bud_device = None

        from aedrova.desktop.upload_progress import UploadProgress

        for composer in (self.window.composer, self.window.thread_composer):
            if hasattr(composer, "dictation"):
                composer.dictation.cancel()
            for upload in composer.findChildren(UploadProgress):
                upload.cancel()
        teammate_dialog = getattr(self.window, "teammates_dialog", None)
        if teammate_dialog and not teammate_dialog.closed:
            teammate_dialog.reject()
        if self.window.tour:
            self.window.tour.finish("paused")
        if getattr(self.window, "setup_dialog", None):
            self.window.setup_dialog.close()
        shared = getattr(self.window, "shared_build_dialog", None)
        if shared and not shared.closed:
            shared.reject()
        build = getattr(self.window, "build_dialog", None)
        if build:
            build.invalidate()
        self.active = False
        self.window.getting_started.hide()
        self.window.workspace_usage.sync_scope()
        self.sync_interrupt.set()
        self.last_view = None
        self.pages_ready = False
        self.timer.stop()
        self.stop_realtime()
        self.pending.clear()
        self.outbox.clear()
        self.agent_replies.clear()
        self.saved_agent_replies.clear()
        self.window.messages.reply_feedback.clear()
        self.window.thread_messages.reply_feedback.clear()
        self.window.messages.build_summaries.clear()
        self.window.completed_agent_response = None
        self.window.agent_request_origin = None
        self.window.call_preparing = None
        self.reaction_edits.clear()
        self.reaction_jobs.clear()
        self.pending_pins.clear()
        self.queue.clear()
        self.current_action = None
        self.cache.clear()
        self.files.clear()
        self.history_done.clear()
        self.opened_channels.clear()
        self.read_marked.clear()
        self.unread_visit = None
        self.unread_message = ""
        self.catchup = self.away = False
        self.window.messages.set_unread("")
        self.window.store.drafts.clear()
        self.window.composer.clear()
        self.window.thread_composer.clear()
        self.window.thread_id = ""
        self.window.thread_panel.hide()
        self.window.messages.show_messages([])
        self.window.thread_messages.show_messages([])
        self.window.store.workspaces.clear()
        self.window.build_activity.hide()
        for composer in self.window.all_composers():
            composer.set_running(False)
        self.window.agent_clock.reset()
        self.window.agent_feed.clear()
        self.window.agent_feed.hide()
        self.window.last_agent_event = ""
        if hasattr(self.window, "collaboration"):
            self.window.collaboration.reset()
        self.window.hide()

    def failed(self):
        from aedrova.desktop.loading import set_loading

        self.failed_key = self.current_action[0] if self.current_action else None
        set_loading(self, self.window.message_stack, False)
        if not self.active:
            return
        # The loader and the lock go together: a failed load must not leave the composer
        # saying "Loading conversation…" with nothing loading. A retry locks it again.
        self.hold_conversation(False)
        build = getattr(self.window, "build_dialog", None)
        if build and build.pending:
            build.invalidate()
        retryable = getattr(self.account, "last_error_retryable", False)
        self.failures += 1
        self.retry_at = time.monotonic() + min(2 ** min(self.failures, 5), 30)
        if self.current_action:
            action, self.current_action = self.current_action, None
            if action[0][0] == "send":
                pending_row = self.outbox.get(action[0][1])
                if pending_row:
                    pending_row["delivery"] = "Retrying…" if retryable else "Not sent · retry"
                    w = self.window
                    parent = pending_row["parent_id"]
                    composer = w.thread_composer if parent else w.composer
                    if (
                        w.channel_id == pending_row["channel_id"]
                        and (not parent or w.thread_id == parent)
                        and not composer.editor.toPlainText()
                    ):
                        composer.editor.setPlainText(
                            pending_row.get("_draft_text", pending_row["body"])
                        )
                        pending_row["_restored_revision"] = composer.editor.document().revision()
                        w._save_drafts()
            if retryable:
                self.queue.appendleft(action)
            else:
                self.pending.pop(action[0], None)
                self.window.notify(self.failure_notice(action[0][0]))
        self.last_view = None
        self.cache.clear()
        self.files.clear()
        self.history_done.clear()
        self.window.messages.show_messages([])
        self.window.thread_messages.show_messages([])
        for workspace in self.window.store.workspaces:
            for channel in workspace.channels:
                channel.messages.clear()
        self.window.message_stack.setCurrentIndex(1)
        if retryable:
            self.window.notify(
                "Connection interrupted. Reconnecting and retrying pending messages…"
            )
        if not self.account.service or not self.account.service.user:
            self.disconnect()
            self.window.show_account()
        elif self.outbox:
            self.render_local_messages()

    def drain_queue(self):
        if self.active and self.queue:
            QTimer.singleShot(0, self.refresh)

    def enqueue(self, key, operation, completed, *, priority=False):
        if not self.active:
            return
        if any(a[0] == key for a in self.queue) or (
            self.current_action and self.current_action[0] == key
        ):
            return
        if len(self.queue) >= 100:
            self.window.notify("Too many pending actions. Wait for the connection to recover.")
            return
        action = (key, operation, completed)
        passive = passive_action(key)
        if not passive:
            self.sync_interrupt.set()
        if priority:
            preceding = {"send", "upload"} if key[0] == "upload" else {"send"}
            position = next(
                (i for i, queued in enumerate(self.queue) if queued[0][0] not in preceding),
                len(self.queue),
            )
            self.queue.insert(position, action)
        elif not passive:
            position = next(
                (i for i, row in enumerate(self.queue) if passive_action(row[0])), len(self.queue)
            )
            self.queue.insert(position, action)
        else:
            self.queue.append(action)
        if priority:
            QTimer.singleShot(0, self.refresh)
        else:
            self.refresh()
        return True

    def channel_changed(self):
        """Show what is already known for the new channel, then sync it right away."""
        if not self.active:
            return
        w = self.window

        if self.unread_visit != (w.workspace_id, w.channel_id):
            w.messages.set_unread("")
        if w.channel_id in self.cache:
            self.render_local_messages()
        if w.channel_id:
            self.hold_conversation(self.waiting_for_messages())
        # A sync for the previous channel may still be running; stop it so this one starts now.
        self.sync_interrupt.set()
        self.refresh()

    def refresh(self):

        if not isValid(self) or not isValid(self.window) or not isValid(self.account):
            if isValid(self):
                self.active = False
                self.timer.stop()
            return
        if (
            not self.active
            or self.account.busy
            or (self.account.isVisible() and not self.queue)
            or time.monotonic() < self.retry_at
        ):
            return
        if self.queue:
            self.current_action = self.queue.popleft()
            action_key, operation, completed = self.current_action

            def done(result):
                self.current_action = None
                self.failures = 0
                self.retry_at = 0

                if self.active or action_key[0] == "upload":
                    completed(result)
                if self.active:
                    QTimer.singleShot(0, self.refresh)

            self.account.run(operation, done, background=True)
            return
        w, service = self.window, self.account.service
        workspace_id, channel_id, parent = w.workspace_id, w.channel_id, w.thread_id or None
        cached = dict(self.cache.get(channel_id, {}))
        from aedrova.desktop.loading import set_loading

        if channel_id and channel_id not in self.cache:
            if self.waiting_for_messages():
                self.hold_conversation(True)
            else:
                set_loading(self, w.message_stack, True, "feed")
        reload_metadata = self.last_view is None
        self.sync_interrupt.clear()

        def collect():
            gather = getattr(service, "gather", None) or (lambda *reads: [r() for r in reads])

            def activity():
                if hasattr(service, "meeting_activity"):
                    return service.meeting_activity()
                return None

            snapshot, meetings = gather(service.snapshot, activity)
            if meetings is not None:
                snapshot["meeting_activity"] = meetings
            allowed = {c["id"] for c in snapshot["channels"]}
            incoming = []
            reply_history = {}

            def read_cursor():
                if channel_id in allowed and hasattr(service, "channel_read_sequence"):
                    return service.channel_read_sequence(channel_id)
                return None

            def thread_reads(thread):
                sequences = [r["sequence"] for r in cached.values() if r["parent_id"] == thread]
                after = max(sequences) if sequences else None

                def page():
                    return after, service.message_page(channel_id, after=after, parent=thread)

                def history():
                    if not hasattr(service, "agent_reply_history"):
                        return None
                    try:
                        return service.agent_reply_history(workspace_id, channel_id, thread)
                    except Exception as error:
                        from aedrova.identity.service import ReadInterrupted

                        if isinstance(error, ReadInterrupted):
                            raise
                        return []

                return page, history

            if channel_id in allowed:
                threads = [None] + ([parent] if parent else [])
                cursor, *results = gather(
                    read_cursor, *(read for thread in threads for read in thread_reads(thread))
                )
                snapshot["active_read_sequence"] = cursor
                for thread, (after, page), history in zip(
                    threads, results[::2], results[1::2], strict=True
                ):
                    if (
                        after is None
                        and thread is None
                        and cursor is not None
                        and len(page) >= PAGE_SIZE
                        and min(r["sequence"] for r in page) > cursor
                    ):
                        page = service.message_page(channel_id, after=cursor)
                    incoming.extend(page)
                    if history is not None:
                        reply_history[(workspace_id, channel_id, thread)] = history
            ids = list(
                dict.fromkeys(
                    [r["id"] for r in incoming] + (list(cached) if reload_metadata else [])
                )
            )

            def interaction_reads():
                found = []
                if channel_id in allowed and hasattr(service, "message_interactions"):
                    all_ids = list(dict.fromkeys(list(cached) + [r["id"] for r in incoming]))
                    for start in range(0, len(all_ids), 100):
                        found.extend(service.message_interactions(all_ids[start : start + 100]))
                return found

            def file_reads():
                found = []
                if channel_id in allowed:
                    for start in range(0, len(ids), 100):
                        found.extend(service.attachments_for(ids[start : start + 100]))
                return found

            chat_reads = []
            if hasattr(service, "chat_inventory") and workspace_id:
                chat_reads.append(lambda: service.chat_inventory(workspace_id, section="recent"))
                if channel_id in allowed and hasattr(service, "chat_agent_progress"):
                    chat_reads.append(lambda: service.chat_agent_progress(channel_id))
            interactions, files, *chat = gather(interaction_reads, file_reads, *chat_reads)
            if chat:
                snapshot["chat"] = chat[0]
                if len(chat) > 1:
                    snapshot["chat"]["agent_progress"] = chat[1]
                channel_details = {c["id"]: c for c in snapshot["chat"].get("channels", [])}
                snapshot["channels"] = [
                    {**c, **channel_details.get(c["id"], {})} for c in snapshot["channels"]
                ]
            credentials = service.realtime_credentials()
            return snapshot, incoming, files, credentials, interactions, reply_history

        def operation():
            from aedrova.identity.service import ReadInterrupted

            batch = getattr(service, "background_read", None)
            try:
                with batch(self.sync_interrupt.is_set) if batch else nullcontext():
                    return collect()
            except ReadInterrupted:
                return None

        def loaded(result):
            if result is None and self.active and self.waiting_for_messages():
                # Interrupted by a newer request (such as a channel switch) before anything
                # arrived: keep the loader and the lock up together, and sync again now.
                QTimer.singleShot(0, self.refresh)
                return
            set_loading(self, w.message_stack, False)
            if not self.waiting_for_messages():
                self.hold_conversation(False)
            if not self.active:
                return
            if result is None:
                # Interrupted by a newer request (such as a channel switch): sync again now.
                QTimer.singleShot(0, self.refresh)
                return
            snapshot, incoming, files, credentials, interactions, reply_history = result
            self.failures = 0
            self.retry_at = 0
            allowed = {c["id"] for c in snapshot["channels"]}
            self.saved_agent_replies = {
                key: rows for key, rows in self.saved_agent_replies.items() if key[1] in allowed
            }
            for key, rows in reply_history.items():
                if self.saved_agent_replies.get(key) != rows:
                    self.last_view = None
                    self.saved_agent_replies[key] = rows
                persisted = {"agent-" + row["id"] for row in rows}
                self.agent_replies[key[:2]] = [
                    row for row in self.agent_replies.get(key[:2], []) if row["id"] not in persisted
                ]
            self.cache = {c: rows for c, rows in self.cache.items() if c in allowed}
            self.files = {m: f for m, f in self.files.items() if f["channel_id"] in allowed}
            if channel_id in allowed:
                self.cache.setdefault(channel_id, {}).update({r["id"]: r for r in incoming})
                self.opened_channels.add(channel_id)
                self.files.update({f["message_id"]: f for f in files})
                for item in interactions:
                    message_id = item["id"]
                    if message_id in self.cache[channel_id]:
                        self.cache[channel_id][message_id] = {
                            **self.cache[channel_id][message_id],
                            **item,
                        }
                        if item.get("unsent_at"):
                            self.files.pop(message_id, None)
            if self.realtime and credentials:
                self.realtime.configure(credentials)
            if (workspace_id, channel_id) != (w.workspace_id, w.channel_id):
                QTimer.singleShot(0, self.refresh)
                return
            present = self.chat_present()
            rows = list(self.cache.get(channel_id, {}).values())
            self.apply(snapshot, rows, workspace_id, channel_id)
            if present and len(incoming) < PAGE_SIZE:
                self.catchup = False

            if (
                channel_id not in getattr(w.collaboration, "manual_unread", set())
                and present
                and channel_id in allowed
                and w.messages.verticalScrollBar().value()
                >= w.messages.verticalScrollBar().maximum() - 4
            ):
                seq = max(
                    (r["sequence"] for r in rows if not r["parent_id"] or r["parent_id"] == parent),
                    default=0,
                )
                cursor = snapshot.get("active_read_sequence") or 0
                if seq > max(cursor, self.read_marked.get(channel_id, 0)):
                    self.enqueue(
                        ("read", channel_id, seq),
                        lambda: service.rpc(
                            "mark_channel_read", {"p_channel": channel_id, "p_sequence": seq}
                        ),
                        lambda _: self.read_marked.update({channel_id: seq}),
                    )
            if len(incoming) >= PAGE_SIZE:
                QTimer.singleShot(0, self.refresh)

        self.account.run(operation, loaded, background=True)

    def load_older(self, parent=None):
        if not self.active:
            return
        channel = self.window.channel_id
        if not channel or (channel, parent) in self.history_done:
            return
        rows = [r for r in self.cache.get(channel, {}).values() if r["parent_id"] == parent]
        if not rows:
            self.refresh()
            return
        before = min(r["sequence"] for r in rows)
        service = self.account.service

        def operation():
            records = service.message_page(channel, before=before, parent=parent)
            return records, service.attachments_for([r["id"] for r in records])

        def loaded(result):
            records, files = result
            self.cache.setdefault(channel, {}).update({r["id"]: r for r in records})
            self.files.update({f["message_id"]: f for f in files})
            if len(records) < PAGE_SIZE:
                self.history_done.add((channel, parent))
            self.last_view = None

        self.enqueue(("older", channel, parent, before), operation, loaded)

    def note_unread_line(self, w, count, cursor=None):
        """Keep the first missed message in place as the read cursor advances."""
        key = (w.workspace_id, w.channel_id)
        new_visit = self.unread_visit != key
        if new_visit:
            self.unread_visit = key
            self.unread_message = ""
            self.catchup = True
        if self.catchup:
            theirs = [
                m for m in w.channel.messages if not m.mine and not m.unsent and m.sequence > 0
            ]
            first = (
                next((m for m in theirs if m.sequence > cursor), None)
                if cursor is not None
                else (theirs[-count] if 0 < count <= len(theirs) else None)
            )
            if first is not None:
                self.unread_message = first.id
                self.catchup = False
        w.messages.set_unread(self.unread_message)

    def apply(self, snapshot, rows, workspace_id, channel_id):
        teammate_dialog = getattr(self.window, "teammates_dialog", None)
        if teammate_dialog and not teammate_dialog.closed:
            if not teammate_dialog.valid() or not any(
                m["workspace_id"] == teammate_dialog.workspace
                and m["user_id"] == teammate_dialog.user
                for m in snapshot["members"]
            ):
                teammate_dialog.reject()
            elif not teammate_dialog.busy and teammate_dialog.rows != [
                r
                for r in snapshot.get("ai_teammates", [])
                if r["workspace_id"] == teammate_dialog.workspace
            ]:
                teammate_dialog.refresh()
        memory = getattr(self.window, "memory_dialog", None)
        if memory and not memory.closed:
            memory.check_access(snapshot)
        shared = getattr(self.window, "shared_build_dialog", None)
        if shared and not shared.closed:
            shared.check_access(snapshot)
        build = getattr(self.window, "build_dialog", None)
        if build:
            build.verify_access(snapshot)
        w = self.window
        self.outbox = {
            i: r
            for i, r in self.outbox.items()
            if r["channel_id"] in {c["id"] for c in snapshot["channels"]}
        }
        server_ids = {r["id"] for r in rows}
        verified_files = {f["id"] for f in self.files.values()}
        self.outbox = {
            i: r
            for i, r in self.outbox.items()
            if not r.get("_upload_id") or r["_upload_id"] not in verified_files
        }
        for identifier in server_ids:
            self.outbox.pop(identifier, None)
        rows = rows + [dict(r) for r in self.outbox.values() if r["channel_id"] == channel_id]
        allowed_channels = {c["id"] for c in snapshot["channels"]}
        self.reaction_edits = {
            k: v for k, v in self.reaction_edits.items() if k[0] in allowed_channels
        }
        rows = self.pin_overlay(self.reaction_overlay(rows, channel_id), channel_id)
        self.account.snapshot = snapshot
        if hasattr(w, "collaboration"):
            w.collaboration.sync(snapshot)
        view = (snapshot, rows, workspace_id, channel_id, dict(self.files))
        # Skip only when nothing changed and the window still shows that channel. Reopening a
        # conversation the person just left gives the same view, and must still open it.
        if (
            not self.catchup
            and view == self.last_view
            and (w.workspace_id, w.channel_id) == (workspace_id, channel_id)
        ):
            return
        self.last_view = view
        cursor = w.composer.editor.textCursor()
        position, anchor = cursor.position(), cursor.anchor()
        old_workspace = w.workspace_id
        spaces = workspaces_from_snapshot(snapshot, str(self.account.service.user.id))
        if not spaces:
            self.disconnect()
            self.account.loaded(snapshot)
            self.account.show()
            return
        w._save_drafts()
        w.store.workspaces = spaces
        w.workspace_id = next((x.id for x in spaces if x.id == workspace_id), spaces[0].id)
        from aedrova.desktop.bud_device import sync_device

        sync_device(self)
        self.account.remember_workspace(w.workspace_id)
        w.workspace_usage.sync_scope()
        channels = w.workspace.channels
        w.channel_id = next((c.id for c in channels if c.id == channel_id), channels[0].id)
        allowed = {(space.id, c.id) for space in spaces for c in space.channels}
        w.store.drafts = {k: v for k, v in w.store.drafts.items() if k[:2] in allowed}
        if w.channel_id == channel_id:
            names = {
                r["user_id"]: r["display_name"]
                for r in snapshot.get("directory", [])
                if r["workspace_id"] == workspace_id
            }
            w.channel.messages = message_tree(
                self.with_agent_replies(rows, workspace_id, channel_id),
                str(self.account.service.user.id),
                directory=names,
                attachments=self.files,
            )
        w._populate_rail()
        w._populate_channels()
        unread = {r["channel_id"]: r["unread"] for r in snapshot.get("unread", [])}
        for listing in (w.channel_list, w.dm_list):
            for i in range(listing.count()):
                item = listing.item(i)
                if item.data(Qt.ItemDataRole.UserRole + 1) == "bud":
                    continue
                count = unread.get(item.data(Qt.ItemDataRole.UserRole), 0)
                item.setData(UNREAD_ROLE, count)
                item.setToolTip(f"{count} unread messages")
        cursor = snapshot.get("active_read_sequence") if w.channel_id == channel_id else None
        self.note_unread_line(w, unread.get(w.channel_id, 0), cursor)
        w._load_channel()
        if old_workspace != w.workspace_id or not getattr(self, "pages_ready", False):
            w._render_pages()
            self.pages_ready = True
        if w.channel_id == channel_id:
            from PySide6.QtGui import QTextCursor

            cursor = w.composer.editor.textCursor()
            end = len(w.composer.editor.toPlainText().encode("utf-16-le")) // 2
            if (cursor.position(), cursor.anchor()) != (position, anchor):
                cursor.setPosition(min(anchor, end))
                cursor.setPosition(min(position, end), QTextCursor.MoveMode.KeepAnchor)
                w.composer.editor.setTextCursor(cursor)
        if w.thread_id:
            parent = next((m for m in w.channel.messages if m.id == w.thread_id), None)
            if parent:
                w.thread_messages.show_messages([parent, *parent.replies])
                w.thread_title.setText(f"Thread · {len(parent.replies)} replies")
            else:
                w.close_thread()
        if hasattr(w, "collaboration"):
            preview_messages = list(w.channel.messages)
            if w.thread_id:
                parent = next((m for m in w.channel.messages if m.id == w.thread_id), None)
                if parent:
                    preview_messages.extend(parent.replies)
            w.collaboration.previews.load(preview_messages)
        self.hold_conversation(self.waiting_for_messages())
        if not w.notice_timer.isActive():
            self.reset_notice()

    def render_local_messages(self):
        w = self.window
        if not self.active or not w.store.workspaces:
            return
        rows = list(self.cache.get(w.channel_id, {}).values())
        ids = {r["id"] for r in rows}
        rows += [
            r
            for r in self.outbox.values()
            if r["channel_id"] == w.channel_id and r["id"] not in ids
        ]
        rows = self.pin_overlay(self.reaction_overlay(rows, w.channel_id), w.channel_id)
        names = {
            r["user_id"]: r["display_name"]
            for r in self.account.snapshot.get("directory", [])
            if r["workspace_id"] == w.workspace_id
        }
        w.channel.messages = message_tree(
            self.with_agent_replies(rows, w.workspace_id, w.channel_id),
            str(self.account.service.user.id),
            directory=names,
            attachments=self.files,
        )
        w.messages.show_messages(w.channel.messages)
        w.sync_pinned_banner()
        if hasattr(w, "collaboration"):
            w.collaboration.previews.load(w.channel.messages)
        w.message_stack.setCurrentIndex(
            0 if w.messages.model().rowCount() or w.messages.agent_visible else 1
        )
        if w.thread_id:
            parent = next((m for m in w.channel.messages if m.id == w.thread_id), None)
            if parent:
                w.thread_messages.show_messages([parent, *parent.replies])

    def with_agent_replies(self, rows, workspace, channel):
        replies = list(self.agent_replies.get((workspace, channel), []))
        parents = (None, self.window.thread_id) if self.window.thread_id else (None,)
        for parent in parents:
            for item in self.saved_agent_replies.get((workspace, channel, parent), ()):
                replies.append(
                    {
                        **item,
                        "id": "agent-" + item["id"],
                        "sender_id": "agent:" + item["agent_name"],
                        "_bud_avatar": item.get("bud_avatar"),
                        "_reply_to": item.get("prompt_id"),
                        "sequence": 0,
                    }
                )
        ids = {r["id"] for r in rows}
        live = getattr(self.window, "completed_agent_response", None)
        if live and live[:2] == (workspace, channel):
            ids.add(live[5])
        return list(rows) + list({r["id"]: r for r in replies if r["id"] not in ids}.values())

    def report_agent_progress(self, prompt, phase):
        service = self.account.service
        if not prompt or not hasattr(service, "report_chat_agent_progress"):
            return

        def publish():
            try:
                service.report_chat_agent_progress(prompt, phase)
            except Exception:
                return

        self.enqueue(("agent-progress", prompt, phase), publish, lambda _: None)

    def complete_agent_reply(
        self,
        workspace,
        channel,
        text,
        author,
        parent=None,
        prompt_id=None,
        *,
        sent_at=None,
        source_channels=None,
        response_id=None,
        bud_avatar=None,
        share=True,
    ):
        self.window.workspace_usage.refresh(workspace)
        key = (workspace, channel)
        try:
            identifier = str(UUID((response_id or "").removeprefix("agent-")))
        except ValueError:
            identifier = str(uuid4())
        avatar = dict(bud_avatar or {})
        replies = self.agent_replies.setdefault(key, [])
        replies.append(
            {
                "id": "agent-" + identifier,
                "sender_id": "agent:" + author,
                "agent_name": author,
                "_bud_avatar": avatar,
                "body": text,
                "channel_id": channel,
                "parent_id": parent,
                "created_at": sent_at or datetime.now(UTC).isoformat(),
                "sequence": 0,
                "_reply_to": prompt_id,
            }
        )
        if self.window.workspace_id == workspace and self.window.channel_id == channel:
            self.render_local_messages()

        service = self.account.service
        if hasattr(service, "save_agent_reply"):
            parameters = dict(
                p_id=identifier,
                p_workspace=workspace,
                p_channel=channel,
                p_parent=parent,
                p_prompt=prompt_id,
                p_agent=author[:80],
                p_body=text,
                p_avatar=avatar,
                p_sources=sorted(set(source_channels or ()) - {channel}),
            )

            def save_history(parameters=parameters):
                try:
                    if service.save_agent_reply(parameters) != identifier:
                        return False
                    if share and prompt_id and hasattr(service, "publish_chat_agent_reply"):
                        try:
                            service.publish_chat_agent_reply(identifier)
                        except Exception:
                            return None
                    return True
                except Exception:
                    return False

            def history_saved(saved):
                if saved is False:
                    self.window.notify("This reply could not be saved to history.")
                elif saved is None:
                    self.window.notify("Reply saved for you. It couldn’t sync to teammates.")

            if not self.enqueue(("agent-reply", identifier), save_history, history_saved):
                history_saved(False)

        if (
            share
            and parent is None
            and source_channels is not None
            and hasattr(service, "save_shared_agent_work")
        ):
            row = next(
                (
                    r
                    for r in self.account.snapshot.get("channels", [])
                    if r["id"] == channel and r["workspace_id"] == workspace
                ),
                None,
            )
            if row and row.get("kind", "channel") == "channel":
                parameters = dict(
                    p_id=identifier,
                    p_workspace=workspace,
                    p_channel=channel,
                    p_agent=author[:80],
                    p_body=text,
                    p_sources=sorted(set(source_channels) | {channel}),
                )

                def save():
                    try:
                        return service.save_shared_agent_work(parameters)
                    except Exception:
                        return {"failed": True}

                def saved(result):
                    if isinstance(result, dict) and (
                        result.get("setup_required") or result.get("failed")
                    ):
                        self.window.notify(
                            "Reply is visible here, but shared agent context could not sync. "
                            "Check the shared-context database setup and connection."
                        )

                self.enqueue(("shared-agent-work", identifier), save, saved)

    def send(self, text, parent_id=None, *, composer=None):
        w = self.window
        if not w.channel_id or not text.strip() or len(text.strip()) > 10000:
            w.notify("Write a message of 1–10,000 characters in an available channel.")
            return
        channel_id = w.channel_id
        key = (channel_id, parent_id, text.strip())
        message_id = self.pending.setdefault(key, str(uuid4()))
        editor = composer or (w.thread_composer if parent_id else w.composer)
        service = self.account.service

        def operation():
            return service.rpc(
                "send_message",
                {
                    "p_id": message_id,
                    "p_channel": channel_id,
                    "p_body": text.strip(),
                    "p_parent": parent_id,
                },
            )

        def sent(_):
            self.pending.pop(key, None)
            pending_row = self.outbox.get(message_id, {})
            restored = pending_row.get("_restored_revision")
            pending_row["delivery"] = ""
            if (
                restored is not None
                and w.channel_id == channel_id
                and (not parent_id or w.thread_id == parent_id)
                and editor.editor.document().revision() == restored
                and editor.submission_text() == text.strip()
            ):
                editor.clear()
                w._save_drafts()
            self.render_local_messages()

            w.notify("Message sent.")

        accepted = self.enqueue(("send", message_id), operation, sent, priority=True)
        if not accepted:
            return
        self.outbox[message_id] = {
            "id": message_id,
            "channel_id": channel_id,
            "sender_id": str(service.user.id),
            "body": text.strip(),
            "parent_id": parent_id,
            "created_at": datetime.now(UTC).isoformat(),
            "sequence": 0,
            "local": True,
            "delivery": "Sending…",
            "_draft_text": editor.editor.toPlainText() or text.strip(),
        }
        editor.clear_submission(text)
        w._save_drafts()
        self.render_local_messages()
        view = w.thread_messages if parent_id else w.messages
        view.scrollToBottom()
        view.animate_sent(message_id)
        return message_id

    def pin_overlay(self, rows, channel):
        return [
            {**row, "pinned": self.pending_pins[(channel, row["id"])]}
            if not row.get("unsent_at") and (channel, row["id"]) in self.pending_pins
            else row
            for row in rows
        ]

    def set_pin(self, message_id, present):
        channel = self.window.channel_id
        row = self.cache.get(channel, {}).get(message_id)
        if not row or row.get("unsent_at") or message_id in self.outbox:
            self.window.notify("This message must finish sending before it can be pinned.")
            return
        service = self.account.service
        if getattr(service, "collaboration_available", None) is False:
            self.window.notify("Run the chat collaboration SQL migration, then restart Aedrova.")
            return
        key = (channel, message_id)
        already_pending = key in self.pending_pins
        self.pending_pins[key] = present
        self.render_local_messages()
        if not already_pending:
            self.submit_pin(key)

    def submit_pin(self, key):
        channel, message_id = key
        service = self.account.service
        present = self.pending_pins[key]

        def operation():
            try:
                service.rpc(
                    "chat_action",
                    {
                        "p_action": "pinned",
                        "p_data": {"message": message_id, "present": present},
                    },
                )
                return True
            except Exception:
                return False

        def completed(accepted):
            if self.account.service is not service or key not in self.pending_pins:
                return
            row = self.cache.get(channel, {}).get(message_id)
            if accepted and row is not None:
                self.cache[channel][message_id] = {**row, "pinned": present}
            if self.pending_pins[key] != present:
                self.submit_pin(key)
                return
            self.pending_pins.pop(key)
            self.last_view = None
            if self.window.channel_id == channel:
                self.render_local_messages()
                if not accepted:
                    self.window.notify(
                        "Pin change could not be confirmed. Check your access and retry."
                    )

        if not self.enqueue(("pin", *key), operation, completed, priority=True):
            self.pending_pins.pop(key, None)
            if self.window.channel_id == channel:
                self.render_local_messages()
                self.window.notify("Pin change could not be queued. Try again shortly.")

    def reaction_overlay(self, rows, channel):
        edits = [(key, value) for key, value in self.reaction_edits.items() if key[0] == channel]
        result = []
        for row in rows:
            for (_, message_id, emoji), edit in edits:
                if row["id"] == message_id:
                    row = with_reaction(row, emoji, edit["present"])
            result.append(row)
        return result

    def submit_reaction(self, key):
        if key in self.reaction_jobs or key not in self.reaction_edits:
            return
        channel, message_id, emoji = key
        service = self.account.service
        user = str(service.user.id)
        self.reaction_jobs.add(key)

        def operation():
            edit = dict(self.reaction_edits.get(key, {}))
            if not edit:
                return {"cancelled": True}
            try:
                service.rpc(
                    "set_message_reaction",
                    {"p_message": message_id, "p_emoji": emoji, "p_present": edit["present"]},
                )
                items = (
                    service.message_interactions([message_id])
                    if hasattr(service, "message_interactions")
                    else []
                )
                return {"edit": edit, "items": items}
            except Exception:
                return {"edit": edit, "error": True}

        def done(result):
            if (
                not self.active
                or self.account.service is not service
                or str(service.user.id) != user
            ):
                return
            self.reaction_jobs.discard(key)
            current = self.reaction_edits.get(key)
            row = self.cache.get(channel, {}).get(message_id)
            if not current or not row or result.get("cancelled"):
                self.reaction_edits.pop(key, None)
                return
            acknowledged = result["edit"]
            if not result.get("error"):
                item = next((r for r in result["items"] if r["id"] == message_id), None)
                self.cache[channel][message_id] = (
                    {**row, **item} if item else with_reaction(row, emoji, acknowledged["present"])
                )
            if current["version"] != acknowledged["version"]:
                self.submit_reaction(key)
            else:
                self.reaction_edits.pop(key, None)
                if result.get("error"):
                    self.window.notify(
                        "Reaction could not be confirmed. Check connection or access."
                    )
            self.last_view = None
            if self.window.channel_id == channel:
                self.render_local_messages()

        if not self.enqueue(("reaction", *key), operation, done, priority=True):
            self.reaction_jobs.discard(key)
            self.reaction_edits.pop(key, None)
            self.render_local_messages()
            self.window.notify("Reaction not saved. Wait for pending actions, then try again.")

    def interact(self, message_id, emoji=None, present=True):
        channel = self.window.channel_id
        service = self.account.service
        row = self.cache.get(channel, {}).get(message_id)
        if not row or row.get("unsent_at") or message_id in self.outbox:
            self.window.notify("Wait for this message to finish sending.")
            return
        if emoji is None and row["sender_id"] != str(service.user.id):
            self.window.notify("Only the sender can unsend a message.")
            return
        if emoji is not None:
            key = (channel, message_id, emoji)
            previous = self.reaction_edits.get(key, {})
            self.reaction_edits[key] = {
                "present": bool(present),
                "version": previous.get("version", 0) + 1,
            }
            self.render_local_messages()
            self.submit_reaction(key)
            return
        name = "unsend_message" if emoji is None else "set_message_reaction"
        params = {"p_message": message_id}
        if emoji is not None:
            params.update(p_emoji=emoji, p_present=present)

        def done(_):
            self.last_view = None
            self.window.notify("Message unsent." if emoji is None else "Reaction updated.")

        self.enqueue((name, message_id, emoji, present), lambda: service.rpc(name, params), done)

    def dm_feedback(self, name):
        """Say at once that a conversation is opening; the returned call clears it."""
        from aedrova.desktop.loading import set_loading

        w = self.window
        text = f"Opening your conversation with {name}…" if name else "Opening your conversation…"
        w.notify(text)
        set_loading(self, w.message_stack, True, "feed")

        def finish():
            set_loading(self, w.message_stack, False)
            if w.notice.text() == text:
                w.notice.hide()

        return finish

    def start_dm(self):
        if not self.active:
            return
        service = self.account.service
        workspace = self.window.workspace_id

        def choose(snapshot):
            if (
                not self.active
                or self.window.workspace_id != workspace
                or self.account.service is not service
            ):
                return
            people = [
                r
                for r in snapshot.get("directory", [])
                if r["workspace_id"] == workspace and r["user_id"] != str(service.user.id)
            ]
            buds = [b for b in snapshot.get("dots", []) if b["workspace_id"] == workspace]
            selected = choose_conversation(self.window, people, buds)
            if (
                not selected
                or not self.active
                or self.window.workspace_id != workspace
                or self.account.service is not service
            ):
                return
            kind, recipient = selected
            if kind == "bud":
                if recipient not in {b["id"] for b in buds}:
                    return
                from aedrova.desktop.bud_chat import open_bud_chat

                self.account.snapshot["dots"] = snapshot.get("dots", [])
                open_bud_chat(self.window, recipient)
                return
            if kind != "person" or recipient not in {p["user_id"] for p in people}:
                return

            def create():
                identifier = service.rpc(
                    "start_direct_message", {"p_workspace": workspace, "p_user": recipient}
                )
                return identifier, service.snapshot()

            person = next((p for p in people if p["user_id"] == recipient), {})
            finish = self.dm_feedback(person.get("display_name", ""))

            def opened(result):
                finish()
                if (
                    not self.active
                    or self.window.workspace_id != workspace
                    or self.account.service is not service
                ):
                    return
                identifier, data = result
                self.apply(data, [], workspace, identifier)

            if not self.enqueue(("dm", workspace, recipient), create, opened):
                finish()

        choose(self.account.snapshot)

    def draft_publisher(self, path, parent=None):
        """What Send does with a staged file: upload it to the conversation it was staged in."""
        channel = self.window.channel_id
        if not self.active or not channel:
            return None

        def publish():
            if self.window.channel_id != channel:
                self.window.notify("Return to the original conversation to send this file.")
                return
            self.upload(path, parent=parent)

        return publish

    def upload(self, path=None, *, parent=None, voice_data=None, completed=None, cancelled=None):
        if not self.active or not self.window.channel_id:
            return
        from aedrova.identity.service import IdentityService

        if isinstance(self.account.service, IdentityService):
            from aedrova.agents.managed import application_origin
            from aedrova.identity.media import warm_upload_verifier

            try:
                origin = application_origin()
                if origin:
                    warm_upload_verifier(origin)
            except ValueError:
                pass
        if voice_data is None and (not path or isinstance(path, bool)):
            parent = parent or (
                self.window.thread_id if self.window.thread_composer.editor.hasFocus() else None
            )
            paths, _ = QFileDialog.getOpenFileNames(self.window, "Attach files · up to 10 MB each")
            if len(paths) > 10:
                self.window.notify("Choose up to 10 files at a time.")
                return False
            composer = self.window.thread_composer if parent else self.window.composer
            composer.stage_files(paths)
            return bool(paths)
        if not path:
            return
        from aedrova.desktop.upload_progress import UploadProgress

        composer = self.window.thread_composer if parent else self.window.composer
        if sum(key[0] == "upload" for key in self.pending) >= 10:
            self.window.notify("Finish or dismiss uploads before adding more files.")
            return

        channel = self.window.channel_id
        service = self.account.service
        user_id = str(service.user.id)
        key = ("upload", channel, parent, str(Path(path).resolve()))
        if key in self.pending:
            return False
        identifier = self.pending.setdefault(key, str(uuid4()))
        progress = UploadProgress(composer, Path(path).name)
        progress.hide()

        local_id = "upload-" + identifier
        self.outbox[local_id] = {
            "id": local_id,
            "channel_id": channel,
            "sender_id": user_id,
            "body": "Shared a file: " + Path(path).name,
            "parent_id": parent,
            "created_at": datetime.now(UTC).isoformat(),
            "sequence": 0,
            "local": True,
            "delivery": "Sending…",
            "_upload_id": identifier,
            "_attachment": {"filename": Path(path).name},
            "_cancel": progress.cancel,
        }
        self.render_local_messages()
        view = self.window.thread_messages if parent else self.window.messages
        view.scrollToBottom()
        view.animate_sent(local_id)

        def stopped():
            from shiboken6 import isValid

            return (
                not isValid(self)
                or not isValid(self.window)
                or not isValid(progress)
                or progress.cancelled.is_set()
                or bool(cancelled and cancelled())
                or not self.active
                or self.account.service is not service
                or service.user is None
                or str(service.user.id) != user_id
            )

        def operation(transport):
            import tempfile

            temporary = None
            try:
                source = path
                if voice_data is not None:
                    temporary = tempfile.TemporaryDirectory(prefix="aedrova-voice-upload-")
                    source = Path(temporary.name) / Path(path).name
                    source.write_bytes(voice_data)
                result = transport.upload_attachment(
                    identifier,
                    channel,
                    source,
                    parent,
                    cancelled=stopped,
                    progress=progress.updated.emit,
                )
                publication = {"shared": bool(result), "message_id": result}

                if result and hasattr(transport, "client") and not stopped():
                    try:
                        rows = (
                            transport.client.table("messages")
                            .select("id,sender_id,body,channel_id,parent_id,created_at,sequence")
                            .eq("id", result)
                            .eq("channel_id", channel)
                            .limit(1)
                            .execute()
                            .data
                        )
                        files = transport.attachments_for([result])
                        if rows:
                            publication.update(rows=rows, files=files)
                    except Exception:
                        pass
                return publication
            except ValueError as error:
                return {"error": str(error), "rejected": True}
            except Exception:
                return {"error": "Could not confirm upload. Check the chat before trying again."}
            finally:
                if temporary is not None:
                    temporary.cleanup()
                if transport is not service:
                    transport.close_context()

        def done(result):
            from shiboken6 import isValid

            self.upload_jobs.pop(identifier, None)
            if self.pending.get(key) == identifier:
                self.pending.pop(key, None)
            if (
                not isValid(self)
                or not isValid(self.window)
                or not isValid(self.account)
                or not self.active
                or self.account.service is not service
                or service.user is None
                or str(service.user.id) != user_id
            ):
                return
            allowed = {c["id"] for c in self.account.snapshot.get("channels", [])}
            local = self.outbox.get(local_id)
            if local:
                local.pop("_cancel", None)
            if channel not in allowed:
                self.outbox.pop(local_id, None)
            elif result.get("shared"):
                self.outbox.pop(local_id, None)
                if local:
                    local["id"] = result["message_id"]
                    local["delivery"] = ""
                    self.outbox[local["id"]] = local
            elif result.get("error") and local:
                local["delivery"] = (
                    "Not sent · attach again"
                    if result.get("rejected")
                    else "Delivery unconfirmed · check connection"
                )
            else:
                self.outbox.pop(local_id, None)
            if result.get("rows") and channel in allowed:
                self.cache.setdefault(channel, {}).update({r["id"]: r for r in result["rows"]})
                self.files.update({f["message_id"]: f for f in result.get("files", [])})
                for row in result["rows"]:
                    self.outbox.pop(row["id"], None)
            if self.window.channel_id == channel:
                self.render_local_messages()
            if isValid(progress):
                progress.complete(
                    result.get("error")
                    or (
                        "Shared · verified securely" if result.get("shared") else "Upload cancelled"
                    ),
                    success=bool(result.get("shared")),
                )
                if not result.get("shared"):
                    progress.deleteLater()
            if completed:
                completed(result)
            QTimer.singleShot(0, self.refresh)

        def prepare():
            if stopped():
                return None
            factory = getattr(service, "fork_for_context", None)
            if factory is None:
                return {"inline": operation(service)}
            try:
                return {"transport": factory()}
            except Exception:
                return {"error": "Could not prepare upload. Check your connection and retry."}

        def prepared(value):
            transport = (value or {}).get("transport")
            if stopped():
                if transport:
                    transport.close_context()
                done({"shared": False})
                return
            if not transport:
                done((value or {}).get("inline", value or {"shared": False}))
                return
            from aedrova.desktop.account import AccountJob

            job = AccountJob(lambda: operation(transport))
            self.upload_jobs[identifier] = job
            job.signals.finished.connect(
                lambda result, ok: done(result if ok else {"error": "Upload interrupted. Retry."})
            )
            self.upload_pool.start(job)

        queued = self.enqueue(key, prepare, prepared, priority=True)
        if not queued:
            self.pending.pop(key, None)
            self.outbox.pop(local_id, None)
            self.render_local_messages()
            progress.complete("Already queued or unavailable. Your file was not added twice.")
        return bool(queued)

    def dismiss_local_message(self, identifier):
        row = self.outbox.get(identifier)
        if row and row.get("delivery") and row["delivery"] not in {"Sending…", "Retrying…"}:
            self.outbox.pop(identifier, None)
            self.render_local_messages()

    def cancel_local_upload(self, identifier):
        row = self.outbox.get(identifier)
        if row and row.get("delivery") == "Sending…" and row.get("_cancel"):
            row["_cancel"]()

    def download(self):
        if not self.active:
            return
        view = (
            self.window.thread_messages
            if self.window.thread_messages.hasFocus()
            else self.window.messages
        )
        index = view.currentIndex()
        message = index.data(MESSAGE_ROLE) if index.isValid() else None
        if message is None or not message.attachment_id:
            self.window.notify("Select a message with a file before saving it.")
            return
        destination, _ = QFileDialog.getSaveFileName(
            self.window, "Save attachment", Path(message.attachment).name
        )
        if not destination:
            return
        service, identifier = self.account.service, message.attachment_id

        def operation():
            data = service.download_attachment(identifier)
            save_download(destination, data)

        self.enqueue(
            ("download", identifier, destination),
            operation,
            lambda _: self.window.notify("File saved."),
        )
