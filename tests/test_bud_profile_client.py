"""The desktop reads and writes a Bud's profile only through these exact paths and bodies."""

from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest

from aedrova.agents.managed import ServiceRefused
from aedrova.dots.profiles import ProfileClient
from aedrova.dots.tasks import FEATURES


class FakeBudClient:
    def __init__(self):
        self.calls = []
        self._catalog_cache = {}
        self.fail = None

    def request(self, path, body=None, **kwargs):
        self.calls.append((path, body, kwargs.get("method")))
        if self.fail:
            raise self.fail
        if path.startswith("/api/activity?"):
            return {"items": [{"id": "a", "summary": "Posted"}, "junk"]}
        return {"profile": {"responsibilities": "Watch", "style": "ask_writes"}, "can_edit": True}


def test_client_paths_and_bodies():
    api = FakeBudClient()
    profiles = ProfileClient(api)
    workspace, dot = str(uuid4()), str(uuid4())

    assert profiles.get(workspace, dot)["can_edit"] is True
    saved = profiles.save(workspace, dot, "Watch releases", "ask_consequential")
    assert saved["profile"]["style"] == "ask_writes"
    assert profiles.activity(workspace, dot) == [{"id": "a", "summary": "Posted"}]

    path, body, method = api.calls[0]
    assert urlsplit(path).path == "/api/buds/profile" and body is None and method is None
    assert parse_qs(urlsplit(path).query) == {"workspace": [workspace], "dot": [dot]}
    assert api.calls[1] == (
        "/api/buds/profile",
        {
            "workspace": workspace,
            "dot": dot,
            "responsibilities": "Watch releases",
            "style": "ask_consequential",
        },
        "PUT",
    )
    path, body, method = api.calls[2]
    assert urlsplit(path).path == "/api/activity" and body is None and method is None
    assert parse_qs(urlsplit(path).query) == {"workspace": [workspace], "actor": [dot]}


def test_ids_and_styles_are_checked_before_sending():
    api = FakeBudClient()
    profiles = ProfileClient(api)
    with pytest.raises(ValueError):
        profiles.get("w/../x", str(uuid4()))
    with pytest.raises(ValueError):
        profiles.save(str(uuid4()), str(uuid4()), "Text", "do_anything")
    assert api.calls == []


def test_a_404_forgets_that_tasks_are_on():
    api = FakeBudClient()
    api._catalog_cache[FEATURES] = (True, 0)
    api.fail = ServiceRefused("Not found", 404)
    with pytest.raises(ServiceRefused):
        ProfileClient(api).get(str(uuid4()), str(uuid4()))
    assert FEATURES not in api._catalog_cache
