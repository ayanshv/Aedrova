"""A Bud's daily update lives on the server: read it, set it up, change it, run it now.

Nothing here keeps a schedule. Every value comes from, and goes to, the service, so the
same daily update shows on every computer.
"""

import re
from urllib.parse import urlencode

from aedrova.dots.tasks import CREATE_TIMEOUT, POLL_TIMEOUT, TaskClient, _id

FIELDS = frozenset({"goals", "sources", "local_time", "tz", "days", "enabled"})
CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def clock(value):
    """A time of day as the service takes it: 24-hour "HH:MM"."""
    if isinstance(value, str):
        if not CLOCK.fullmatch(value):
            raise ValueError("Use a 24-hour time such as 09:30.")
        return value
    hour, minute = value.hour, value.minute
    if callable(hour):  # QTime
        hour, minute = hour(), minute()
    return f"{hour:02d}:{minute:02d}"


class MonitorClient:
    def __init__(self, bud_client):
        self.api = bud_client
        # Shares TaskClient's handling: a 404 forgets that Bud tasks are on.
        self.tasks = TaskClient(bud_client)

    def call(self, path, body=None, *, method=None, timeout=POLL_TIMEOUT):
        if method:
            return self.tasks.call(path, body, timeout=timeout, method=method)
        return self.tasks.call(path, body, timeout=timeout)

    def listing(self, workspace, dot):
        query = urlencode({"workspace": _id(workspace), "dot": _id(dot)})
        result = self.call("/api/buds/monitors?" + query)
        items = result.get("items") if isinstance(result, dict) else None
        return [item for item in items or () if isinstance(item, dict)]

    def create(self, workspace, dot, goals, sources, local_time, tz, days):
        body = {
            "workspace": workspace,
            "dot": dot,
            "goals": goals,
            "sources": [dict(source) for source in sources],
            "local_time": clock(local_time),
            "tz": tz,
            "days": days,
        }
        return self.call("/api/buds/monitors", body, timeout=CREATE_TIMEOUT)["monitor"]

    def update(self, monitor_id, **fields):
        unknown = set(fields) - FIELDS
        if unknown:
            raise ValueError("A daily update has no field " + ", ".join(sorted(unknown)) + ".")
        if "local_time" in fields:
            fields["local_time"] = clock(fields["local_time"])
        path = "/api/buds/monitors/" + _id(monitor_id)
        return self.call(path, fields, method="PATCH")["monitor"]

    def delete(self, monitor_id):
        return self.call("/api/buds/monitors/" + _id(monitor_id), method="DELETE")

    def run_now(self, monitor_id):
        """Start one update now. The answer holds the daily update and the task to follow."""
        path = "/api/buds/monitors/" + _id(monitor_id) + "/run"
        return self.call(path, {}, timeout=CREATE_TIMEOUT)
