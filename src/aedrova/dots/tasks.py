"""Bud tasks run on the server: assign one, follow it, stop it and answer its approvals."""

import base64
import binascii
import time
from urllib.parse import urlencode
from uuid import UUID

TERMINAL = frozenset({"completed", "failed", "cancelled"})
REQUEST_LIMIT = 4000
POLL_TIMEOUT = 20
CREATE_TIMEOUT = 25


PREVIEW_MIMES = frozenset({"image/png", "image/jpeg"})
GONE = frozenset({401, 403, 404})
FEATURES = "bud_tasks_enabled"  # key in the per-account catalog cache
CHANNEL_FEATURE = "bud_channel_tasks"
OFF_RECHECK = 600  # seconds a "tasks are off" answer is trusted before asking again


def task_gone(error):
    """True when the service refused for good: the task is missing or no longer ours to see."""
    return getattr(error, "status", None) in GONE


def _id(value):
    """A task or approval id, refused unless it is a UUID so it cannot change the path."""
    return str(UUID(str(value)))


class TaskClient:
    def __init__(self, bud_client):
        self.api = bud_client
        # Shared by every client of one signed-in account when the API provides that cache.
        cache = getattr(bud_client, "_catalog_cache", None)
        self._cache = cache if isinstance(cache, dict) else {}

    def enabled(self):
        """Whether the server runs Bud chat as tasks.

        A yes is kept until a task route answers 404 (the server switched tasks off); a no is
        asked again after ten minutes; a failed check is not remembered."""
        cached = self._cache.get(FEATURES)
        if cached is not None and (cached[0] or time.monotonic() - cached[1] < OFF_RECHECK):
            return cached[0]
        try:
            features = self.api.request("/api/buds/features", timeout=POLL_TIMEOUT)
        except Exception:
            return False
        on = isinstance(features, dict) and features.get("tasks") is True
        self._cache[FEATURES] = (on, time.monotonic())
        return on

    def channel_tasks(self):
        """Whether a Bud mentioned in a channel may start a task. Kept like ``enabled``."""
        cached = self._cache.get(CHANNEL_FEATURE)
        if cached is not None and (cached[0] or time.monotonic() - cached[1] < OFF_RECHECK):
            return cached[0]
        try:
            features = self.api.request("/api/buds/features", timeout=POLL_TIMEOUT)
        except Exception:
            return False
        on = (
            isinstance(features, dict)
            and features.get("tasks") is True
            and features.get("channel_tasks") is True
        )
        self._cache[CHANNEL_FEATURE] = (on, time.monotonic())
        return on

    def forget(self):
        self._cache.pop(FEATURES, None)
        self._cache.pop(CHANNEL_FEATURE, None)

    def call(self, *args, **kwargs):
        """One request to a task-flagged route; a 404 forgets that tasks are on."""
        try:
            return self.api.request(*args, **kwargs)
        except Exception as error:
            if getattr(error, "status", None) == 404:
                self.forget()
            raise

    def create(self, workspace, dot, request, question):
        body = {"workspace": workspace, "dot": dot, "request": request, "question": question}
        # Shorter than the chat's 30 second request limit, so a slow service reports its own
        # error rather than the chat's generic one.
        return self.call("/api/buds/tasks", body, timeout=CREATE_TIMEOUT)["task"]

    def create_channel(self, workspace, dot, message, avatar):
        """Start a task from a channel mention. The server reads the message itself."""
        body = {"workspace": workspace, "dot": dot, "message": message, "avatar": avatar or {}}
        return self.call("/api/buds/tasks/channel", body, timeout=CREATE_TIMEOUT)["task"]

    def listing(self, workspace, dot):
        """This person's newest tasks for one Bud, each with the question (reply_to) it answers."""
        query = urlencode({"workspace": _id(workspace), "dot": _id(dot)})
        result = self.call("/api/buds/tasks?" + query, timeout=POLL_TIMEOUT)
        items = result.get("items") if isinstance(result, dict) else None
        return [item for item in items or () if isinstance(item, dict)]

    def delegate(self, workspace, dot, request, question):
        body = {"workspace": workspace, "dot": dot, "request": request, "question": question}
        return self.call("/api/buds/tasks/delegate", body, timeout=CREATE_TIMEOUT)["task"]

    def search_activity(self, workspace, query):
        """Read only activity the server exposes to this signed-in workspace member."""
        params = urlencode({"workspace": _id(workspace), "q": query})
        result = self.call("/api/activity?" + params, timeout=POLL_TIMEOUT)
        items = result.get("items") if isinstance(result, dict) else None
        if not isinstance(items, list):
            return []
        fields = ("id", "kind", "actor", "task", "summary", "refs", "created")
        return [
            {field: row[field] for field in fields if field in row}
            for row in items[:20]
            if isinstance(row, dict)
        ]

    def get(self, task_id):
        return self.call("/api/buds/tasks/" + _id(task_id), timeout=POLL_TIMEOUT)

    def cancel(self, task_id):
        # An empty body makes this a POST; the route takes no fields.
        return self.api.request("/api/buds/tasks/" + _id(task_id) + "/cancel", {})

    def decide(self, approval_id, approve):
        path = "/api/buds/approvals/" + _id(approval_id)
        return self.api.request(path, {"approve": approve is True})

    def preview_image(self, workspace, file_id, slide=None):
        """A picked Google file (or one slide of it) as image bytes, None on any failure."""
        try:
            fields = {"workspace": _id(workspace), "file": str(file_id)}
            if slide is not None:
                fields["slide"] = int(slide)
            result = self.api.request(
                "/api/buds/google/preview?" + urlencode(fields), timeout=POLL_TIMEOUT
            )
            if not isinstance(result, dict) or result.get("mime") not in PREVIEW_MIMES:
                return None
            data = result.get("data")
            if not isinstance(data, str):
                return None
            return base64.b64decode(data, validate=True) or None
        except (Exception, binascii.Error):
            return None

    def google_files(self, workspace):
        """The files this workspace has picked for its Buds; empty when they cannot be read."""
        try:
            query = urlencode({"workspace": _id(workspace)})
            result = self.api.request("/api/buds/google/files?" + query, timeout=POLL_TIMEOUT)
        except Exception:
            return []
        items = result.get("files") if isinstance(result, dict) else None
        return [item for item in items or () if isinstance(item, dict)]

    def google_status(self, workspace):
        """Google connection, picking rights and saved folder, None when they cannot be read."""
        try:
            query = urlencode({"workspace": _id(workspace)})
            result = self.api.request("/api/buds/google/status?" + query, timeout=POLL_TIMEOUT)
        except Exception:
            return None
        return result if isinstance(result, dict) else None

    def google_picker_url(self, workspace, mode="files"):
        """The page the browser opens to pick Google files or the shared folder."""
        mode = "folder" if mode == "folder" else "files"
        query = urlencode({"workspace": _id(workspace), "mode": mode})
        return self.api.origin.rstrip("/") + "/buds/google/picker?" + query
