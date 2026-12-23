"""Live task list, approval and question cards, and the working indicator."""

import pytest
from test_connected import setup

from aedrova.desktop.agent_components import (
    ApprovalCard,
    FourDots,
    PromptCard,
    StepChecklist,
)


def test_chat_flow_fills_in_without_inventing_progress(qtbot):
    steps = StepChecklist()
    qtbot.addWidget(steps)
    steps.observe("Checking workspace access…")
    assert steps.states() == [
        ("access", "running"),
        ("context", "pending"),
        ("respond", "pending"),
    ]
    steps.observe("Writing a response…")
    # Context never ran for this request, so it is dropped rather than shown as done.
    assert steps.states() == [("access", "done"), ("respond", "running")]
    steps.finish()
    assert steps.states() == [("access", "done"), ("respond", "done")]


def test_build_flow_tracks_commands_edits_and_failed_checks(qtbot):
    steps = StepChecklist()
    qtbot.addWidget(steps)
    steps.observe("Preparing an independent local Git copy…")
    steps.observe("Running: ls src")
    assert steps.states()[0] == ("copy", "running")
    steps.observe("Plan ready · starting background build…")
    assert dict(steps.states())["plan"] == "done"  # planning ran between the two updates
    steps.observe("Files changed: []")
    assert dict(steps.states())["build"] == "running"
    steps.observe("Running: python -m pytest -q")
    assert dict(steps.states())["checks"] == "running"
    steps.observe("$ python -m pytest -q\n1 failed\nExit code: 1")
    check = steps.find("checks")["commands"][0]
    assert check["state"] == "failed"
    steps.finish(ok=False)
    assert dict(steps.states())["checks"] == "failed"


def test_four_dots_swap_positions_and_stop_when_hidden(qtbot):
    dots = FourDots()
    qtbot.addWidget(dots)
    dots.show()
    assert dots.timer.isActive()
    before = list(dots.slots)
    for _ in range(dots.STEP_MS // dots.TICK_MS + 1):
        dots.advance()
    assert sorted(dots.slots) == [0, 1, 2, 3] and dots.slots != before
    dots.hide()
    assert not dots.timer.isActive()


def test_stream_dots_keep_moving_during_checklist_and_partial_reply(qtbot):
    from aedrova.desktop.agent_stream import AgentStream

    feed = AgentStream()
    qtbot.addWidget(feed)
    feed.set_status("Aedrova", "Writing a response…")
    dots = feed.tail.dots
    assert feed.status_row.checklist.current() is not None
    assert dots.timer.isActive()
    qtbot.waitUntil(lambda: dots.elapsed > 0)

    feed.set_reply("Partial answer")
    assert feed.tail.dots is dots and dots.timer.isActive()

    feed.finish_with_result("Complete answer")
    assert feed.tail is None and not dots.timer.isActive()


def test_approval_card_waits_then_reports_one_decision(qtbot):
    card = ApprovalCard("Bash", {"command": "python build.py", "reason": "Needed to build"})
    qtbot.addWidget(card)
    seen = []
    card.decided.connect(seen.append)
    assert seen == []
    card.allow.click()
    card.deny.click()  # a second click cannot change the outcome
    card.resolve(False)
    assert seen == [True] and not card.allow.isVisible()


def test_prompt_card_requires_answers_and_sends_once(qtbot):
    question = {
        "title": "Which database?",
        "fields": [
            {
                "label": "Database",
                "type": "single",
                "options": ["Postgres", "SQLite"],
                "required": True,
            },
            {"label": "Notes", "type": "text", "required": False},
            {
                "label": "Extras",
                "type": "multiple",
                "options": ["Auth", "Billing"],
                "required": False,
            },
        ],
    }
    card = PromptCard(question)
    qtbot.addWidget(card)
    sent = []
    card.submitted.connect(sent.append)
    card.send_button.click()
    assert sent == [] and "required" in card.note.text()
    postgres, sqlite = card.inputs[0][2]
    postgres.click()
    sqlite.click()
    assert sqlite.isChecked() and not postgres.isChecked()
    card.next_button.click()
    assert card.header.text() == "Question 2 of 3"
    card.previous.click()
    assert sqlite.isChecked()
    card.next_button.click()
    card.skip.click()
    assert card.header.text() == "Question 3 of 3"
    card.inputs[2][2][1].click()
    card.send_button.click()
    card.send_button.click()
    assert not sqlite.isEnabled()
    assert sent == [
        [
            {"label": "Database", "answer": "SQLite"},
            {"label": "Notes", "answer": ""},
            {"label": "Extras", "answer": ["Billing"]},
        ]
    ]


def test_stream_shows_checklist_cards_and_keeps_a_summary(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.set_status("Aedrova", "Checking workspace access…")
    feed.set_status("Aedrova", "Finding relevant context")
    assert feed.status_row.checklist.isVisible() or feed.status_row.checklist.steps
    card = feed.add_approval("Write", {"file_path": "hello.py"})
    assert feed.cards() == [card]
    feed.resolve_cards()
    assert card.resolved
    feed.set_status("Aedrova", "Writing a response…")
    feed.finish_with_result("All done.")
    assert feed.reply_row.step_summary is not None
    assert "steps completed" in feed.reply_row.step_summary.title


def test_agent_headings_render_as_quiet_bold_lead_ins(qtbot):
    from aedrova.desktop.conversation import markdown_html

    html = markdown_html("## Changes\n- one\n- two\n\n# Checks\nAll passed.", agent=True)
    assert "<h1" not in html and "<h2" not in html
    assert "Changes" in html and "All passed." in html


def test_every_agent_prompt_asks_for_scannable_replies_without_titles():
    from aedrova.agents.runtime import RESPONSE_STYLE

    assert "Do not use headings or titles" in RESPONSE_STYLE
    assert "complete" in RESPONSE_STYLE and "senior engineer" in RESPONSE_STYLE


def test_context_step_reports_how_much_was_actually_read(qtbot):
    steps = StepChecklist()
    qtbot.addWidget(steps)
    steps.observe("Checking workspace access…")
    steps.observe("Reading #general…")
    steps.observe("Gathered 142 messages for context")
    assert steps.find("context")["label"] == "Read 142 messages"


class FakeReview:
    def __init__(self, count):
        from types import SimpleNamespace

        change = SimpleNamespace(line_counts=lambda: (10, 2), path="a.py")
        self.changes = tuple(change for _ in range(count))
        self.source = "/work/project"


def delivery_fixture(qtbot, review_count=2):
    from types import SimpleNamespace

    from PySide6.QtCore import QObject, Signal

    from aedrova.desktop.agent_components import DeliveryCard

    class Dialog(QObject):
        state = Signal(str, object)

        def __init__(self):
            super().__init__()
            self.review = None
            self.calls = []
            self.scope = SimpleNamespace(text=lambda: "PRIVATE\nRepository: team/app")
            self.studio = SimpleNamespace(
                open_review=lambda: self.calls.append("open"),
                open_review_panel=lambda: self.calls.append("panel"),
            )

        def apply(self, *, confirmed=False):
            self.calls.append(("apply", confirmed))

        def prepare(self):
            self.calls.append("prepare")

        def publish(self, *, confirmed=False):
            self.calls.append(("publish", confirmed))

        def open_project_connection(self):
            self.calls.append("connect")

    dialog = Dialog()
    card = DeliveryCard(dialog)
    qtbot.addWidget(card)
    card.show()
    dialog.review = FakeReview(review_count)
    dialog.state.emit("loaded", dialog.review)
    return dialog, card


def test_delivery_card_applies_only_after_its_own_confirmation(qtbot):
    dialog, card = delivery_fixture(qtbot)
    qtbot.waitUntil(lambda: "+20" in card.headline.text())  # after the count
    assert "2 files changed" in card.headline.text()
    assert card.apply_button.isVisible() and card.pr_button.isVisible()
    card.apply_button.click()
    assert dialog.calls == []  # a single click never changes the project
    assert "/work/project" in card.detail.text() and card.confirm_button.isVisible()
    card.cancel_button.click()
    assert dialog.calls == [] and card.apply_button.isVisible()
    card.apply_button.click()
    card.confirm_button.click()
    assert dialog.calls == [("apply", True)]
    dialog.state.emit("applied", "/recovery")
    assert not card.apply_button.isVisible() and "Applied" in card.headline.text()


def test_delivery_card_review_opens_the_docked_panel(qtbot):
    dialog, card = delivery_fixture(qtbot)
    card.review_button.click()
    assert dialog.calls == ["panel"]


def test_pull_request_needs_a_prepared_scope_then_a_separate_confirmation(qtbot):
    dialog, card = delivery_fixture(qtbot)
    card.pr_button.click()
    assert dialog.calls == ["prepare"]
    dialog.state.emit("prepared", object())
    assert "team/app" in card.detail.text()
    assert dialog.calls == ["prepare"]  # nothing is published yet
    card.confirm_button.click()
    assert dialog.calls == ["prepare", ("publish", True)]
    dialog.state.emit(
        "published", {"message": "Draft PR created", "url": "https://github.com/t/a/pull/1"}
    )
    assert card.link_button.isVisible() and not card.pr_button.isVisible()


def test_pull_request_without_a_repository_offers_to_connect_one(qtbot):
    dialog, card = delivery_fixture(qtbot)
    card.pr_button.click()
    dialog.state.emit("needs_repository", None)
    card.confirm_button.click()
    assert dialog.calls == ["prepare", "connect"]


def test_empty_build_shows_no_delivery_actions(qtbot):
    _, card = delivery_fixture(qtbot, review_count=0)
    assert "no changes" in card.headline.text() and not card.apply_button.isVisible()


def test_message_times_read_like_a_person_wrote_them(qtbot):
    from datetime import datetime

    from aedrova.desktop.conversation import human_time

    now = datetime(2026, 11, 22, 15, 0)
    assert "2026" not in human_time("2026-11-22 05:00", now)
    assert human_time("2026-11-21 05:00", now).startswith("Yesterday ")
    assert human_time("2026-11-19 05:00", now).startswith("Thu ")
    assert human_time("2026-09-27 05:00", now).startswith("Sep 27, ")
    assert human_time("2025-09-27 05:00", now).startswith("Sep 27 2025, ")
    assert human_time("not a time") == "not a time"


def test_the_reply_row_says_what_it_is_built_from_instead_of_repeating_the_status(qtbot):
    steps = StepChecklist()
    qtbot.addWidget(steps)
    steps.observe("Checking workspace access…")
    steps.observe("Gathered 142 messages for context")
    steps.observe("Writing a response…")
    respond = steps.find("respond")
    assert respond["state"] == "running"
    assert respond["label"] == "Replying from 142 messages of context"
    assert "Writing" not in respond["label"]  # the status line above already says it


def test_without_a_count_the_reply_row_is_still_not_a_duplicate(qtbot):
    steps = StepChecklist()
    qtbot.addWidget(steps)
    steps.observe("Writing a response…")
    assert steps.find("respond")["label"] == "Putting the reply together"
    one = StepChecklist()
    qtbot.addWidget(one)
    one.observe("Gathered 1 messages for context")
    one.observe("Writing a response…")
    assert one.find("respond")["label"] == "Replying from 1 message of context"


def test_checklist_updates_rows_in_place_instead_of_rebuilding_them(qtbot):
    from aedrova.desktop.agent_components import StepChecklist

    checklist = StepChecklist()
    qtbot.addWidget(checklist)
    checklist.show()
    checklist.observe("Checking workspace access…")
    first_icon = checklist.rows[0]
    first_label = checklist.parts[("step", "access")]["label"]
    assert first_icon.state == "running"
    checklist.observe("Searching permitted workspace evidence…")
    checklist.observe("Reading #product…")
    checklist.observe("Gathered 12 messages for context")
    checklist.observe("Writing a response…")
    # The same widgets are reused, only their state and text change.
    assert checklist.parts[("step", "access")]["icon"] is first_icon
    assert checklist.parts[("step", "access")]["label"] is first_label
    assert first_icon.state == "done"
    assert checklist.states()[-1] == ("respond", "running")
    assert [i.state for i in checklist.rows].count("running") == 1
    checklist.finish()
    assert all(i.state == "done" for i in checklist.rows)


def test_checklist_drops_rows_for_steps_that_never_applied(qtbot):
    from aedrova.desktop.agent_components import StepChecklist

    checklist = StepChecklist()
    qtbot.addWidget(checklist)
    checklist.observe("Writing a response…")  # skips access and context
    assert [key for key, _ in checklist.states()] == ["respond"]
    assert len(checklist.parts) == 1 and len(checklist.rows) == 1


def test_a_late_access_report_keeps_its_place_and_capital_letter(qtbot):
    from aedrova.desktop.agent_components import StepChecklist

    checklist = StepChecklist()
    qtbot.addWidget(checklist)
    # The window reports "Finding relevant context" before the context gatherer reports access.
    checklist.observe("Finding relevant context…")
    checklist.observe("Checking workspace access…")
    states = checklist.states()
    assert [key for key, _ in states][:2] == ["access", "context"]
    assert dict(states) == {"access": "done", "context": "running", "respond": "pending"}
    parts = [checklist.parts[("step", step["key"])] for step in checklist.steps]
    labels = [part["label"].text() for part in parts]
    assert labels[0] == "Checking workspace access"
    positions = [checklist.column.indexOf(part["layout"]) for part in parts]
    assert positions == sorted(positions)  # the widgets sit in the same order as the steps
    assert all(label[0].isupper() for label in labels)
    checklist.observe("Gathered 12 messages for context")
    checklist.observe("Writing a response…")
    checklist.observe("Checking workspace access…")  # a repeat never reorders or reopens it
    assert [key for key, _ in checklist.states()] == ["access", "context", "respond"]
    assert dict(checklist.states())["access"] == "done"
    assert [i.state for i in checklist.rows].count("running") == 1


def conversation_with_reply(qtbot, tmp_path, text):
    from test_connected import setup

    window, _ = setup(qtbot, tmp_path)
    window.resize(1000, 700)
    window.show()
    window.agent_feed.set_reply(text)
    window.messages.refresh_agent()
    window.messages.set_agent_visible(True)
    window.message_stack.setCurrentIndex(0)
    window.messages.setMinimumHeight(240)  # room for a reply and a card, whatever the layout
    qtbot.wait(300)
    if not window.messages.agent_visible:
        pytest.skip("this setup does not show the live feed in the conversation")
    return window


def bottom_is_reachable(window, card, qtbot):
    window.messages.scrollToBottom()
    viewport = window.messages.viewport()
    qtbot.waitUntil(
        lambda: card.mapTo(viewport, card.rect().bottomLeft()).y() <= viewport.height(),
        timeout=5000,
    )
    bottom = card.mapTo(viewport, card.rect().bottomLeft()).y()
    if bottom > viewport.height():
        feed = window.agent_feed
        bar = window.messages.verticalScrollBar()
        print(
            {
                "card_bottom": bottom,
                "viewport_height": viewport.height(),
                "scroll": bar.value(),
                "maximum": bar.maximum(),
                "feed_height": feed.height(),
                "content_height": feed.widget().height(),
                "measured": feed.content_height(viewport.width()),
                "row_heights": [row.height() for row in feed.rows],
                "following_bottom": window.messages._following_bottom(),
            }
        )
    return bottom <= viewport.height()


def test_a_delivery_card_that_grows_when_its_review_loads_is_never_cut_off(qtbot, tmp_path):
    from types import SimpleNamespace

    from PySide6.QtCore import QObject, Signal

    from aedrova.desktop.agent_components import DeliveryCard

    class Dialog(QObject):
        state = Signal(str, object)

        def __init__(self):
            super().__init__()
            self.review = None
            self.scope = SimpleNamespace(text=lambda: "x")
            self.studio = SimpleNamespace(open_review=lambda: None)

    window = conversation_with_reply(qtbot, tmp_path, "I built the thing and it works. " * 6)
    dialog = Dialog()
    card = DeliveryCard(dialog)  # starts out short, reading the changes
    window.agent_feed.attach_card(card)
    qtbot.wait(400)
    dialog.review = FakeReview(17)
    dialog.state.emit("loaded", dialog.review)  # now it has a detail line and its buttons
    qtbot.wait(2000)
    assert card.review_button.isVisibleTo(card)
    assert bottom_is_reachable(window, card, qtbot)  # the buttons can be scrolled into view


def test_a_branch_card_that_grows_after_a_click_is_never_cut_off(qtbot, tmp_path):
    from types import SimpleNamespace

    from aedrova.desktop.agent_components import BranchCard

    window = conversation_with_reply(qtbot, tmp_path, "Done. " * 20)
    card = BranchCard(
        {
            "branch": "aedrova/x",
            "summary": (3, 10, 2),
            "branch_run": SimpleNamespace(branch="aedrova/x", base_branch="main"),
        }
    )
    window.agent_feed.attach_card(card)
    qtbot.wait(300)
    card.detail.setText("A much longer line of detail that has to wrap over lines. " * 8)
    qtbot.wait(500)
    assert bottom_is_reachable(window, card, qtbot)


def test_a_screenshots_strip_followed_by_a_branch_card_never_hides_the_card(qtbot, tmp_path):
    from types import SimpleNamespace

    from PySide6.QtGui import QImage

    from aedrova.desktop.agent_components import BranchCard, ShotsStrip

    window = conversation_with_reply(qtbot, tmp_path, "Built it. " * 20)
    paths = []
    for index in range(3):
        image = QImage(640, 400, QImage.Format.Format_RGB32)
        image.fill(0xFF2E9E6B)
        path = tmp_path / f"shot{index}.png"
        image.save(str(path))
        paths.append(str(path))
    feed = window.agent_feed
    feed.reply_row.column.addWidget(ShotsStrip(paths))  # exactly how a finished build adds it
    feed.changed.emit()
    card = BranchCard(
        {
            "branch_run": SimpleNamespace(branch="aedrova/x", base_branch="main"),
            "summary": (6, 412, 3),
        }
    )
    feed.attach_card(card)
    qtbot.wait(800)
    assert bottom_is_reachable(window, card, qtbot)


def test_auto_step_tracks_real_selection_in_chat_and_build(qtbot):
    from types import SimpleNamespace

    from aedrova.desktop import model_progress

    for first in ("Checking workspace access", "Opening your project folder"):
        steps = StepChecklist()
        qtbot.addWidget(steps)
        steps.observe(first)
        steps.observe(model_progress.CHOOSING)
        assert steps.current()["label"] == "Choosing the best model"
        access = SimpleNamespace(
            model="actual-id", capabilities={"label": "Claude Haiku 5.5", "auto_only": True}
        )
        result = model_progress.selection_result(("codex", "auto"), access)
        steps.observe(result)
        steps.personalize(["Read the files", "Check the results"])
        steps.observe(result)
        assert steps.states().count(("model", "done")) == 1
        assert steps.find("model")["label"] == "Aedrova Auto chose Claude Haiku 5.5"
        assert steps.states().index(("model", "done")) < steps.steps.index(steps.find("p0"))


def test_auto_fallback_and_manual_selection(qtbot):
    from types import SimpleNamespace

    from aedrova.desktop import model_progress

    access = SimpleNamespace(model="actual-id", capabilities={"fallback_from": "Preferred"})
    assert model_progress.is_auto(None)
    assert model_progress.is_auto(("codex", "auto"))
    assert model_progress.selection_result(None, access) == (
        "Aedrova Auto chose actual-id · Preferred unavailable"
    )
    manual = ("codex", "chosen-id")
    assert not model_progress.is_auto(manual)
    steps = StepChecklist()
    qtbot.addWidget(steps)
    steps.observe(model_progress.selection_result(manual, access))
    assert steps.find("model") is None


def test_pending_steps_and_missing_exit_do_not_become_success(qtbot):
    steps = StepChecklist()
    qtbot.addWidget(steps)
    steps.seed("build")
    steps.personalize(["Add first feature", "Add second feature"])
    steps.observe("Plan ready")
    steps.observe("Running: pytest --version")
    assert steps.current()["key"] == "p0"
    steps.observe("Running: pytest")
    steps.verification("stale")
    steps.finish()
    assert steps.find("p1") is None
    assert steps.find("checks")["state"] == "unverified"
    assert steps.find("checks")["commands"][-1]["state"] == "unverified"
