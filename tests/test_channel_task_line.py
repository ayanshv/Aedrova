"""One line above the message box shows a channel task: copy for all, controls for approvers."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QPushButton

from aedrova.desktop.bud_task_view import BudTaskView, state_text
from aedrova.desktop.channel_tasks import ChannelTaskContext, ChannelTaskStrip, line_text

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
BUD = {"id": "d1", "name": "Pebble", "color": "blue", "shape": "round", "workspace_id": "w"}
MENTION = "11111111-1111-4111-8111-111111111111"


def row(state="working", *, task="t1", parent=None, author="asker", age=5, prompt=MENTION):
    return {
        "task_id": task,
        "workspace_id": "w",
        "channel_id": "c",
        "parent_id": parent,
        "prompt_id": prompt,
        "dot_id": "d1",
        "author_id": author,
        "state": state,
        "created_at": (NOW - timedelta(seconds=age)).isoformat(),
        "updated_at": NOW.isoformat(),
    }


@pytest.mark.parametrize(
    ("state", "age", "text"),
    [
        ("queued", 5, "Pebble is working on it"),
        ("queued", 61, "Pebble has not started yet"),
        ("working", 600, "Pebble is working on it"),
        ("needs_approval", 5, "Waiting for Ayansh to approve"),
        ("needs_app", 5, "Waiting for Ayansh’s computer"),
        ("failed", 5, "Pebble couldn’t finish"),
        ("stopped", 5, "Stopped"),
        ("done", 5, ""),
        ("surprise", 5, ""),
    ],
)
def test_every_state_has_its_exact_copy(state, age, text):
    assert line_text(row(state, age=age), bud="Pebble", person="Ayansh", now=NOW) == text


def test_the_private_chat_also_says_a_task_has_not_started_after_a_minute():
    assert state_text("assigned", waited=30) == "Working on it"
    assert state_text("assigned", waited=61, bud="Pebble") == "Pebble has not started yet"
    assert state_text("running", waited=999) == "Working on it"


class Tasks:
    def __init__(self):
        self.created, self.gets = [], []

    def get(self, task_id):
        self.gets.append(task_id)
        return {"task": {"id": task_id, "state": "running"}, "steps": [], "approval": None}

    def create_channel(self, workspace, dot, message, avatar):
        self.created.append((workspace, dot, message, avatar))
        return {"id": "t2", "state": "assigned"}


def strip(qtbot, *, me="asker", admin=False, thread=None):
    tasks = Tasks()
    widget = ChannelTaskStrip(thread=thread)
    qtbot.addWidget(widget)
    widget.configure(
        ChannelTaskContext(
            user_id=me,
            admin=admin,
            people={"asker": "Ayansh", "mate": "Maya"},
            buds={"d1": BUD},
            tasks=tasks,
            workspace="w",
            now=lambda: NOW,
            interval=60000,
        )
    )
    widget.show()
    return widget, tasks


def test_a_teammate_sees_the_line_and_nothing_to_act_on(qtbot):
    widget, tasks = strip(qtbot, me="mate")
    widget.show_rows([row("needs_approval")])
    assert widget.line_texts() == ["Waiting for Ayansh to approve"]
    assert not widget.findChildren(BudTaskView) and not widget.findChildren(QPushButton)
    assert tasks.gets == []  # a teammate never reads the task itself


def test_the_asker_and_an_admin_get_the_task_view_with_its_controls(qtbot):
    for options in ({"me": "asker"}, {"me": "boss", "admin": True}):
        widget, _ = strip(qtbot, **options)
        widget.show_rows([row("working")])
        [view] = widget.findChildren(BudTaskView)
        assert view.bud["name"] == "Pebble" and view.task["id"] == "t1"
        same = widget.findChildren(BudTaskView)[0]
        widget.show_rows([row("working")])
        assert widget.findChildren(BudTaskView)[0] is same  # kept across refreshes


def test_a_threads_task_shows_only_in_that_thread(qtbot):
    channel, _ = strip(qtbot)
    thread, _ = strip(qtbot, thread="p1")
    rows = [row(task="a"), row(task="b", parent="p1"), row(task="c", parent="other")]
    channel.show_rows(rows)
    thread.show_rows(rows)
    assert [v.task["id"] for v in channel.findChildren(BudTaskView)] == ["a"]
    assert [v.task["id"] for v in thread.findChildren(BudTaskView)] == ["b"]


def test_a_finished_task_leaves_the_line_and_an_empty_strip_hides(qtbot):
    widget, _ = strip(qtbot, me="mate")
    widget.show_rows([row("working")])
    assert widget.isVisible()
    widget.show_rows([row("done")])
    assert widget.line_texts() == [] and not widget.isVisible()


def test_clearing_the_strip_stops_following_every_task(qtbot):
    widget, _ = strip(qtbot)
    widget.show_rows([row("working")])
    [view] = widget.findChildren(BudTaskView)
    widget.clear()
    assert view.closed and not widget.isVisible() and not widget.findChildren(BudTaskView)


def test_the_has_not_started_text_arrives_without_a_new_request(qtbot):
    clock = {"now": NOW}
    widget, tasks = strip(qtbot, me="mate")
    widget.context.now = lambda: clock["now"]
    widget.show_rows([row("queued", age=5)])
    assert widget.line_texts() == ["Pebble is working on it"]
    clock["now"] = NOW + timedelta(seconds=70)
    widget.tick()
    assert widget.line_texts() == ["Pebble has not started yet"] and tasks.gets == []


def test_try_again_starts_the_same_mention_again(qtbot):
    widget, tasks = strip(qtbot)
    widget.show_rows([row("failed")])
    [again] = [b for b in widget.findChildren(QPushButton) if b.text() == "Try again"]
    again.click()
    qtbot.waitUntil(lambda: bool(tasks.created), timeout=5000)
    assert tasks.created[0][:3] == ("w", "d1", MENTION)
    assert tasks.created[0][3]["name"] == "Pebble"


def test_a_teammate_has_no_try_again(qtbot):
    widget, _ = strip(qtbot, me="mate")
    widget.show_rows([row("failed")])
    assert widget.line_texts() == ["Pebble couldn’t finish"]
    assert not widget.findChildren(QPushButton)


def test_a_task_from_an_unknown_bud_or_person_still_reads_plainly(qtbot):
    widget, _ = strip(qtbot, me="mate")
    odd = {**row("needs_approval"), "dot_id": "gone", "author_id": "nobody"}
    widget.show_rows([odd])
    assert widget.line_texts() == ["Waiting for someone to approve"]


def snapshot_with(rows, *, members=None):
    return {
        "channels": [{"id": "c"}],
        "members": members or [{"workspace_id": "w", "user_id": "u", "role": "member"}],
        "dots": [{**BUD, "workspace_id": "w"}],
        "chat": {
            "workspace_id": "w",
            "people": [{"user_id": "u", "display_name": "Ayansh"}],
            "bud_tasks": rows,
        },
    }


def test_the_chat_draws_the_channels_tasks_and_forgets_them_on_leaving(
    qtbot, tmp_path, monkeypatch
):
    from test_connected import setup

    monkeypatch.setattr("aedrova.dots.client.client", lambda service: Tasks())
    window, _service = setup(qtbot, tmp_path)
    collab = window.collaboration
    mine = {**row("working", author="u"), "channel_id": window.channel_id}
    other_channel = {**row("working", task="x", author="u"), "channel_id": "elsewhere"}
    collab.sync(snapshot_with([mine, other_channel]))
    assert [v.task["id"] for v in collab.task_strip.findChildren(BudTaskView)] == ["t1"]
    assert not collab.thread_task_strip.isVisible()  # no thread is open

    window.thread_id = "p1"
    inside = {**row("working", task="y", parent="p1", author="u"), "channel_id": window.channel_id}
    collab.sync(snapshot_with([mine, inside]))
    assert [v.task["id"] for v in collab.thread_task_strip.findChildren(BudTaskView)] == ["y"]

    collab.sync(snapshot_with([]))  # the channel has no open task now
    assert not collab.task_strip.entries and not collab.thread_task_strip.entries


def test_signing_out_clears_the_strips_and_their_polling(qtbot, tmp_path, monkeypatch):
    from test_connected import setup

    monkeypatch.setattr("aedrova.dots.client.client", lambda service: Tasks())
    window, _service = setup(qtbot, tmp_path)
    collab = window.collaboration
    collab.sync(snapshot_with([{**row("working", author="u"), "channel_id": window.channel_id}]))
    [view] = collab.task_strip.findChildren(BudTaskView)
    collab.reset()
    assert view.closed and not collab.task_strip.entries


def test_the_service_reads_open_and_recent_channel_tasks_and_survives_a_missing_table():
    from aedrova.identity.service import IdentityService

    class Query:
        def __init__(self, error=None):
            self.calls, self.error = [], error

        def __getattr__(self, name):
            def call(*args, **kwargs):
                self.calls.append((name, args))
                return self

            return call

        def execute(self):
            if self.error:
                raise self.error
            return SimpleNamespace(data=[{"task_id": "t"}])

    class Missing(Exception):
        code = "PGRST205"

    def service(query):
        item = IdentityService.__new__(IdentityService)
        item._authenticated = lambda: None
        item.client = SimpleNamespace(table=lambda name: query)
        return item

    query = Query()
    assert service(query).bud_channel_tasks("c") == [{"task_id": "t"}]
    names = [name for name, _ in query.calls]
    assert ("eq", ("channel_id", "c")) in query.calls and ("limit", (12,)) in query.calls
    assert "or_" in names
    assert service(Query(Missing())).bud_channel_tasks("c") == []
