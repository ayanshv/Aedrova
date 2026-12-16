"""Google file cards in a Bud task's view: finished steps and approvals."""

import threading

import pytest
from PySide6.QtWidgets import QLabel

from aedrova.desktop.agent_stream import ActivityRow
from aedrova.desktop.bud_task_view import BudTaskView
from aedrova.desktop.google_cards import GoogleFileCard

URL = "https://docs.google.com/document/d/f1/edit"


def detail(state, *, steps=(), approval=None, task_id="t"):
    return {"task": {"id": task_id, "state": state}, "steps": list(steps), "approval": approval}


def doc_card(**extra):
    card = {
        "app": "docs",
        "kind": "proposed",
        "title": "Launch plan",
        "file_id": "f1",
        "url": URL,
        "excerpt": [{"text": "Ship on Monday", "mark": "added"}],
    }
    card.update(extra)
    return card


def approval(card=None, **extra):
    value = {"id": "a1", "preview": "Edit Launch plan: add one line", "task": "t"}
    if card is not None:
        value["card"] = card
    value.update(extra)
    return value


class FakeTasks:
    def __init__(self):
        self.decisions, self.previews = [], []
        self.fail = 0
        self.gate = None  # a decide waits here when set, as a slow network would

    def get(self, task_id):
        return detail("running")

    def decide(self, approval_id, approve):
        self.decisions.append((approval_id, approve))
        if self.gate is not None:
            self.gate.wait(5)
        if self.fail:
            self.fail -= 1
            raise RuntimeError("Couldn’t send your answer. Try again.")
        return detail("running")

    def preview_image(self, workspace, file_id, slide=None):
        self.previews.append((workspace, file_id, slide))
        return None


@pytest.fixture
def make(qtbot):
    def build(tasks=None, *, workspace="w"):
        view = BudTaskView(
            tasks or FakeTasks(),
            {"id": "t", "state": "running"},
            {"name": "Mira"},
            interval=100000,
            workspace=workspace,
        )
        qtbot.addWidget(view)
        view.resize(640, 800)
        view.show()
        return view

    return build


def ask_text(card):
    return " ".join(label.text() for label in card.ask.findChildren(QLabel))


def cards(view):
    return view.findChildren(GoogleFileCard)


def test_finished_step_with_a_card_shows_the_card_instead_of_a_row(qtbot, make):
    tasks = FakeTasks()
    view = make(tasks)
    step = {
        "seq": 1,
        "state": "done",
        "summary": "Created Launch plan",
        "card": doc_card(kind="new", excerpt=None),
    }
    view.apply(detail("running", steps=[step]))
    assert view.step_rows == []
    assert [c.title_text for c in view.step_cards] == ["Launch plan"]
    assert not view.step_cards[0].approval
    # The preview image loads through the task client, for this workspace.
    qtbot.waitUntil(lambda: tasks.previews == [("w", "f1", None)])
    # The same step on the next poll adds nothing.
    view.apply(detail("running", steps=[step]))
    assert len(view.step_cards) == 1


def test_finished_step_without_a_card_stays_a_row(make):
    view = make()
    step = {"seq": 1, "state": "done", "summary": "Created issue 7", "card": None}
    view.apply(detail("running", steps=[step, {"seq": 2, "state": "done", "summary": "Two"}]))
    assert [type(row) for row in view.step_rows] == [ActivityRow, ActivityRow]
    assert view.step_rows[0].summary == "Created issue 7"
    assert view.step_cards == [] and cards(view) == []


def test_failed_step_keeps_its_row_even_with_a_card(make):
    view = make()
    step = {"seq": 1, "state": "failed", "summary": "Edit Launch plan", "card": doc_card()}
    view.apply(detail("running", steps=[step]))
    assert view.step_cards == []
    assert view.step_rows[0].summary == "Didn’t complete · Edit Launch plan"


def test_a_decided_card_stays_when_a_text_approval_follows(qtbot, make):
    tasks = FakeTasks()
    view = make(tasks)
    view.apply(detail("awaiting_approval", approval=approval(doc_card())))
    card = view.approval_view
    tasks.decide = lambda approval_id, approve: detail(
        "awaiting_approval", approval=approval(id="a2")
    )
    card.allow.click()
    qtbot.waitUntil(lambda: not view.deciding)
    assert view.step_cards == [card] and card.settled
    assert not view.approval_card.isHidden()
    assert view.approval["id"] == "a2"


def test_approval_without_a_card_shows_the_text_preview(make):
    view = make()
    view.apply(detail("awaiting_approval", approval=approval()))
    assert not view.approval_card.isHidden()
    assert view.preview.text() == "Edit Launch plan: add one line"
    assert view.approval_view is None and cards(view) == []


def test_approval_with_a_card_shows_the_card_in_place_of_the_text(qtbot, make):
    view = make()
    view.apply(detail("awaiting_approval", approval=approval(doc_card())))
    card = view.approval_view
    assert isinstance(card, GoogleFileCard) and card.approval
    assert view.approval_card.isHidden()
    qtbot.waitUntil(card.isVisible)  # a widget added to a shown view appears on the next turn
    assert "so Mira asks before changing it" in ask_text(card)
    # Each poll of the same approval keeps the same card.
    view.apply(detail("awaiting_approval", approval=approval(doc_card())))
    assert view.approval_view is card and len(cards(view)) == 1


def test_a_parts_approval_card_names_that_parts_bud(make):
    view = make()
    part = approval(doc_card(), task="child", name="Nova")
    view.apply(detail("waiting_for_children", approval=part))
    assert "so Nova asks before changing it" in ask_text(view.approval_view)


def test_card_decision_uses_decide_and_settles_once_accepted(qtbot, make):
    tasks = FakeTasks()
    view = make(tasks)
    view.apply(detail("awaiting_approval", approval=approval(doc_card())))
    card = view.approval_view
    card.allow.click()
    qtbot.waitUntil(lambda: not view.deciding)
    assert tasks.decisions == [("a1", True)]
    assert card.settled and not card.verdict_row.isHidden()
    assert card.settled_text.text() == "You allowed the edit to Launch plan."
    # The decided card stays in the task's history; the approval area is free again.
    assert view.approval_view is None
    assert view.step_cards == [card]
    assert view.approval_card.isHidden()


def test_not_now_on_a_card_declines(qtbot, make):
    tasks = FakeTasks()
    view = make(tasks)
    view.apply(detail("awaiting_approval", approval=approval(doc_card())))
    view.approval_view.not_now.click()
    qtbot.waitUntil(lambda: not view.deciding)
    assert tasks.decisions == [("a1", False)]


def test_failed_card_decision_keeps_the_buttons_usable(qtbot, make):
    tasks = FakeTasks()
    tasks.fail = 1
    view = make(tasks)
    view.apply(detail("awaiting_approval", approval=approval(doc_card(excerpt=None))))
    card = view.approval_view
    qtbot.waitUntil(lambda: len(tasks.previews) == 1)  # the page image, loaded once
    loads = len(tasks.previews)
    card.allow.click()
    qtbot.waitUntil(lambda: not view.deciding)
    assert view.note.text() == "Couldn’t send your answer. Try again."
    assert not view.note.isHidden()
    # The same card asks again: no rebuild, no new preview load, buttons usable.
    assert view.approval_view is card and not card.settled
    assert card.verdict_row.isHidden() and not card.foot.isHidden()
    assert card.allow.isEnabled() and card.not_now.isEnabled()
    assert len(tasks.previews) == loads
    card.allow.click()
    qtbot.waitUntil(lambda: len(tasks.decisions) == 2 and not view.deciding)
    assert tasks.decisions[-1] == ("a1", True)
    assert card.settled and view.step_cards == [card]


def test_card_waits_for_the_answer_before_settling(qtbot, make):
    tasks = FakeTasks()
    tasks.gate = threading.Event()
    view = make(tasks)
    view.apply(detail("awaiting_approval", approval=approval(doc_card())))
    card = view.approval_view
    card.allow.click()
    assert view.deciding and not card.settled
    assert not card.allow.isEnabled() and not card.not_now.isEnabled()
    tasks.gate.set()
    qtbot.waitUntil(lambda: not view.deciding)
    assert card.settled and card.settled_text.text() == "You allowed the edit to Launch plan."


@pytest.mark.parametrize("second", ["allow", "not_now"])
def test_a_card_sends_one_decision(qtbot, make, second):
    tasks = FakeTasks()
    tasks.gate = threading.Event()
    view = make(tasks)
    view.apply(detail("awaiting_approval", approval=approval(doc_card())))
    card = view.approval_view
    card.allow.click()
    getattr(card, second).click()
    tasks.gate.set()
    qtbot.waitUntil(lambda: not view.deciding)
    qtbot.wait(20)
    assert tasks.decisions == [("a1", True)]


def test_card_retired_while_its_answer_is_pending_leaves_no_line(qtbot, make):
    tasks = FakeTasks()
    tasks.gate, tasks.fail = threading.Event(), 1
    view = make(tasks)
    view.apply(detail("awaiting_approval", approval=approval(doc_card())))
    card = view.approval_view
    card.allow.click()
    view.apply(detail("running"))  # a poll: the approval is no longer pending
    assert view.approval_view is None and view.step_cards == []
    tasks.gate.set()
    qtbot.waitUntil(lambda: not view.deciding)
    qtbot.wait(20)
    assert view.step_cards == [] and view.approval_view is None
    live = [c for c in cards(view) if c.isVisible()]
    assert live == []
    assert not any(c.settled for c in cards(view))


def test_a_new_approval_replaces_an_undecided_card(make):
    view = make()
    view.apply(detail("awaiting_approval", approval=approval(doc_card())))
    first = view.approval_view
    view.apply(detail("awaiting_approval", approval=approval(doc_card(title="Budget"), id="a2")))
    assert view.approval_view is not first
    assert view.approval_view.title_text == "Budget"
    view.apply(detail("running"))
    assert view.approval_view is None
    assert view.step_cards == []  # never decided here: nothing kept


def test_card_opens_only_google_docs_links(make, monkeypatch):
    opened = []
    monkeypatch.setattr("aedrova.desktop.bud_task_view.webbrowser.open", opened.append)
    view = make()
    step = {"seq": 1, "state": "done", "summary": "Made it", "card": doc_card()}
    view.apply(detail("running", steps=[step]))
    card = view.step_cards[0]
    card.open_requested.emit(URL)
    for bad in (
        "http://docs.google.com/document/d/f1",
        "https://evil.example/document",
        "https://docs.google.com.evil.example/x",
        "https://user@docs.google.com/x",
        "file:///etc/passwd",
        "",
    ):
        card.open_requested.emit(bad)
    assert opened == [URL]
    # What opens is the address as checked, not the raw text.
    card.open_requested.emit("HTTPS://docs.google.com/document/d/f1/edit")
    assert opened[-1] == URL


def test_card_height_changes_reach_the_chat(qtbot, make):
    view = make()
    step = {"seq": 1, "state": "done", "summary": "Made it", "card": doc_card()}
    view.apply(detail("running", steps=[step]))
    with qtbot.waitSignal(view.layout_changed, timeout=1000):
        view.step_cards[0].changed.emit()


def test_card_unavailable_is_passed_through(make):
    view = make()
    step = {"seq": 1, "state": "done", "summary": "Made it", "card": doc_card(unavailable=True)}
    view.apply(detail("running", steps=[step]))
    assert view.step_cards[0].unavailable
