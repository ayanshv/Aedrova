"""The desktop speaks to Bud tasks only through these exact paths and bodies."""

from uuid import uuid4

import pytest

from aedrova.dots.tasks import TaskClient


class FakeBudClient:
    def __init__(self, features=None):
        self.calls = []
        self.features = {"tasks": True} if features is None else features

    def request(self, path, body=None, **kwargs):
        self.calls.append((path, body))
        if path == "/api/buds/features":
            if isinstance(self.features, Exception):
                raise self.features
            return self.features
        if path == "/api/buds/tasks":
            return {"task": {"id": "t", "state": "assigned"}}
        return {"task": {"id": "t", "state": "running"}, "steps": [], "approval": None}


def test_client_paths_and_bodies():
    api = FakeBudClient()
    tasks = TaskClient(api)
    workspace, dot, question = str(uuid4()), str(uuid4()), str(uuid4())
    task_id, approval = str(uuid4()), str(uuid4())

    assert tasks.enabled() is True
    assert tasks.enabled() is True
    assert tasks.create(workspace, dot, "Open an issue", question) == {
        "id": "t",
        "state": "assigned",
    }
    assert tasks.get(task_id)["task"]["state"] == "running"
    tasks.cancel(task_id)
    tasks.decide(approval, True)
    tasks.decide(approval, False)

    assert api.calls == [
        ("/api/buds/features", None),
        (
            "/api/buds/tasks",
            {"workspace": workspace, "dot": dot, "request": "Open an issue", "question": question},
        ),
        ("/api/buds/tasks/" + task_id, None),
        ("/api/buds/tasks/" + task_id + "/cancel", {}),
        ("/api/buds/approvals/" + approval, {"approve": True}),
        ("/api/buds/approvals/" + approval, {"approve": False}),
    ]


def test_enabled_is_false_when_off_or_unreachable_and_retries_after_failure():
    assert TaskClient(FakeBudClient({"tasks": False})).enabled() is False
    api = FakeBudClient(RuntimeError("offline"))
    tasks = TaskClient(api)
    assert tasks.enabled() is False
    api.features = {"tasks": True}
    assert tasks.enabled() is True
    assert [c for c in api.calls if c[0] == "/api/buds/features"] == [
        ("/api/buds/features", None)
    ] * 2


@pytest.mark.parametrize("bad", ["../dots", "t?x=1", ""])
def test_ids_must_be_uuids(bad):
    tasks = TaskClient(FakeBudClient())
    for call in (tasks.get, tasks.cancel, lambda value: tasks.decide(value, True)):
        with pytest.raises(ValueError):
            call(bad)


def test_refused_requests_carry_their_status(monkeypatch):
    import httpx

    from aedrova.dots.client import BudClient
    from aedrova.dots.tasks import task_gone

    real = httpx.Client

    def answer(request):
        status = int(request.url.path.rsplit("/", 1)[-1] == "gone" and 404 or 503)
        return httpx.Response(status, json={"detail": "Not Found"})

    monkeypatch.setattr(
        "aedrova.agents.managed.httpx.Client",
        lambda **kwargs: real(transport=httpx.MockTransport(answer), **kwargs),
    )
    api = BudClient("https://connections.example.com", "token")
    with pytest.raises(RuntimeError) as gone:
        api.request("/api/buds/tasks/gone")
    assert gone.value.status == 404 and task_gone(gone.value)
    with pytest.raises(RuntimeError) as busy:
        api.request("/api/buds/tasks/busy")
    assert busy.value.status == 503 and not task_gone(busy.value)
    assert not task_gone(RuntimeError("offline"))


class Refusing(FakeBudClient):
    """Answers task routes with 404, as a server whose task flag was switched off."""

    def __init__(self):
        super().__init__()
        self._catalog_cache = {}

    def request(self, path, body=None, **kwargs):
        from aedrova.agents.managed import ServiceRefused

        if path != "/api/buds/features":
            self.calls.append((path, body))
            raise ServiceRefused("Not found", 404)
        return super().request(path, body, **kwargs)


def test_a_404_from_a_task_route_forgets_that_tasks_are_on():
    from aedrova.agents.managed import ServiceRefused

    api = Refusing()
    tasks = TaskClient(api)
    assert tasks.enabled() is True
    api.features = {"tasks": False}
    with pytest.raises(ServiceRefused):
        tasks.create(str(uuid4()), str(uuid4()), "Hi", str(uuid4()))
    assert tasks.enabled() is False
    api.features = {"tasks": True}
    tasks = TaskClient(api)
    assert tasks.enabled() is False  # a no is trusted for a while, across clients
    api._catalog_cache.clear()
    assert tasks.enabled() is True
    api.features = {"tasks": False}
    with pytest.raises(ServiceRefused):
        tasks.get(str(uuid4()))
    assert tasks.enabled() is False


def test_enabled_is_shared_by_clients_of_one_account():
    api = FakeBudClient()
    api._catalog_cache = {}
    assert TaskClient(api).enabled() is True
    assert TaskClient(api).enabled() is True
    assert [c for c in api.calls if c[0] == "/api/buds/features"] == [("/api/buds/features", None)]


def test_a_no_is_asked_again_later(monkeypatch):
    from aedrova.dots import tasks as module

    api = FakeBudClient({"tasks": False})
    api._catalog_cache = {}
    assert TaskClient(api).enabled() is False
    api.features = {"tasks": True}
    assert TaskClient(api).enabled() is False
    later = module.time.monotonic() + module.OFF_RECHECK + 1
    monkeypatch.setattr(module.time, "monotonic", lambda: later)
    assert TaskClient(api).enabled() is True


def test_listing_finds_tasks_for_one_bud():
    from urllib.parse import parse_qs, urlsplit

    class Listing(FakeBudClient):
        def request(self, path, body=None, **kwargs):
            self.calls.append((path, body))
            return {"items": [{"id": "t", "reply_to": "q", "state": "awaiting_approval"}]}

    api = Listing()
    workspace, dot = str(uuid4()), str(uuid4())
    assert TaskClient(api).listing(workspace, dot) == [
        {"id": "t", "reply_to": "q", "state": "awaiting_approval"}
    ]
    [(path, body)] = api.calls
    parts = urlsplit(path)
    assert parts.path == "/api/buds/tasks" and body is None
    assert parse_qs(parts.query) == {"workspace": [workspace], "dot": [dot]}
    with pytest.raises(ValueError):
        TaskClient(api).listing("../x", dot)


class GoogleApi:
    origin = "https://aedrova.example"

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def request(self, path, body=None, **kwargs):
        self.calls.append((path, body))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_preview_image_decodes_the_picture_and_asks_for_one_slide():
    import base64

    workspace = str(uuid4())
    png = b"\x89PNG\r\n\x1a\nbytes"
    api = GoogleApi({"mime": "image/png", "data": base64.b64encode(png).decode()})
    assert TaskClient(api).preview_image(workspace, "f 1", 3) == png
    assert api.calls == [(f"/api/buds/google/preview?workspace={workspace}&file=f+1&slide=3", None)]
    TaskClient(api).preview_image(workspace, "f1")
    assert "slide" not in api.calls[-1][0]


@pytest.mark.parametrize(
    "answer",
    [
        RuntimeError("offline"),
        {"mime": "image/gif", "data": "AAAA"},
        {"mime": "image/png", "data": "!!not base64!!"},
        {"mime": "image/png"},
        ["nope"],
    ],
)
def test_preview_image_is_none_on_any_failure(answer):
    assert TaskClient(GoogleApi(answer)).preview_image(str(uuid4()), "f") is None


def test_preview_image_is_none_for_a_bad_workspace():
    assert TaskClient(GoogleApi({})).preview_image("nope", "f") is None


def test_google_files_and_status():
    workspace = str(uuid4())
    api = GoogleApi({"files": [{"file_id": "a"}, "junk"]})
    assert TaskClient(api).google_files(workspace) == [{"file_id": "a"}]
    assert api.calls == [("/api/buds/google/files?workspace=" + workspace, None)]
    assert TaskClient(GoogleApi(RuntimeError("x"))).google_files(workspace) == []
    status = {"connected": True}
    assert TaskClient(GoogleApi(status)).google_status(workspace) == status
    assert TaskClient(GoogleApi(RuntimeError("x"))).google_status(workspace) is None
    assert TaskClient(GoogleApi(["x"])).google_status(workspace) is None


def test_google_picker_url():
    workspace = str(uuid4())
    tasks = TaskClient(GoogleApi({}))
    base = "https://aedrova.example/buds/google/picker?workspace=" + workspace
    assert tasks.google_picker_url(workspace) == base + "&mode=files"
    assert tasks.google_picker_url(workspace, "folder") == base + "&mode=folder"
    assert tasks.google_picker_url(workspace, "other") == base + "&mode=files"
