"""The desktop side of notifications: delivery, sound, sync and click-through.

Every event source calls `emit(window, ...)`. The controller asks the rules in
`aedrova.notifications.service` what to do, stores the record for the notification
center, shows a native banner, plays at most one sound per burst and keeps the server copy
in step so read state follows the person to their other devices.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import QObject, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid

from aedrova.notifications import settings as settings_module
from aedrova.notifications import sounds as sound_library
from aedrova.notifications.model import Destination, Notification
from aedrova.notifications.service import Context, NotificationService, present
from aedrova.notifications.store import NotificationStore

FLUSH_MS = 1000
POLL_MS = 60_000
WAKE_DEBOUNCE_MS = 1500
# Keys of events the server raises; every other key was recorded by one of the person's devices.
SERVER_EVENTS = ("chat:", "bud-reply:", "bud-report:", "invite:", "role:")
SERVER_TYPES = {
    "mention": "people.mention",
    "dm": "people.message",
    "reply": "people.message",
    "channel": "people.message",
}


def data_folder():
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return Path(location or Path.home() / ".aedrova") / "notifications"


class SoundPlayer(QObject):
    """Short sounds through Qt Multimedia, which Aedrova already uses for voice messages."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.effects = {}

    def play(self, path, volume):
        if not path or volume <= 0:
            return False
        try:
            from PySide6.QtMultimedia import QSoundEffect
        except ImportError:
            return False
        key = str(path)
        effect = self.effects.get(key)
        if effect is None:
            effect = QSoundEffect(self)
            effect.setSource(QUrl.fromLocalFile(key))
            self.effects[key] = effect
        effect.setVolume(max(0.0, min(1.0, volume)))
        effect.play()
        return True


class NotificationController(QObject):
    changed = Signal()  # the feed or the unread count changed
    permission_changed = Signal(str)

    def __init__(self, window, *, folder=None):
        super().__init__(window)
        self.window = window
        self.settings = settings_module.load(window.settings)
        if not window.settings.contains(settings_module.SETTINGS_KEY) and not window.settings.value(
            "notifyActivity", True, type=bool
        ):
            self.settings.enabled = False  # the earlier single switch was turned off
        self.service = NotificationService(self.settings)
        self.folder = Path(folder) if folder else data_folder()
        self.store = NotificationStore(None)
        self.user_id = None
        self._backend = None
        self.sound_player = SoundPlayer(self)
        self.server_available = True
        self.syncing = False
        self.last_delivered = None  # for the settings page's test result
        self.flush_timer = QTimer(self)
        self.flush_timer.setInterval(FLUSH_MS)
        self.flush_timer.timeout.connect(self.flush)
        self.flush_timer.start()
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(POLL_MS)
        self.poll_timer.timeout.connect(self.sync)
        self.wake_timer = QTimer(self)
        self.wake_timer.setSingleShot(True)
        self.wake_timer.setInterval(WAKE_DEBOUNCE_MS)
        self.wake_timer.timeout.connect(self.sync)
        self.watched_wakeups = None
        # Set the banner delegate early, so clicks on banners left from earlier runs come here.
        QTimer.singleShot(0, self, lambda: self.backend)

    # Identity ----------------------------------------------------------------------

    @property
    def backend(self):
        if self._backend is None:
            from aedrova.desktop import notify_native

            icon = QApplication.instance().windowIcon() if QApplication.instance() else None
            icon_path = Path(__file__).resolve().parent / "assets" / "aedrova.ico"
            self.use_backend(notify_native.create(self, icon=icon, icon_path=icon_path))
        return self._backend

    def use_backend(self, backend):
        """Deliver banners through `backend`; clicks and permission changes come back here."""
        self._backend = backend
        # Native callbacks can arrive on another thread; queue them onto Qt's.
        backend.activated.connect(self.activate, Qt.ConnectionType.QueuedConnection)
        backend.permission_changed.connect(
            self.permission_changed, Qt.ConnectionType.QueuedConnection
        )

    def current_user_id(self):
        user = self.window.current_user() if hasattr(self.window, "current_user") else None
        return str(user.id) if user else None

    def ensure_user(self):
        """Open this person's records when the signed-in account changes; close the last's."""
        user = self.current_user_id()
        if user == self.user_id:
            return user
        if self.user_id:
            self.store.save()
        self.user_id = user
        self.store = NotificationStore(self.folder / f"{user}.json" if user else None)
        self.service = NotificationService(self.settings)
        self.service.remember(self.store.delivered)
        self.service.remember(self.store.records)
        self.server_available = True
        if user:
            self.poll_timer.start()
            QTimer.singleShot(0, self, self.sync)
        else:
            self.poll_timer.stop()
        self.changed.emit()
        return user

    def signed_out(self):
        """Forget nothing on disk for the person; just stop showing their records."""
        self.ensure_user()

    def workspaces(self):
        account = getattr(self.window, "account_dialog", None)
        snapshot = getattr(account, "snapshot", None) or {}
        rows = snapshot.get("workspaces")
        if rows is None:
            return None
        return {str(row["id"]) for row in rows if row.get("id")}

    def context(self):
        return Context(
            user_id=self.ensure_user(),
            workspaces=self.workspaces(),
            app_active=QApplication.applicationState() == Qt.ApplicationState.ApplicationActive,
            viewing=self.viewing,
        )

    def viewing(self, destination: Destination):
        """True when the person is looking at the place this notification leads to."""
        w = self.window
        if not w.isVisible() or w.isMinimized():
            return False
        if destination.bud_id or destination.task_id:
            chat = getattr(w, "bud_chat", None)
            return bool(
                chat
                and not getattr(chat, "closed", True)
                and chat.isVisible()
                and chat.isActiveWindow()
                and destination.bud_id
                and chat.bud.get("id") == destination.bud_id
            )
        if destination.build_id:
            build = getattr(w, "build_dialog", None)
            return bool(build and build.isVisible() and build.isActiveWindow())
        if not w.isActiveWindow():
            return False
        if destination.workspace_id and destination.workspace_id != w.workspace_id:
            return False
        if destination.thread_id:
            return destination.thread_id == getattr(w, "thread_id", "")
        if destination.channel_id:
            return destination.channel_id == w.channel_id
        return False

    # Delivery ----------------------------------------------------------------------

    def emit(self, notification: Notification, *, persist=True):
        """Offer one notification to the rules and act on the decision."""
        context = self.context()  # first, since a new sign-in replaces the service
        decision = self.service.submit(notification, context)
        self.apply(decision, persist=persist)
        return decision

    def apply(self, decision, *, persist=True):
        n = decision.notification
        if decision.record and not decision.summary:
            stored = self.store.add(n)
            if persist and not n.server_id and self.user_id:
                self.store.queue("record", {"notification": stored.to_record()})
            self.changed.emit()
        if not decision.summary:
            self.store.mark_delivered(n.key)
        if decision.reason == "viewing" and n.server_id:
            self.store.queue("read", {"keys": [n.key]})  # seen in place; other devices agree
        shown = False
        if decision.desktop:
            shown = self.show_banner(n, decision.sound)
        if decision.sound and not (shown and self.backend.plays_sound):
            self.play_sound(decision.sound)
        if decision.record or decision.desktop:
            self.store.save()
            self.push_outbox()

    def show_banner(self, n, sound=None):
        from aedrova.desktop.notify_native import AUTHORIZED, NOT_DETERMINED, group_id

        backend = self.backend
        if backend.permission() == NOT_DETERMINED:
            # Ask in context, the first time something is worth a banner.
            backend.request_permission()
            return False
        if backend.permission() != AUTHORIZED:
            return False
        title, body = present(n, self.settings)
        path = self.sound_path(sound) if sound and backend.plays_sound else None
        try:
            shown = backend.show(n.key, title, body, group=group_id(n.group_key), sound=path)
        except Exception:
            shown = False
        if shown:
            self.last_delivered = n.key
        return shown

    def sound_path(self, sound):
        chosen = self.settings.sound_for(sound)
        if chosen == "none":
            return None
        return sound_library.resolve(chosen, self.settings.custom_sounds) or sound_library.bundled(
            sound
        )

    def play_sound(self, sound, *, force=False):
        if not force and self.backend.quiet_now():
            return False  # Windows says the person is presenting, in full screen or focused
        path = self.sound_path(sound)
        return self.sound_player.play(path, self.settings.volume)

    def flush(self):
        self.ensure_user()
        for decision in self.service.flush():
            self.apply(decision, persist=False)
        self.read_what_is_in_view()

    def read_what_is_in_view(self):
        """Opening the conversation, thread or Bud a notification points to reads it."""
        if QApplication.applicationState() != Qt.ApplicationState.ApplicationActive:
            return
        keys = [n.key for n in self.feed() if not n.read and self.viewing(n.destination)]
        if keys:
            self.mark_read(keys)

    # Settings ----------------------------------------------------------------------

    def save_settings(self):
        settings_module.save(self.window.settings, self.settings)
        self.service.settings = self.settings

    def test(self):
        """Send a real banner through the same path as any notification, and report back."""
        from aedrova.desktop.notify_native import AUTHORIZED

        user = self.ensure_user()
        stamp = datetime.now(UTC)
        n = Notification(
            key="test:" + stamp.isoformat(),
            type="workspace.status",
            title="Notifications are on",
            body="Click this banner to check that it opens Aedrova.",
            source="Aedrova",
            user_id=user,
            created_at=stamp,
            destination=Destination(view="notifications"),
        )
        backend = self.backend
        if backend.permission() != AUTHORIZED:
            backend.request_permission()
        title, body = present(n, self.settings)
        from aedrova.desktop.notify_native import group_id

        shown = False
        if backend.permission() == AUTHORIZED:
            path = self.sound_path("general") if backend.plays_sound else None
            shown = backend.show(n.key, title, body, group=group_id(n.group_key), sound=path)
        if not (shown and backend.plays_sound):
            self.play_sound("general", force=True)
        self.store.add(n.with_(read=True))
        self.test_key = n.key
        self.changed.emit()
        return {"shown": shown, "permission": backend.permission(), "backend": backend.name}

    # Reading and click-through -----------------------------------------------------

    def feed(self, category=None):
        return self.store.feed(category=category, workspaces=self.workspaces())

    def unread(self):
        return self.store.unread(self.workspaces())

    def mark_read(self, keys):
        changed = self.store.mark_read(keys)
        if changed:
            self.service.forget_read(changed)
            self.queue_action("read", changed)
        return changed

    def mark_all_read(self):
        keys = [n.key for n in self.feed() if not n.read]
        return self.mark_read(keys)

    def dismiss(self, keys):
        changed = self.store.dismiss(keys)
        if changed:
            self.queue_action("dismiss", changed)
            from aedrova.desktop.notify_native import group_id

            for key in changed:
                n = self.store.records.get(key)
                if n:
                    self.backend.withdraw(group_id(n.group_key))
        return changed

    def queue_action(self, action, keys):
        self.store.queue(action, {"keys": list(keys)})
        self.store.save()
        self.changed.emit()
        self.push_outbox()

    def activate(self, key, action="open"):
        """A banner, toast or center row was clicked."""
        n = self.store.records.get(key)
        if key == getattr(self, "test_key", None):
            self.test_clicked = True
        self.mark_read([key])
        if action == "read" or n is None:
            return
        self.open(n)

    def open(self, n: Notification):
        w = self.window
        w.show()
        if w.isMinimized():
            w.showNormal()
        w.raise_()
        w.activateWindow()
        navigate(w, n.destination)

    # Server sync -------------------------------------------------------------------

    def service_client(self):
        account = getattr(self.window, "account_dialog", None)
        service = getattr(account, "service", None)
        if not service or not getattr(service, "user", None):
            return None
        return service

    def can_sync(self):
        connected = getattr(self.window, "connected", None)
        return bool(
            self.server_available
            and connected
            and connected.active
            and self.service_client()
            and hasattr(self.service_client(), "notification_feed")
        )

    def watch_wakeups(self):
        """Fetch soon after the realtime channel says something changed for this person."""
        connected = getattr(self.window, "connected", None)
        source = getattr(connected, "realtime", None)
        if source is not None and not isValid(source):
            source = None
        if source is self.watched_wakeups:
            return
        previous = self.watched_wakeups
        if previous is not None and isValid(previous):
            previous.changed.disconnect(self.wake_timer.start)
        self.watched_wakeups = source
        if source is not None:
            source.changed.connect(self.wake_timer.start)

    def sync(self):
        self.ensure_user()
        self.watch_wakeups()
        if self.syncing or not self.can_sync():
            return
        service = self.service_client()
        user = self.user_id
        outbox = self.store.take_outbox()
        self.syncing = True

        def operation():
            sent = []
            try:
                for item in outbox:
                    send_action(service, item)
                    sent.append(item)
            except Exception as error:
                return {"error": error, "unsent": outbox[len(sent) :]}
            try:
                return {"rows": service.notification_feed()}
            except Exception as error:
                return {"error": error, "unsent": []}

        def done(result):
            self.syncing = False
            if user != self.user_id:
                return
            if result.get("unsent"):
                self.store.requeue(result["unsent"])
            error = result.get("error")
            if error is not None:
                if getattr(error, "code", None) == "PGRST202":
                    self.server_available = False  # migration not applied yet; stay local
                self.store.save()
                return
            self.receive(result.get("rows") or {})

        connected = self.window.connected
        if not connected.enqueue(("read", "notifications", user), operation, done):
            self.syncing = False
            self.store.requeue(outbox)

    def push_outbox(self):
        if self.store.outbox and self.can_sync() and not self.syncing:
            QTimer.singleShot(0, self, self.sync)

    def receive(self, payload):
        """Apply a page of server notifications: new ones are offered to the rules once."""
        rows = payload.get("notifications") or []
        changed = False
        for row in rows:
            n = from_server(row, self.user_id)
            if n is None:
                continue
            existing = self.store.records.get(n.key)
            if existing:
                merged = self.store.add(n)
                changed = changed or merged != existing
                continue
            if not n.key.startswith(SERVER_EVENTS):
                # Raised on another of the person's devices, which already showed the banner.
                self.store.add(n)
                self.service.remember([n.key])
                changed = True
                continue
            self.emit(n, persist=False)
            changed = True
        read = payload.get("read") or []
        if read:
            self.store.mark_read(read)
            self.service.forget_read(read)
            changed = True
        if changed:
            self.changed.emit()
        self.store.save()


def send_action(service, item):
    action = item.get("action")
    if action == "record":
        service.record_notification(item["notification"])
    elif action in ("read", "dismiss"):
        service.notification_action(action, item.get("keys") or [])


def from_server(row, user_id):
    """One server row (an Aedrova notification or a chat notification) as a Notification."""
    try:
        kind = row.get("type") or SERVER_TYPES.get(row.get("chat_kind"))
        if not kind:
            return None
        n = Notification.from_record(
            {
                **row,
                "type": kind,
                "user_id": user_id,
                "server_id": str(row.get("id") or ""),
            }
        )
    except (KeyError, TypeError, ValueError):
        return None
    return n


def navigate(window, destination: Destination):
    """Open Aedrova at the notification's place: workspace, conversation, thread, Bud or task."""
    d = destination
    if d.workspace_id and d.workspace_id != getattr(window, "workspace_id", None):
        try:
            window.switch_workspace(d.workspace_id)
        except Exception:
            window.notify("That workspace is no longer available.")
            return
    if d.view == "personal_bud":
        from aedrova.desktop.personal_bud import open_personal

        open_personal(window)
        return
    if d.bud_id:
        from aedrova.desktop.bud_chat import open_bud_chat

        open_bud_chat(window, d.bud_id)
        return
    if d.build_id or d.view == "builds":
        from aedrova.desktop.execution import execution_queue

        try:
            execution_queue(window).show_history(selected_run=d.build_id)
        except TypeError:
            execution_queue(window).show_history()
        return
    if d.view == "invites":
        window.show_account()
        return
    if d.view == "connectors":
        window.open_connectors()
        return
    if d.view == "notifications":
        opener = getattr(window, "notification_center_opener", None)
        if opener is not None:
            opener.open()
        return
    if d.channel_id:
        window.switch_channel(d.channel_id)
        if d.thread_id and hasattr(window, "open_thread"):
            window.open_thread(d.thread_id)


def controller(window) -> NotificationController:
    existing = getattr(window, "notifications", None)
    if existing is None:
        existing = window.notifications = NotificationController(window)
    return existing


def emit(
    window,
    type,
    *,
    key,
    title,
    body="",
    source="",
    workspace_id=None,
    destination=None,
    priority=None,
    persist=True,
):
    """Report a real event from anywhere in the desktop app. Never raises."""
    try:
        n = Notification(
            key=key,
            type=type,
            title=title[:200],
            body=" ".join(str(body).split())[:600],
            source=source[:80],
            workspace_id=workspace_id,
            destination=destination or Destination(workspace_id=workspace_id),
            priority=priority,
        )
        target = controller(window)
        n = n.with_(user_id=target.current_user_id())
        return target.emit(n, persist=persist)
    except Exception:
        if "pytest" in sys.modules:
            raise
        return None
