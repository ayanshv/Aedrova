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

    def listing(self, workspace, dot):
        """Task "t" answers the newest created question, in its current state."""
        if not self.created:
            return []
        state = self.states[0]["task"]["state"]
        return [{"id": "t", "reply_to": self.created[-1][3], "state": state}]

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
    assert dialog.task_view.workspace == "w"  # Google previews load for this workspace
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
    changes, settled = [], []
    tasks = FakeTasks(
        [detail("running"), detail("running"), detail("blocked", error="GitHub needs access")]
        + [detail("completed")]
    )
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    view.changed.connect(changes.append)
    view.settled_signal.connect(settled.append)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: view.settled)
    assert changes == ["running", "blocked"]
    assert view.state_line.text() == "Blocked: GitHub needs access"
    assert not view.terminal and len(settled) == 1
    count = len(tasks.gets)
    qtbot.wait(120)
    assert len(tasks.gets) == count

    tasks = FakeTasks([detail("running"), detail("completed")])
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: view.terminal)
    assert view.settled and view.state_line.text() == "Done"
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


class Refused(RuntimeError):
    def __init__(self, status):
        super().__init__("Not Found")
        self.status = status


def test_view_ends_following_when_the_task_is_gone(qtbot):
    tasks = FakeTasks([detail("running")])

    def gone(task_id):
        tasks.gets.append(task_id)
        raise Refused(404)

    tasks.get = gone
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: view.settled)
    assert view.state_line.text() == "Couldn’t follow this task."
    qtbot.wait(120)
    assert len(tasks.gets) == 1


def test_cancel_of_a_missing_task_ends_following(qtbot):
    tasks = FakeTasks([detail("running")])

    def missing(task_id):
        raise Refused(404)

    tasks.cancel = missing
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=10**6)
    qtbot.addWidget(view)
    view.cancel()
    qtbot.waitUntil(lambda: view.settled)
    assert view.state_line.text() == "Couldn’t follow this task."


def test_transient_poll_errors_show_a_note_and_back_off(qtbot):
    from aedrova.desktop.bud_task_view import retry_delay

    assert [retry_delay(2000, n) for n in (1, 2, 3, 4, 9)] == [4000, 8000, 16000, 30000, 30000]
    tasks = FakeTasks([detail("running")])
    real_get, failures = tasks.get, []

    def flaky(task_id):
        if len(failures) < 2:
            failures.append(task_id)
            raise RuntimeError("Could not reach the Bud connector service.")
        return real_get(task_id)

    tasks.get = flaky
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: len(failures) == 1 and not view.note.isHidden())
    assert view.note.text() == "Couldn’t refresh. Trying again."
    assert view.state_line.text() == "Working on it"
    assert view.timer.interval() == 40
    qtbot.waitUntil(lambda: len(failures) == 2)
    qtbot.waitUntil(lambda: view.timer.interval() == 80)
    qtbot.waitUntil(lambda: len(tasks.gets) >= 1 and view.note.isHidden(), timeout=3000)
    assert not view.settled
    view.stop()


def test_duplicate_approve_sends_one_decision(qtbot):
    approval = {"id": "a1", "preview": "Create issue", "state": "pending"}
    tasks = FakeTasks([detail("awaiting_approval", approval=approval)])
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: not view.approval_card.isHidden())
    view.approve.click()
    view.approve.click()
    view.decide(True)
    view.decline.click()
    qtbot.waitUntil(lambda: bool(tasks.decisions))
    qtbot.wait(100)
    assert tasks.decisions == [("a1", True)]
    view.stop()


def chat_with_tasks(qtbot, tmp_path, monkeypatch, tasks):
    _, _, dialog, history, _ = ready_chat(qtbot, tmp_path)
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: tasks)
    monkeypatch.setattr("aedrova.desktop.bud_chat.POLL_INTERVAL", 20)
    return dialog, history


def test_chat_composer_is_enabled_once_blocked_and_a_new_message_replaces_it(
    qtbot, tmp_path, monkeypatch
):
    tasks = FakeTasks([detail("running"), detail("blocked", error="Reconnect GitHub")])
    dialog, _ = chat_with_tasks(qtbot, tmp_path, monkeypatch, tasks)
    dialog.send("Open an issue")
    qtbot.waitUntil(lambda: dialog.task_view is not None and dialog.task_view.settled)
    first = dialog.task_view
    qtbot.waitUntil(lambda: dialog.composer.isEnabled() and not dialog.busy)
    assert first.state_line.text() == "Blocked: Reconnect GitHub"
    assert not dialog.retry.isHidden()
    tasks.states = [detail("running")]
    dialog.send("Try a different repository")
    qtbot.waitUntil(lambda: len(tasks.created) == 2)
    qtbot.waitUntil(lambda: dialog.task_view is not first and dialog.task_view is not None)
    qtbot.waitUntil(lambda: len(dialog.feed.widget().findChildren(BudTaskView)) == 1)
    assert dialog.feed.widget().findChildren(BudTaskView) == [dialog.task_view]
    assert not dialog.composer.isEnabled() and not dialog.stop.isHidden()


def test_chat_settles_when_the_task_cannot_be_followed(qtbot, tmp_path, monkeypatch):
    tasks = FakeTasks([detail("running")])

    def gone(task_id):
        raise Refused(403)

    tasks.get = gone
    dialog, _ = chat_with_tasks(qtbot, tmp_path, monkeypatch, tasks)
    dialog.send("Open an issue")
    qtbot.waitUntil(lambda: dialog.task_view is not None and dialog.task_view.settled)
    qtbot.waitUntil(lambda: dialog.composer.isEnabled() and not dialog.busy)
    assert dialog.task_view.state_line.text() == "Couldn’t follow this task."
    assert dialog.stop.isHidden()


def test_closing_the_chat_mid_task_stops_polling(qtbot, tmp_path, monkeypatch):
    tasks = FakeTasks([detail("running")])
    dialog, _ = chat_with_tasks(qtbot, tmp_path, monkeypatch, tasks)
    dialog.send("Open an issue")
    qtbot.waitUntil(lambda: len(tasks.gets) >= 2)
    dialog.reject()
    qtbot.wait(60)
    count = len(tasks.gets)
    qtbot.wait(150)
    assert len(tasks.gets) == count
    assert tasks.cancelled == []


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


def test_reconnect_needs_account_sign_in_before_restarting_oauth(gallery, monkeypatch):  # noqa: F811
    dialog, _, rows, providers = gallery
    github = next(p for p in providers if p["id"] == "github")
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
    started = []
    monkeypatch.setattr(dialog, "connect_oauth", lambda: started.append(True))
    dialog.open_provider(github)
    dialog.connection_action()
    assert started == []
    assert dialog.oauth.text() != "Reconnect"


APPROVAL = {"id": "a", "step": 1, "preview": "Create issue in GitHub", "state": "pending"}


def test_reopening_the_chat_reattaches_the_task_and_its_approval(qtbot, tmp_path, monkeypatch):
    from test_dots import dot

    from aedrova.desktop.bud_chat import BudChat

    window, _, dialog, history, _ = ready_chat(qtbot, tmp_path)
    tasks = FakeTasks([detail("awaiting_approval", approval=APPROVAL)])
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: tasks)
    monkeypatch.setattr("aedrova.desktop.bud_chat.POLL_INTERVAL", 20)
    dialog.send("Open an issue for the crash")
    qtbot.waitUntil(
        lambda: dialog.task_view is not None and not dialog.task_view.approval_card.isHidden()
    )
    dialog.reject()

    reopened = BudChat(window, dot())
    qtbot.addWidget(reopened)
    qtbot.waitUntil(
        lambda: reopened.task_view is not None and not reopened.task_view.approval_card.isHidden()
    )
    assert reopened.task_question == history[0]["id"]
    assert reopened.task_view.state_line.text() == "Waiting for your approval"
    assert reopened.retry.isHidden()
    assert "Retry" not in reopened.status.text()
    assert not reopened.stop.isHidden()
    assert len(tasks.created) == 1
    reopened.task_view.approve.click()
    qtbot.waitUntil(lambda: tasks.decisions == [("a", True)])
    assert len(tasks.created) == 1


def test_reopening_with_no_open_task_offers_retry(qtbot, tmp_path, monkeypatch):
    from test_dots import dot

    from aedrova.desktop.bud_chat import BudChat

    window, _, dialog, history, _ = ready_chat(qtbot, tmp_path)
    tasks = FakeTasks([detail("failed", error="Not approved.")])
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: tasks)
    monkeypatch.setattr("aedrova.desktop.bud_chat.POLL_INTERVAL", 20)
    dialog.send("Open an issue for the crash")
    qtbot.waitUntil(lambda: dialog.task_view is not None and dialog.task_view.settled)
    dialog.reject()

    reopened = BudChat(window, dot())
    qtbot.addWidget(reopened)
    qtbot.waitUntil(lambda: not reopened.retry.isHidden() and not reopened.busy)
    assert reopened.task_view is None
    assert reopened.status.text() == "Your last question is saved. Retry to get a reply."


def test_a_404_on_create_answers_on_this_computer(qtbot, tmp_path, monkeypatch):
    from test_connected import snapshot

    from aedrova.agents.managed import ServiceRefused

    _, service, dialog, history, _ = ready_chat(qtbot, tmp_path)
    tasks = FakeTasks([detail("running")])

    def refused(*_args):
        tasks.on = False  # the server switched tasks off
        raise ServiceRefused("Not found", 404)

    tasks.create = refused
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: tasks)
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
    assert dialog.task_view is None and dialog.tasks is False


def test_task_view_waiting_for_app_lines(qtbot):
    data = detail("waiting_for_app")
    view = BudTaskView(FakeTasks([data]), data["task"], {"name": "Kit"})
    qtbot.addWidget(view)
    view.apply(data)
    assert view.state_line.text() == "Waiting for Aedrova to open"
    data["task"]["device_online"] = True
    view.apply(data)
    assert view.state_line.text() == "Using the browser"


def test_a_late_refresh_after_the_view_is_destroyed_is_ignored(qtbot):
    import threading

    from shiboken6 import delete

    release, asked = threading.Event(), threading.Event()
    tasks = FakeTasks([detail("running")])

    def slow(task_id):
        asked.set()
        release.wait(5)
        raise RuntimeError("network down")

    tasks.get = slow
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=10)
    qtbot.waitUntil(asked.is_set)
    # The chat is torn down without stopping the view, while a refresh is in flight.
    delete(view)
    release.set()
    qtbot.wait(100)
