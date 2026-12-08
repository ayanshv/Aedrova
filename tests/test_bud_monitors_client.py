"""The desktop reads and writes daily updates only through these exact paths and bodies."""

from datetime import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from PySide6.QtCore import QTime

from aedrova.dots.monitors import MonitorClient


class FakeBudClient:
    def __init__(self):
        self.calls = []
        self._catalog_cache = {}

    def request(self, path, body=None, **kwargs):
        self.calls.append((path, body, kwargs.get("method")))
        if path == "/api/buds/features":
            return {"tasks": True}
        if path.startswith("/api/buds/monitors?"):
            return {"items": [{"id": "m"}, "junk"]}
        if path.endswith("/run"):
            return {"monitor": {"id": "m"}, "task": {"id": "t", "state": "assigned"}}
        if kwargs.get("method") == "DELETE":
            return {"deleted": True}
        return {"monitor": {"id": "m", **(body or {})}}


def test_client_paths_and_bodies():
    api = FakeBudClient()
    monitors = MonitorClient(api)
    workspace, dot, monitor = str(uuid4()), str(uuid4()), str(uuid4())

    assert monitors.listing(workspace, dot) == [{"id": "m"}]
    created = monitors.create(
        workspace, dot, "Open pull requests", [{"provider": "github", "resource": "o/r"}],
        QTime(9, 5), "Europe/London", "weekdays",
    )  # fmt: skip
    assert created["local_time"] == "09:05"
    monitors.update(monitor, goals="New goals", local_time=time(17, 30), enabled=False)
    monitors.update(monitor, local_time="07:00")
    assert monitors.run_now(monitor)["task"]["id"] == "t"
    assert monitors.delete(monitor) == {"deleted": True}

    path, body, method = api.calls[0]
    assert urlsplit(path).path == "/api/buds/monitors" and body is None and method is None
    assert parse_qs(urlsplit(path).query) == {"workspace": [workspace], "dot": [dot]}
    assert api.calls[1:] == [
        (
            "/api/buds/monitors",
            {
                "workspace": workspace,
                "dot": dot,
                "goals": "Open pull requests",
                "sources": [{"provider": "github", "resource": "o/r"}],
                "local_time": "09:05",
                "tz": "Europe/London",
                "days": "weekdays",
            },
            None,
        ),
        (
            "/api/buds/monitors/" + monitor,
            {"goals": "New goals", "local_time": "17:30", "enabled": False},
            "PATCH",
        ),
        ("/api/buds/monitors/" + monitor, {"local_time": "07:00"}, "PATCH"),
        ("/api/buds/monitors/" + monitor + "/run", {}, None),
        ("/api/buds/monitors/" + monitor, None, "DELETE"),
    ]


@pytest.mark.parametrize("bad", ["../x", "m?x=1", ""])
def test_ids_must_be_uuids(bad):
    monitors = MonitorClient(FakeBudClient())
    for call in (
        lambda value: monitors.update(value, goals="x"),
        monitors.delete,
        monitors.run_now,
        lambda value: monitors.listing(value, str(uuid4())),
    ):
        with pytest.raises(ValueError):
            call(bad)


def test_update_refuses_unknown_fields_and_bad_times():
    monitors = MonitorClient(FakeBudClient())
    with pytest.raises(ValueError):
        monitors.update(str(uuid4()), owner="someone")
    with pytest.raises(ValueError):
        monitors.update(str(uuid4()), local_time="9:5 pm")


def test_a_404_forgets_that_tasks_are_on_and_keeps_the_status():
    from aedrova.agents.managed import ServiceRefused
    from aedrova.dots.tasks import TaskClient

    class Refusing(FakeBudClient):
        def request(self, path, body=None, **kwargs):
            if path == "/api/buds/features":
                return super().request(path, body, **kwargs)
            raise ServiceRefused("Not found", 404)

    api = Refusing()
    assert TaskClient(api).enabled() is True
    with pytest.raises(ServiceRefused) as refused:
        MonitorClient(api).run_now(str(uuid4()))
    assert refused.value.status == 404
    assert "bud_tasks_enabled" not in api._catalog_cache


def test_patch_and_delete_reach_the_service_with_their_method(monkeypatch):
    import httpx

    from aedrova.dots.client import BudClient

    real, seen = httpx.Client, []

    def answer(request):
        seen.append((request.method, request.url.path, request.content))
        return httpx.Response(200, json={"monitor": {"id": "m"}, "deleted": True})

    monkeypatch.setattr(
        "aedrova.agents.managed.httpx.Client",
        lambda **kwargs: real(transport=httpx.MockTransport(answer), **kwargs),
    )
    api = BudClient("https://connections.example.com", "token")
    api._catalog_cache = {"/api/buds/connectors": (float("inf"), {"providers": []})}
    monitor = str(uuid4())
    MonitorClient(api).update(monitor, enabled=True)
    MonitorClient(api).delete(monitor)
    api.request("/api/buds/monitors?workspace=w")
    assert [(method, path) for method, path, _ in seen] == [
        ("PATCH", "/api/buds/monitors/" + monitor),
        ("DELETE", "/api/buds/monitors/" + monitor),
        ("GET", "/api/buds/monitors"),
    ]
    assert seen[0][2] == b'{"enabled":true}' or seen[0][2] == b'{"enabled": true}'
    assert api._catalog_cache == {}  # a change clears cached catalog answers
