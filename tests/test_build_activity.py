"""The main agent records its builds in the shared workspace activity that Buds search."""

import logging
import threading
import time
from types import SimpleNamespace

import pytest
from test_background_builds import configured

from aedrova.agents.managed import ServiceRefused
from aedrova.agents.runtime import LocalRunner
from aedrova.desktop import builds
from aedrova.desktop.builds import post_build_activity, private_origin, start_background_build

# Credential-looking text is built at runtime so the source never holds one.
SECRET = "gh" + "p_" + "A1b2C3d4" * 5


class FakeApi:
    def __init__(self, fail=False, slow_first=False, tasks=True):
        self.calls, self.fail, self.slow_first = [], fail, slow_first
        self.tasks, self.features = tasks, 0

    def request(self, path, body=None, *, timeout=90):
        if path == "/api/buds/features":
            self.features += 1
            return {"tasks": self.tasks}
        if self.slow_first and not self.calls:
            self.slow_first = False
            time.sleep(0.3)
        self.calls.append((path, body))
        if self.fail:
            raise ServiceRefused("Not found", 404)
        return {"entry": {}}


def use_api(monkeypatch, api):
    monkeypatch.setattr("aedrova.dots.client.client", lambda service: api)


def settled():
    builds.activity_pool().waitForDone(5000)


def builds_hello(monkeypatch):
    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Implement hello.py. [message:requirement]"
        (project / "hello.py").write_text("hello = True\n")
        self.observe_command("pytest", "1 passed", 0)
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
    assert "Current checks passed" in window.build_activity.text()
    assert len(api.calls) == 2
    skipped = [r for r in caplog.records if "activity" in r.getMessage().lower()]
    assert len(skipped) == 2
    assert all("Not found" not in r.getMessage() for r in skipped)


@pytest.mark.usefixtures("agent_decides_to_build")
def stays(window, service, **fields):
    """Mark the conversation on the server too, so a refresh during the build keeps it."""
    original, channel = service.snapshot, window.channel_id

    def snapshot(*args, **kwargs):
        data = original(*args, **kwargs)
        for row in data["channels"]:
            if row["id"] == channel:
                row.update(fields)
        return data

    service.snapshot = snapshot


def test_private_build_activity_is_private(qtbot, tmp_path, monkeypatch):
    window, service, _ = configured(qtbot, tmp_path, monkeypatch)
    api = FakeApi()
    use_api(monkeypatch, api)
    builds_hello(monkeypatch)
    # The request comes from a direct conversation.
    stays(window, service, kind="group_dm")
    window.store.channel(window.workspace_id, window.channel_id).direct = True
    assert start_background_build(window, "Build hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.successful_build and not dialog.pending, timeout=10000)
    settled()
    assert len(api.calls) == 2
    assert {body["visible_to"] for _, body in api.calls} == {f"user:{service.user.id}"}


def test_secrets_are_redacted_from_summaries_and_refs(monkeypatch):
    api = FakeApi()
    use_api(monkeypatch, api)
    post_build_activity(object(), "w", "build_started", f"Wire login with {SECRET} please")
    post_build_activity(
        object(), "w", "build_failed", f"Add login {SECRET}. Failed: denied", refs=[SECRET, "ok"]
    )
    settled()
    started, failed = (body for _, body in api.calls)
    assert SECRET not in str(api.calls)
    assert started["summary"] == "Wire login with [redacted] please"
    assert failed["summary"].endswith("Failed: denied") and "[redacted]" in failed["summary"]
    assert failed["refs"] == ["ok"]


@pytest.mark.usefixtures("agent_decides_to_build")
def test_provider_error_with_a_token_url_is_redacted_and_capped(qtbot, tmp_path, monkeypatch):
    window, _, _ = configured(qtbot, tmp_path, monkeypatch)
    api = FakeApi()
    use_api(monkeypatch, api)

    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Implement hello.py. [message:requirement]"
        raise RuntimeError(f"Fetch https://x.test/a?token={SECRET} refused " + "z" * 400)

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Build hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: not dialog.pending and not dialog.background_transition, timeout=10000)
    settled()
    failed = api.calls[-1][1]
    assert failed["kind"] == "build_failed"
    assert SECRET not in failed["summary"] and "[redacted]" in failed["summary"]
    reason = failed["summary"].split("Failed: ", 1)[1]
    assert len(reason) <= 200


def test_activity_for_one_build_arrives_in_order(monkeypatch):
    api = FakeApi(slow_first=True)
    use_api(monkeypatch, api)
    post_build_activity(object(), "w", "build_started", "Build hello")
    post_build_activity(object(), "w", "build_completed", "Build hello. Checks: none recorded")
    settled()
    assert [body["kind"] for _, body in api.calls] == ["build_started", "build_completed"]


def blocks_until_cancelled(monkeypatch, building):
    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Implement hello.py. [message:requirement]"
        building.set()
        self.cancelled.wait(5)
        return "stopped"

    monkeypatch.setattr(LocalRunner, "run", run)


@pytest.mark.usefixtures("agent_decides_to_build")
@pytest.mark.parametrize("stop", ["cancel", "invalidate"])
def test_a_stopped_build_posts_cancelled(qtbot, tmp_path, monkeypatch, stop):
    window, _, _ = configured(qtbot, tmp_path, monkeypatch)
    api = FakeApi()
    use_api(monkeypatch, api)
    building = threading.Event()
    blocks_until_cancelled(monkeypatch, building)
    assert start_background_build(window, "Build hello")
    dialog = window.build_dialog
    qtbot.waitUntil(building.is_set, timeout=10000)
    getattr(dialog, stop)()
    qtbot.waitUntil(lambda: dialog.job is None, timeout=10000)
    settled()
    assert [(body["kind"], body["summary"]) for _, body in api.calls] == [
        ("build_started", "Build hello"),
        ("build_failed", "Cancelled"),
    ]


@pytest.mark.usefixtures("agent_decides_to_build")
def test_a_planning_failure_posts_nothing(qtbot, tmp_path, monkeypatch):
    window, _, _ = configured(qtbot, tmp_path, monkeypatch)
    api = FakeApi()
    use_api(monkeypatch, api)

    def run(self, provider, project, prompt, *, plan):
        raise RuntimeError("Provider login required")

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Build hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: not dialog.pending and not dialog.background_transition, timeout=10000)
    settled()
    assert api.calls == []


def store_with(channel):
    channels = [channel] if channel else []
    workspace = SimpleNamespace(channels=channels)

    def find(workspace_id, channel_id):
        return next(c for c in workspace.channels if c.id == channel_id)

    return SimpleNamespace(store=SimpleNamespace(channel=find))


@pytest.mark.parametrize(
    ("channel", "private"),
    [
        (None, True),
        (SimpleNamespace(id="c", direct=True, private=False), True),  # a DM or group DM
        (SimpleNamespace(id="c", direct=False, private=True), True),
        (SimpleNamespace(id="c", direct=False, private=False), False),
    ],
)
def test_origin_privacy(channel, private):
    assert private_origin(store_with(channel), "w", "c") is private


@pytest.mark.usefixtures("agent_decides_to_build")
def test_private_channel_build_activity_is_private(qtbot, tmp_path, monkeypatch):
    window, service, _ = configured(qtbot, tmp_path, monkeypatch)
    api = FakeApi()
    use_api(monkeypatch, api)
    builds_hello(monkeypatch)
    stays(window, service, private=True)
    window.store.channel(window.workspace_id, window.channel_id).private = True
    assert start_background_build(window, "Build hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.successful_build and not dialog.pending, timeout=10000)
    settled()
    assert len(api.calls) == 2
    assert {body["visible_to"] for _, body in api.calls} == {f"user:{service.user.id}"}


@pytest.mark.parametrize(("summary", "workspace"), [("", "w"), ("   ", "w"), ("Build", "")])
def test_empty_summary_or_missing_workspace_is_skipped(monkeypatch, summary, workspace):
    api = FakeApi()
    use_api(monkeypatch, api)
    post_build_activity(object(), workspace, "build_started", summary)
    settled()
    assert api.calls == []


def test_failed_post_logs_the_status_not_the_body(monkeypatch, caplog):
    use_api(monkeypatch, FakeApi(fail=True))
    caplog.set_level(logging.INFO, logger="aedrova.desktop.builds")
    post_build_activity(object(), "w", "build_started", "Build hello")
    settled()
    [record] = caplog.records
    assert "404" in record.getMessage() and "Not found" not in record.getMessage()


def test_activity_is_not_posted_while_the_server_has_tasks_off(monkeypatch):
    api = FakeApi(tasks=False)
    use_api(monkeypatch, api)
    post_build_activity(object(), "w", "build_started", "Build hello")
    settled()
    assert api.calls == [] and api.features == 1
    api.tasks = True
    api_on = FakeApi()
    use_api(monkeypatch, api_on)
    post_build_activity(object(), "w", "build_started", "Build hello")
    settled()
    assert [path for path, _ in api_on.calls] == ["/api/activity"]
