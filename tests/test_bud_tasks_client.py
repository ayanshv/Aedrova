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
