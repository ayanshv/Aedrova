"""The main agent records its builds in the shared workspace activity that Buds search."""

import logging

import pytest
from PySide6.QtCore import QThreadPool
from test_background_builds import configured

from aedrova.agents.runtime import LocalRunner
from aedrova.desktop import builds
from aedrova.desktop.builds import post_build_activity, start_background_build


class FakeApi:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def request(self, path, body=None, *, timeout=90):
        self.calls.append((path, body))
        if self.fail:
            raise RuntimeError("Not found")
        return {"entry": {}}


def use_api(monkeypatch, api):
    monkeypatch.setattr("aedrova.dots.client.client", lambda service: api)


def settled():
    QThreadPool.globalInstance().waitForDone(5000)


def builds_hello(monkeypatch):
    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Implement hello.py. [message:requirement]"
        (project / "hello.py").write_text("hello = True\n")
        return "Implemented hello.py"

    monkeypatch.setattr(LocalRunner, "run", run)


def test_post_build_activity_sends_the_exact_body_and_trims_it(monkeypatch):
    api = FakeApi()
    use_api(monkeypatch, api)
    post_build_activity(
        object(), "w", "build_completed", "x" * 900, refs=["r" * 400] * 30, visible_to="user:u"
    )
    settled()
    [(path, body)] = api.calls
    assert path == "/api/activity"
    assert set(body) == {"workspace", "kind", "summary", "refs", "visible_to"}
    assert body["workspace"] == "w" and body["kind"] == "build_completed"
    assert len(body["summary"]) == 500
    assert len(body["refs"]) == 20 and all(len(ref) == 300 for ref in body["refs"])
    assert body["visible_to"] == "user:u"


@pytest.mark.usefixtures("agent_decides_to_build")
def test_build_start_finish_post_activity(qtbot, tmp_path, monkeypatch):
    window, _, _ = configured(qtbot, tmp_path, monkeypatch)
    api = FakeApi()
    use_api(monkeypatch, api)
    builds_hello(monkeypatch)
    assert start_background_build(window, "Add a hello module\nwith details on line two")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.successful_build and not dialog.pending, timeout=10000)
    settled()
    kinds = [body["kind"] for _, body in api.calls]
    assert kinds == ["build_started", "build_completed"]
    started, completed = (body for _, body in api.calls)
    assert started["summary"] == "Add a hello module"
    assert started["workspace"] == window.workspace_id
    assert started["visible_to"] == "workspace"
    assert completed["summary"].startswith("Add a hello module")
    assert "Checks:" in completed["summary"]
    assert "Implemented hello.py" not in completed["summary"]


def test_completion_summary_names_branch_pull_request_and_checks():
    result = {
        "ok": True,
        "branch": "aedrova/hello",
        "pull_request_url": "https://github.com/o/r/pull/7",
        "commands": [{"state": "passed"}, {"state": "failed"}, {"state": "running"}],
    }
    summary, refs = builds.completion_activity("Add a hello module", result)
    assert "aedrova/hello" in summary and "https://github.com/o/r/pull/7" in summary
    assert "1 passed · 1 failed · 1 unverified" in summary
    assert refs == ["aedrova/hello", "https://github.com/o/r/pull/7"]


@pytest.mark.usefixtures("agent_decides_to_build")
def test_failed_build_posts_the_reason_shown(qtbot, tmp_path, monkeypatch):
    window, _, _ = configured(qtbot, tmp_path, monkeypatch)
    api = FakeApi()
    use_api(monkeypatch, api)

    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Implement hello.py. [message:requirement]"
        raise RuntimeError("Provider login required")

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Build hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: not dialog.pending and not dialog.background_transition, timeout=10000)
    settled()
    kinds = [body["kind"] for _, body in api.calls]
    assert kinds == ["build_started", "build_failed"]
    assert "Provider login required" in api.calls[-1][1]["summary"]


@pytest.mark.usefixtures("agent_decides_to_build")
def test_activity_failure_does_not_break_build(qtbot, tmp_path, monkeypatch, caplog):
    window, _, _ = configured(qtbot, tmp_path, monkeypatch)
    api = FakeApi(fail=True)
    use_api(monkeypatch, api)
    builds_hello(monkeypatch)
    caplog.set_level(logging.INFO, logger="aedrova.desktop.builds")
    assert start_background_build(window, "Build hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.successful_build and not dialog.pending, timeout=10000)
    settled()
    assert (dialog.project / "hello.py").exists()
    assert "Build ready" in window.build_activity.text()
    assert len(api.calls) == 2
    skipped = [r for r in caplog.records if "activity" in r.getMessage().lower()]
    assert len(skipped) == 2
    assert all("Not found" not in r.getMessage() for r in skipped)


@pytest.mark.usefixtures("agent_decides_to_build")
def test_private_build_activity_is_private(qtbot, tmp_path, monkeypatch):
    window, service, _ = configured(qtbot, tmp_path, monkeypatch)
    api = FakeApi()
    use_api(monkeypatch, api)
    builds_hello(monkeypatch)
    # The request comes from a direct conversation.
    window.store.channel(window.workspace_id, window.channel_id).direct = True
    assert start_background_build(window, "Build hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.successful_build and not dialog.pending, timeout=10000)
    settled()
    assert len(api.calls) == 2
    assert {body["visible_to"] for _, body in api.calls} == {f"user:{service.user.id}"}
