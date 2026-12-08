"""A Bud's profile lives on the server: its responsibilities, working style and recent activity.

Nothing is kept here. Every value comes from, and goes to, the service, so the same profile
shows on every computer.
"""

from urllib.parse import urlencode

from aedrova.dots.tasks import POLL_TIMEOUT, TaskClient, _id

STYLES = ("ask_consequential", "ask_writes")


class ProfileClient:
    def __init__(self, bud_client):
        self.api = bud_client
        # Shares TaskClient's handling: a 404 forgets that Bud tasks are on.
        self.tasks = TaskClient(bud_client)

    def get(self, workspace, dot):
        """{"profile": {...}, "can_edit": bool} for any current member of the workspace."""
        query = urlencode({"workspace": _id(workspace), "dot": _id(dot)})
        return self.tasks.call("/api/buds/profile?" + query, timeout=POLL_TIMEOUT)

    def save(self, workspace, dot, responsibilities, style):
        if style not in STYLES:
            raise ValueError("Choose a working style.")
        body = {
            "workspace": _id(workspace),
            "dot": _id(dot),
            "responsibilities": str(responsibilities),
            "style": style,
        }
        return self.tasks.call("/api/buds/profile", body, timeout=POLL_TIMEOUT, method="PUT")

    def activity(self, workspace, dot):
        """The newest shared activity by this Bud, newest first."""
        query = urlencode({"workspace": _id(workspace), "actor": _id(dot)})
        result = self.tasks.call("/api/activity?" + query, timeout=POLL_TIMEOUT)
        items = result.get("items") if isinstance(result, dict) else None
        return [item for item in items or () if isinstance(item, dict)]
