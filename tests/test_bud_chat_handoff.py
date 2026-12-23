"""Finished Bud tasks offer their hand-off; delegated parts show while the parent waits."""

from types import SimpleNamespace

from test_bud_chat import ready_chat
from test_bud_chat_tasks import FakeTasks, detail
from test_connected import setup
from test_dots import dot

from aedrova.desktop.bud_task_view import BudTaskView
from aedrova.desktop.builds import BuildDialog
from aedrova.desktop.projects import save_binding


def finished(handoff=None, **extra):
    value = detail("completed")
    value["task"].update({"handoff": handoff, **extra})
    return value


def view_for(qtbot, value, interval=10**6):
    tasks = FakeTasks([value])
    view = BudTaskView(tasks, value["task"], {"name": "Orbit"}, interval=interval)
    qtbot.addWidget(view)
    view.apply(value)
    return tasks, view


def test_main_handoff_button_prefills_build_dialog_without_starting(qtbot, tmp_path, monkeypatch):
    handoff = {"target": "main", "request": "Fix the login crash", "context": "Seen on 2.3."}
    _, view = view_for(qtbot, finished(handoff))
    assert not view.handoff_button.isHidden()
    assert view.handoff_button.text() == "Build with Aedrova"
    assert view.handoff_note.isHidden()
    asked = []
    view.build_requested.connect(asked.append)
    view.handoff_button.click()
    assert asked == ["Fix the login crash\n\nContext:\nSeen on 2.3."]

    window, _ = setup(qtbot, tmp_path)
    started = []
    monkeypatch.setattr(BuildDialog, "start", lambda self, plan: started.append(plan))
    monkeypatch.setattr(
        "aedrova.desktop.builds.start_background_build",
        lambda *a, **k: started.append("background"),
    )
    from aedrova.desktop.bud_chat import build_handoff

    build_handoff(window, asked[0])
    qtbot.wait(30)
    assert window.build_dialog.request.toPlainText() == asked[0]
    assert started == []
    # Background builds would start a run for a named request; the hand-off still only prefills.
    save_binding(window, {"folder": str(tmp_path), "background_build": True})
    build_handoff(window, "Second request")
    qtbot.wait(30)
    assert window.build_dialog.request.toPlainText() == "Second request"
    assert started == []


def test_bud_handoff_button_opens_target_chat_with_prefilled_request(qtbot, tmp_path, monkeypatch):
    window, _, dialog, history, calls = ready_chat(qtbot, tmp_path)
    target = dot("Nova")
    handoff = {
        "target": target["id"],
        "request": "Draft the launch post",
        "context": "Ship Friday.",
    }
    tasks = FakeTasks([finished(handoff, handoff_name="Nova")])
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: tasks)
    monkeypatch.setattr("aedrova.desktop.bud_chat.POLL_INTERVAL", 20)
    dialog.send("Plan the launch")
    qtbot.waitUntil(lambda: bool(dialog.task_view and dialog.task_view.settled), timeout=5000)
    qtbot.waitUntil(lambda: not dialog.busy)
    view = dialog.task_view
    assert not view.handoff_button.isHidden()
    assert view.handoff_button.text() == "Ask Nova"
    sent = len(calls)
    window.account_dialog.snapshot["dots"] = [dialog.bud, target]
    view.handoff_button.click()
    chat = window.bud_chat
    qtbot.addWidget(chat)
    assert chat is not dialog and chat.bud["id"] == target["id"]
    qtbot.waitUntil(lambda: chat.loaded)
    expected = "Draft the launch post\n\nFrom " + dialog.bud["name"] + ":\nShip Friday."
    assert chat.composer.editor.toPlainText() == expected
    qtbot.wait(30)
    # Nothing is sent until the person presses send.
    assert [c for c in calls[sent:] if c[0] == "append_bud_message"] == []
    assert len(tasks.created) == 1


def test_handoff_note_shows_text_without_button(qtbot):
    handoff = {"target": None, "request": "Draft the post", "context": ""}
    note = "That Bud is no longer in this workspace."
    _, view = view_for(qtbot, finished(handoff, handoff_note=note))
    assert view.handoff_button.isHidden()
    assert not view.handoff_note.isHidden()
    assert view.handoff_note.text() == note


def test_delegation_card_and_waiting_line_with_child_rows(qtbot):
    approval = {"id": "a", "preview": "Ask Nova and Atlas to each take a part."}
    tasks = FakeTasks([detail("awaiting_approval", approval=approval)])
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: not view.approval_card.isHidden())
    assert view.preview.text() == approval["preview"]
    assert view.approve.text() == "Approve" and view.decline.text() == "Not now"

    def waiting(*states):
        value = detail("waiting_for_children")
        value["children"] = [
            {"id": "c1", "dot": "n", "title": "Write copy", "state": states[0], "name": "Nova"},
            {"id": "c2", "dot": "x", "title": "Check links", "state": states[1], "name": None},
        ]
        return value

    def decide(approval_id, approve):
        tasks.decisions.append((approval_id, approve))
        tasks.states = [waiting("running", "running")]
        return tasks.states[0]

    tasks.decide = decide
    view.approve.click()
    qtbot.waitUntil(lambda: view.state == "waiting_for_children")
    assert view.approval_card.isHidden()
    assert view.state_line.text() == "Waiting for Nova and Check links"
    assert [row.text() for row in view.visible_parts()] == [
        "Nova · Working on it",
        "Check links · Working on it",
    ]
    assert not view.settled and not view.terminal
    tasks.states = [waiting("completed", "running")]
    qtbot.waitUntil(lambda: view.visible_parts()[0].text() == "Nova · Done")
    assert view.state_line.text() == "Waiting for Check links"
    assert len(view.visible_parts()) == 2
    assert not view.settled

    many = detail("waiting_for_children")
    many["children"] = [
        {"id": str(i), "dot": "d", "title": "Part " + str(i), "state": "running", "name": None}
        for i in range(6)
    ]
    view.apply(many)
    assert len(view.visible_parts()) == 4
    assert view.state_line.text() == "Waiting for Part 0, Part 1, Part 2, Part 3 and 2 more"
    tasks.states = [detail("completed")]
    qtbot.waitUntil(lambda: view.terminal)
    assert view.visible_parts() == []
    assert view.state_line.text() == "Done"


def test_waiting_for_parts_keeps_the_chat_composer_locked(qtbot, tmp_path, monkeypatch):
    _, _, dialog, _, _ = ready_chat(qtbot, tmp_path)
    value = detail("waiting_for_children")
    value["children"] = [
        {"id": "c1", "dot": "n", "title": "Write copy", "state": "running", "name": "Nova"}
    ]
    tasks = FakeTasks([value])
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: tasks)
    monkeypatch.setattr("aedrova.desktop.bud_chat.POLL_INTERVAL", 20)
    dialog.send("Plan the launch")
    qtbot.waitUntil(lambda: bool(dialog.task_view) and dialog.task_view.state_line.text() != "")
    qtbot.waitUntil(lambda: len(tasks.gets) >= 2)
    assert dialog.task_view.state_line.text() == "Waiting for Nova"
    assert not dialog.task_view.settled
    assert not dialog.composer.isEnabled()
    assert not dialog.stop.isHidden()


def test_buttons_absent_without_handoff(qtbot):
    _, view = view_for(qtbot, finished())
    assert view.handoff_button.isHidden() and view.handoff_note.isHidden()
    handoff = {"target": "main", "request": "Fix it", "context": ""}
    running = detail("running")
    running["task"]["handoff"] = handoff
    _, view = view_for(qtbot, running)
    assert view.handoff_button.isHidden() and view.handoff_note.isHidden()


class ListedTasks(FakeTasks):
    """Listing rows carry the task's own fields, as the server's do."""

    def listing(self, workspace, dot):
        if not self.created:
            return []
        return [{**self.states[0]["task"], "reply_to": self.created[-1][3]}]


def test_reopened_chat_shows_finished_task_handoff(qtbot, tmp_path, monkeypatch):
    from datetime import UTC, datetime
    from uuid import uuid4

    from aedrova.desktop.bud_chat import BudChat

    window, _, dialog, history, _ = ready_chat(qtbot, tmp_path)
    handoff = {"target": "main", "request": "Fix the crash", "context": ""}
    tasks = ListedTasks([finished(handoff)])

    def worker_replies(_value):
        if history[-1]["role"] == "user":
            history.append(
                {
                    "id": str(uuid4()),
                    "body": "Aedrova should build this.",
                    "role": "assistant",
                    "created_at": datetime.now(UTC).isoformat(),
                }
            )

    tasks.on_get = worker_replies
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: tasks)
    monkeypatch.setattr("aedrova.desktop.bud_chat.POLL_INTERVAL", 20)
    dialog.send("Plan the fix")
    qtbot.waitUntil(lambda: len(dialog.history) == 2 and not dialog.busy, timeout=5000)
    dialog.reject()
    bud = dict(dialog.bud)
    reopened = BudChat(window, bud)
    qtbot.addWidget(reopened)
    qtbot.waitUntil(lambda: reopened.loaded)
    qtbot.waitUntil(lambda: bool(reopened.task_view), timeout=5000)
    qtbot.waitUntil(lambda: not reopened.busy)
    view = reopened.task_view
    assert view.settled
    assert not view.handoff_button.isHidden()
    assert view.handoff_button.text() == "Build with Aedrova"
    assert view.handoff["target"] == "main"
    assert reopened.composer.isEnabled()
    assert reopened.retry.isHidden() and reopened.stop.isHidden()
    gets, loads = len(tasks.gets), []
    reopened.load = lambda: loads.append(True)
    qtbot.wait(100)
    assert loads == [] and len(tasks.gets) == gets
    assert len(reopened.history) == 2
    bodies = [
        reopened.rows.itemAt(i).widget()
        for i in range(reopened.rows.count())
        if reopened.rows.itemAt(i).widget() is not view
        and type(reopened.rows.itemAt(i).widget()).__name__ == "Message"
    ]
    assert len(bodies) == 2

    note = "That Bud is no longer in this workspace."
    tasks.states = [finished({"target": None, "request": "x", "context": ""}, handoff_note=note)]
    reopened.reject()
    again = BudChat(window, bud)
    qtbot.addWidget(again)
    qtbot.waitUntil(lambda: bool(again.task_view) and not again.busy, timeout=5000)
    assert again.task_view.handoff_button.isHidden()
    assert again.task_view.handoff_note.text() == note


def test_ask_button_escapes_and_elides_the_bud_name(qtbot):
    handoff = {"target": "b", "request": "Draft", "context": ""}
    _, view = view_for(qtbot, finished(handoff, handoff_name="Sales & Support"))
    assert view.handoff_button.text() == "Ask Sales && Support"
    assert view.handoff_button.accessibleName() == "Open Sales & Support with this request"
    long_name = "N" * 60
    _, view = view_for(qtbot, finished(handoff, handoff_name=long_name))
    assert view.handoff_button.text() == "Ask " + "N" * 40 + "…"


def test_build_handoff_caps_the_request_and_explains_an_open_clarification(
    qtbot, tmp_path, monkeypatch
):
    from aedrova.desktop.bud_chat import build_handoff

    window, _ = setup(qtbot, tmp_path)
    monkeypatch.setattr(BuildDialog, "start", lambda self, plan: None)
    build_handoff(window, "x" * 5000)
    assert window.build_dialog.request.toPlainText() == "x" * 4000
    window.build_dialog.clarification = {"question": "Which folder?"}
    window.build_dialog.question_form = SimpleNamespace(focus_first=lambda: None)
    window.notice.setText("")
    build_handoff(window, "Another request")
    assert window.build_dialog.request.toPlainText() == "x" * 4000
    assert window.notice.text() == "Finish the open build first, then try again."


def test_background_builds_with_no_dialog_open_it_empty_then_fill_it(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.bud_chat import build_handoff

    window, _ = setup(qtbot, tmp_path)
    started = []
    monkeypatch.setattr(BuildDialog, "start", lambda self, plan: started.append(plan))
    monkeypatch.setattr(
        "aedrova.desktop.builds.start_background_build",
        lambda *a, **k: started.append("background"),
    )
    save_binding(window, {"folder": str(tmp_path), "background_build": True})
    assert getattr(window, "build_dialog", None) is None
    build_handoff(window, "Fix the crash")
    qtbot.wait(100)
    assert window.build_dialog.request.toPlainText() == "Fix the crash"
    assert started == []


def test_ask_a_removed_bud_shows_a_notice_and_prefills_nothing(qtbot, tmp_path):
    window, _, dialog, _, _ = ready_chat(qtbot, tmp_path)
    window.account_dialog.snapshot["dots"] = [dialog.bud]
    dialog.ask_handoff(dot("Gone")["id"], "Draft the launch post")
    assert window.notice.text() == "This Bud is no longer available in your workspace."
    assert getattr(window, "bud_chat", None) in (None, dialog)
    assert dialog.composer.editor.toPlainText() == ""


def part_asking(state="awaiting_approval"):
    value = detail("waiting_for_children")
    value["children"] = [
        {"id": "c1", "dot": "n", "title": "Write copy", "state": state, "name": "Nova"},
        {"id": "c2", "dot": "x", "title": "Check links", "state": "running", "name": "Atlas"},
    ]
    if state == "awaiting_approval":
        value["approval"] = {
            "id": "a2",
            "step": 1,
            "preview": "Comment on the PR",
            "state": "pending",
            "task": "c1",
            "name": "Nova",
        }
    return value


def test_a_part_approval_shows_on_the_waiting_parent_and_is_decided_once(qtbot):
    tasks = FakeTasks([part_asking()])

    def decide(approval_id, approve):
        tasks.decisions.append((approval_id, approve))
        tasks.states = [part_asking("running")]
        # The server answers with the part's own detail; the parent view must not adopt it.
        return detail("running", task_id="c1")

    tasks.decide = decide
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: not view.approval_card.isHidden())
    assert view.state == "waiting_for_children"
    assert view.preview.text() == "Nova wants to: Comment on the PR"
    assert view.state_line.text() == "Waiting for Nova and Atlas"
    view.approve.click()
    view.approve.click()
    view.decline.click()
    qtbot.waitUntil(lambda: bool(tasks.decisions))
    qtbot.waitUntil(lambda: view.approval_card.isHidden())
    qtbot.wait(60)
    assert tasks.decisions == [("a2", True)]
    assert view.task["id"] == "t" and view.state == "waiting_for_children"
    assert not view.settled
    view.stop()


def test_not_now_on_a_part_approval_sends_a_decline(qtbot):
    tasks = FakeTasks([part_asking()])

    def decide(approval_id, approve):
        tasks.decisions.append((approval_id, approve))
        tasks.states = [part_asking("failed")]
        return detail("failed", task_id="c1", error="Not approved.")

    tasks.decide = decide
    view = BudTaskView(tasks, {"id": "t", "state": "assigned"}, {"name": "Orbit"}, interval=20)
    qtbot.addWidget(view)
    qtbot.waitUntil(lambda: not view.approval_card.isHidden())
    view.decline.click()
    qtbot.waitUntil(lambda: tasks.decisions == [("a2", False)])
    qtbot.waitUntil(lambda: view.approval_card.isHidden())
    assert view.task["id"] == "t" and not view.terminal
    view.stop()
