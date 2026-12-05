"""Bud tasks run on the server: assign one, follow it, stop it and answer its approvals."""

from uuid import UUID

TERMINAL = frozenset({"completed", "failed", "cancelled"})
REQUEST_LIMIT = 4000
POLL_TIMEOUT = 20
CREATE_TIMEOUT = 25


GONE = frozenset({401, 403, 404})


def task_gone(error):
    """True when the service refused for good: the task is missing or no longer ours to see."""
    return getattr(error, "status", None) in GONE


def _id(value):
    """A task or approval id, refused unless it is a UUID so it cannot change the path."""
    return str(UUID(str(value)))


class TaskClient:
    def __init__(self, bud_client):
        self.api = bud_client
        self._enabled = None

    def enabled(self):
        """Whether the server runs Bud chat as tasks. A failed check is not remembered."""
        if self._enabled is None:
            try:
                features = self.api.request("/api/buds/features", timeout=POLL_TIMEOUT)
            except Exception:
                return False
            self._enabled = isinstance(features, dict) and features.get("tasks") is True
        return self._enabled

    def create(self, workspace, dot, request, question):
        body = {"workspace": workspace, "dot": dot, "request": request, "question": question}
        # Shorter than the chat's 30 second request limit, so a slow service reports its own
        # error rather than the chat's generic one.
        return self.api.request("/api/buds/tasks", body, timeout=CREATE_TIMEOUT)["task"]

    def get(self, task_id):
        return self.api.request("/api/buds/tasks/" + _id(task_id), timeout=POLL_TIMEOUT)

    def cancel(self, task_id):
        # An empty body makes this a POST; the route takes no fields.
        return self.api.request("/api/buds/tasks/" + _id(task_id) + "/cancel", {})

    def decide(self, approval_id, approve):
        path = "/api/buds/approvals/" + _id(approval_id)
        return self.api.request(path, {"approve": approve is True})
