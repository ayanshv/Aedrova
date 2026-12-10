"""The notification center's records on this device, and changes waiting to sync.

The server is the source of truth for anything another device can see. This file keeps the
feed available offline, remembers which keys were delivered so a restart never repeats a
banner, and queues read, dismiss and record changes made while the connection was down.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from aedrova.notifications.model import Notification

RETENTION = timedelta(days=30)
LIMIT = 500
OUTBOX_LIMIT = 500


class NotificationStore:
    def __init__(self, path: Path | None, *, clock=lambda: datetime.now(UTC)):
        self.path = path
        self.clock = clock
        self.records: dict[str, Notification] = {}
        self.outbox: list[dict] = []
        self.delivered: list[str] = []
        self.cursor = None  # the newest server id seen, for catching up after reconnect
        self.load()

    def load(self):
        if not self.path or not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for item in data.get("records", []):
            try:
                n = Notification.from_record(item)
            except (KeyError, TypeError, ValueError):
                continue
            self.records[n.key] = n
        self.outbox = [x for x in data.get("outbox", []) if isinstance(x, dict)][-OUTBOX_LIMIT:]
        self.delivered = [str(k) for k in data.get("delivered", [])][-LIMIT * 4 :]
        self.cursor = data.get("cursor")
        self.prune()

    def save(self):
        if not self.path:
            return
        self.prune()
        data = {
            "records": [n.to_record() for n in self.feed(include_dismissed=True)],
            "outbox": self.outbox,
            "delivered": self.delivered[-LIMIT * 4 :],
            "cursor": self.cursor,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".notifications-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(data, stream)
            os.replace(temporary, self.path)
        except OSError:
            try:
                os.unlink(temporary)
            except OSError:
                pass

    def prune(self):
        cutoff = self.clock() - RETENTION
        for key in [k for k, n in self.records.items() if n.created_at < cutoff]:
            del self.records[key]
        if len(self.records) > LIMIT:
            ordered = sorted(self.records.values(), key=lambda n: n.created_at)
            for n in ordered[: len(self.records) - LIMIT]:
                del self.records[n.key]

    # Records -----------------------------------------------------------------------

    def add(self, n: Notification):
        existing = self.records.get(n.key)
        if existing:
            # A server copy wins for identity; local read and dismiss state is never undone.
            n = n.with_(
                read=n.read or existing.read,
                dismissed=n.dismissed or existing.dismissed,
                server_id=n.server_id or existing.server_id,
            )
        self.records[n.key] = n
        return n

    def mark_delivered(self, key):
        if key not in self.delivered:
            self.delivered.append(key)

    def feed(self, *, category=None, workspaces=None, include_dismissed=False):
        items = [
            n
            for n in self.records.values()
            if (include_dismissed or not n.dismissed)
            and (category is None or n.category == category)
            and (workspaces is None or n.workspace_id is None or n.workspace_id in workspaces)
        ]
        return sorted(items, key=lambda n: n.created_at, reverse=True)

    def unread(self, workspaces=None):
        return sum(1 for n in self.feed(workspaces=workspaces) if not n.read)

    def mark_read(self, keys):
        changed = []
        for key in keys:
            n = self.records.get(key)
            if n and not n.read:
                self.records[key] = n.with_(read=True)
                changed.append(key)
        return changed

    def dismiss(self, keys):
        changed = []
        for key in keys:
            n = self.records.get(key)
            if n and not n.dismissed:
                self.records[key] = n.with_(dismissed=True, read=True)
                changed.append(key)
        return changed

    def forget_user_data(self):
        self.records.clear()
        self.outbox.clear()
        self.delivered.clear()
        self.cursor = None
        if self.path:
            try:
                self.path.unlink()
            except OSError:
                pass

    # Outbox ------------------------------------------------------------------------

    def queue(self, action, payload):
        self.outbox.append({"action": action, **payload})
        del self.outbox[:-OUTBOX_LIMIT]

    def take_outbox(self):
        items, self.outbox = self.outbox, []
        return items

    def requeue(self, items):
        self.outbox = (list(items) + self.outbox)[-OUTBOX_LIMIT:]
