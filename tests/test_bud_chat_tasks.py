"""Bud chat hands requests to server tasks and shows only real server state."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

from test_bud_chat import ready_chat
from test_bud_connectors import gallery  # noqa: F401

from aedrova.desktop.bud_task_view import BudTaskView


def detail(state, *, steps=(), approval=None, error=None, task_id="t"):
    return {
        "task": {"id": task_id, "state": state, "error": error},
        "steps": list(steps),
        "approval": approval,
    }


class FakeTasks:
    def __init__(self, states, *, enabled=True):
        self.states = list(states)
        self.on = enabled
        self.created, self.gets, self.cancelled, self.decisions = [], [], [], []
        self.on_get = None

    def enabled(self):
        return self.on

    def create(self, workspace, dot, request, question):
        self.created.append((workspace, dot, request, question))
        return {"id": "t", "state": "assigned"}

    def get(self, task_id):
        self.gets.append(task_id)
        value = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if self.on_get:
            self.on_get(value)
        return value

    def cancel(self, task_id):
        self.cancelled.append(task_id)
        self.states = [detail("cancelled")]
        return self.states[0]

    def decide(self, approval_id, approve):
        self.decisions.append((approval_id, approve))
        self.states = [detail("running" if approve else "failed", error="Not approved.")]
        return self.states[0]


def test_chat_uses_tasks_when_enabled(qtbot, tmp_path, monkeypatch):
    _, service, dialog, history, _ = ready_chat(qtbot, tmp_path)
    step = {
        "seq": 1,
        "tool": "github.create_issue",
        "state": "done",
        "summary": "Create issue: https://github.com/o/r/issues/7",
        "external_ref": "https://github.com/o/r/issues/7",
    }
    tasks = FakeTasks([detail("running"), detail("completed", steps=[step])])

    def worker_replies(value):
        if value["task"]["state"] == "completed" and history[-1]["role"] == "user":
            history.append(
                {
                    "id": str(uuid4()),
                    "body": "Opened issue 7.",
                    "role": "assistant",
                    "created_at": datetime.now(UTC).isoformat(),
                }
            )

    tasks.on_get = worker_replies
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: tasks)
    monkeypatch.setattr("aedrova.desktop.bud_chat.POLL_INTERVAL", 20)
    monkeypatch.setattr(
        "aedrova.desktop.bud_chat.QueryJob",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("QueryJob must not run")),
    )
    dialog.send("Open an issue for the crash")
    qtbot.waitUntil(lambda: bool(tasks.created))
    question = history[0]
    assert tasks.created == [("w", dialog.bud["id"], "Open an issue for the crash", question["id"])]
    qtbot.waitUntil(lambda: isinstance(dialog.task_view, BudTaskView))
    assert not dialog.stop.isHidden()
    assert not dialog.composer.isEnabled()
    qtbot.waitUntil(lambda: len(dialog.history) == 2 and not dialog.busy, timeout=5000)
    assert dialog.history[-1]["body"] == "Opened issue 7."
    assert dialog.task_view.state_line.text() == "Done"
    assert "https://github.com/o/r/issues/7" in dialog.task_view.step_rows[0].summary
    assert dialog.stop.isHidden()
    assert dialog.composer.isEnabled()


def test_chat_falls_back_when_disabled(qtbot, tmp_path, monkeypatch):
    from test_connected import snapshot

    _, service, dialog, history, _ = ready_chat(qtbot, tmp_path)
    tasks = FakeTasks([detail("running")], enabled=False)
    seen = []

    def disabled_client(_service):
        seen.append(True)
        return tasks if tasks.enabled() else None

    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", disabled_client)
    service.fork_for_context = lambda: SimpleNamespace(
        user=SimpleNamespace(id="u"),
        context_snapshot=lambda _: snapshot(),
        close_context=lambda: None,
    )
    monkeypatch.setattr("aedrova.desktop.dot_analysis.application_ai_origin", lambda: "")
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.client",
        lambda _: SimpleNamespace(request=lambda *_: {"items": [dialog.bud]}),
    )
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.retrieve", lambda api, context, *a, **k: context
    )
    monkeypatch.setattr("aedrova.agents.runtime.LocalRunner.run", lambda *a, **k: "Local draft.")
    dialog.send("Please help")
    qtbot.waitUntil(lambda: len(dialog.history) == 2 and not dialog.busy)
    assert history[-1]["body"] == "Local draft."
    assert tasks.created == [] and dialog.task_view is None and seen == [True]
    assert dialog.tasks is False


def test_stop_cancels_the_server_task(qtbot, tmp_path, monkeypatch):
    _, _, dialog, _, _ = ready_chat(qtbot, tmp_path)
    tasks = FakeTasks([detail("running")])
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: tasks)
    monkeypatch.setattr("aedrova.desktop.bud_chat.POLL_INTERVAL", 20)
    dialog.send("Do the thing")
    qtbot.waitUntil(lambda: dialog.task_view is not None and not dialog.stop.isHidden())
    dialog.stop.click()
    qtbot.waitUntil(lambda: tasks.cancelled == ["t"])
    qtbot.waitUntil(lambda: dialog.task_view.state_line.text() == "Stopped")
    qtbot.waitUntil(lambda: not dialog.busy and dialog.stop.isHidden())
    assert not dialog.retry.isHidden()


def test_view_shows_approval_and_decide_calls_client(qtbot):
    approval = {"id": "a1", "preview": "Create issue “Crash on save” in o/r", "state": "pending"}
    tasks = FakeTasks([detail("awaiting_approval", approval=approval)])
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    assert view.state_line.text() == "Working on it"
    qtbot.waitUntil(lambda: view.state_line.text() == "Waiting for your approval")
    assert not view.approval_card.isHidden()
    assert view.preview.text() == approval["preview"]
    assert view.approve.text() == "Approve" and view.decline.text() == "Not now"
    view.approve.click()
    qtbot.waitUntil(lambda: tasks.decisions == [("a1", True)])
    qtbot.waitUntil(lambda: view.approval_card.isHidden())
    view.stop()

    tasks = FakeTasks([detail("awaiting_approval", approval=approval)])
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: not view.approval_card.isHidden())
    view.decline.click()
    qtbot.waitUntil(lambda: tasks.decisions == [("a1", False)])
    qtbot.waitUntil(lambda: view.state_line.text() == "Couldn’t finish: Not approved.")
    assert view.terminal


def test_view_stops_polling_when_terminal_and_on_close(qtbot):
    changes = []
    tasks = FakeTasks(
        [detail("running"), detail("running"), detail("blocked", error="GitHub needs access")]
        + [detail("completed")]
    )
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    view.changed.connect(changes.append)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: view.terminal)
    assert changes == ["running", "blocked", "completed"]
    assert view.state_line.text() == "Done"
    count = len(tasks.gets)
    qtbot.wait(120)
    assert len(tasks.gets) == count

    tasks = FakeTasks([detail("running")])
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: len(tasks.gets) >= 2)
    view.stop()
    qtbot.wait(60)
    count = len(tasks.gets)
    qtbot.wait(120)
    assert len(tasks.gets) == count


def test_view_blocked_line_names_the_reason(qtbot):
    tasks = FakeTasks([detail("blocked", error="Reconnect GitHub to allow actions")])
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: view.state_line.text().startswith("Blocked"))
    assert view.state_line.text() == "Blocked: Reconnect GitHub to allow actions"
    view.stop()


def test_connector_row_shows_reconnect_for_actions(gallery, monkeypatch):  # noqa: F811
    dialog, _, rows, providers = gallery
    github = next(p for p in providers if p["id"] == "github")
    github.update(oauth_available=True, oauth_supported=True, permissions="Read and act")
    rows[0]["connections"] = [
        dict(
            id="connection-1",
            provider="github",
            resource="team/project",
            status="Connected",
            actions="reconnect",
            version="connection-1",
        )
    ]
    dialog.refresh()
    dialog.filter.setCurrentIndex(dialog.filter.findData("all"))
    card = next(c for c in dialog.cards if c.accessibleName() == "Reconnect GitHub")
    texts = [w.text() for w in card.parent().findChildren(type(dialog.status))]
    assert "Reconnect to allow actions" in texts
    started = []
    monkeypatch.setattr(dialog, "connect_oauth", lambda: started.append(True))
    card.click()
    assert started == [True]
    assert dialog.selected_provider["id"] == "github"
    assert dialog.oauth.text() == "Reconnect"
    dialog.oauth.click()
    assert started == [True, True]
