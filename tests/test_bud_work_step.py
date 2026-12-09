"""The Work step: what a new Bud takes care of, how it asks, and what it keeps an eye on."""

import threading
from uuid import uuid4

import pytest
from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import QLabel, QWidget

from aedrova.agents.managed import ServiceRefused
from aedrova.desktop import bud_work_step as module
from aedrova.desktop.bud_work_step import BudWorkStep, build_work_step
from aedrova.desktop.monitor_form import MonitorForm

WORKSPACE = str(uuid4())
GOALS = "Open pull requests and failed deploys"


def bud(**changes):
    value = {
        "id": str(uuid4()),
        "name": "Ruby",
        "connections": [
            {"provider": "github", "resource": "owner/repo", "status": "Connected"},
            {"provider": "notion", "resource": "Roadmap", "status": "Error"},
        ],
    }
    value.update(changes)
    return value


class FakeProfiles:
    def __init__(self):
        self.saves, self.fail = [], {}
        self.gate = None

    def save(self, workspace, dot, responsibilities, style):
        if self.gate is not None:
            self.gate.wait(2)
        self.saves.append((workspace, dot, responsibilities, style))
        error = self.fail.pop("save", None)
        if error:
            raise error
        profile = {"responsibilities": responsibilities, "style": style}
        return {"profile": profile, "can_edit": True}


class FakeMonitors:
    def __init__(self):
        self.created, self.fail = [], {}

    def create(self, workspace, dot, goals, sources, local_time, tz, days):
        self.created.append((workspace, dot, goals, sources, local_time, tz, days))
        error = self.fail.pop("create", None)
        if error:
            raise error
        return {"id": "m1", "goals": goals, "enabled": True}


@pytest.fixture(autouse=True)
def fixed_zone(monkeypatch):
    monkeypatch.setattr(module, "system_timezone", lambda: "UTC")


def made(qtbot, *, admin=True, the_bud=None, profiles=None, monitors=None):
    step = BudWorkStep(
        the_bud or bud(),
        WORKSPACE,
        profiles or FakeProfiles(),
        monitors or FakeMonitors(),
        admin=admin,
    )
    qtbot.addWidget(step)
    step.resize(460, 900)
    step.show()
    return step


def collect(step):
    finished, skipped = [], []
    step.finished.connect(finished.append)
    step.skipped.connect(lambda: skipped.append(True))
    return finished, skipped


def test_renders_with_the_daily_update_on_by_default(qtbot):
    step = made(qtbot)
    assert step.heading.text() == "What should Ruby take care of?"
    assert not step.responsibilities.isHidden()
    assert step.responsibilities_counter.isHidden()
    assert step.ask_consequential.text() == "Ask me before consequential actions"
    assert step.ask_writes.text() == "Ask me before every change."
    assert step.ask_consequential.isChecked()
    assert step.consequential_note.text() == "Sending, publishing, deleting and money always ask."
    assert step.watch_question.text() == "Anything to keep an eye on?"
    assert step.watch_yes.isChecked() and not step.watch_no.isChecked()
    assert not step.form.isHidden()
    assert step.form.goals.toPlainText() == module.DEFAULT_GOALS
    assert not step.form.clock.face.isVisible()  # compact: no dial, so the screen stays short
    step.watch_no.click()
    assert step.form.isHidden()
    assert step.finish.text() == "Finish"
    assert step.skip.text() == "Skip for now"
    for line in step.findChildren(QLabel):
        assert line.textFormat() == Qt.TextFormat.PlainText


def test_renders_with_the_monitoring_part(qtbot):
    step = made(qtbot)
    step.watch_yes.click()
    assert not step.form.isHidden()
    assert step.form.goals.placeholderText()
    assert set(step.form.sources) == {("github", "owner/repo"), ("notion", "Roadmap")}
    assert not step.form.sources[("notion", "Roadmap")].isEnabled()
    assert step.form.clock.time() == QTime(9, 0)
    assert step.form.clock.timezone() == "UTC"
    assert not step.form.weekdays.isChecked()
    step.watch_no.click()
    assert step.form.isHidden()


def test_plain_text_with_markup_in_the_name(qtbot):
    step = made(qtbot, the_bud=bud(name="<b>Ruby</b>"))
    step.watch_yes.click()
    assert step.heading.text() == "What should <b>Ruby</b> take care of?"
    for line in step.findChildren(QLabel):
        assert line.textFormat() == Qt.TextFormat.PlainText


def test_finish_without_monitoring_sends_only_the_profile(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    the_bud = bud()
    step = made(qtbot, the_bud=the_bud, profiles=profiles, monitors=monitors)
    finished, skipped = collect(step)
    step.responsibilities.setText("  Keep the release on track  ")
    step.ask_writes.click()
    step.watch_no.click()
    step.finish.click()
    qtbot.waitUntil(lambda: bool(finished))
    assert profiles.saves == [(WORKSPACE, the_bud["id"], "Keep the release on track", "ask_writes")]
    assert monitors.created == []
    assert finished == [
        {
            "bud": the_bud["id"],
            "profile": {"responsibilities": "Keep the release on track", "style": "ask_writes"},
            "monitor": None,
        }
    ]
    assert skipped == []


def test_finish_with_monitoring_sends_both(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    the_bud = bud()
    step = made(qtbot, the_bud=the_bud, profiles=profiles, monitors=monitors)
    finished, _ = collect(step)
    step.watch_yes.click()
    step.form.goals.setPlainText("  " + GOALS + "  ")
    step.form.sources[("github", "owner/repo")].click()
    step.form.clock.setTime(QTime(17, 30))
    step.form.weekdays.click()
    step.finish.click()
    qtbot.waitUntil(lambda: bool(finished))
    assert len(profiles.saves) == 1
    assert monitors.created == [
        (
            WORKSPACE,
            the_bud["id"],
            GOALS,
            [{"provider": "github", "resource": "owner/repo"}],
            "17:30",
            "UTC",
            "weekdays",
        )
    ]
    assert finished[0]["monitor"]["id"] == "m1"
    assert finished[0]["profile"]["style"] == "ask_consequential"


def test_monitoring_needs_goals_before_anything_is_sent(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    step = made(qtbot, profiles=profiles, monitors=monitors)
    finished, _ = collect(step)
    step.form.goals.clear()
    step.finish.click()
    qtbot.wait(50)
    assert step.status.text() == "Tell Ruby what to watch."
    assert step.status.property("role") == "error"
    assert profiles.saves == [] and monitors.created == [] and finished == []


def test_skip_sends_nothing(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    step = made(qtbot, profiles=profiles, monitors=monitors)
    finished, skipped = collect(step)
    step.responsibilities.setText("Something")
    step.watch_yes.click()
    step.form.goals.setPlainText(GOALS)
    step.skip.click()
    qtbot.wait(50)
    assert skipped == [True] and finished == []
    assert profiles.saves == [] and monitors.created == []


def test_monitor_failure_keeps_the_profile_and_retries_only_the_monitor(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    monitors.fail["create"] = ServiceRefused("Internal error at line 3", 500)
    step = made(qtbot, profiles=profiles, monitors=monitors)
    finished, _ = collect(step)
    step.watch_yes.click()
    step.form.goals.setPlainText(GOALS)
    step.finish.click()
    qtbot.waitUntil(lambda: not step.busy and bool(monitors.created))
    assert finished == []
    assert step.status.text() == (
        "Ruby’s profile is saved. Couldn’t set up the daily update. Try again."
    )
    assert step.status.property("role") == "error"
    assert "line 3" not in step.status.text()
    assert step.finish.text() == "Try again"
    # The saved part is locked so it isn't sent twice; the failed part can still change.
    assert not step.responsibilities.isEnabled() and not step.ask_writes.isEnabled()
    assert step.form.isEnabled()
    step.finish.click()
    qtbot.waitUntil(lambda: bool(finished))
    assert len(profiles.saves) == 1 and len(monitors.created) == 2
    assert finished[0]["monitor"]["id"] == "m1"
    assert finished[0]["profile"] is not None


def test_profile_failure_keeps_the_monitor_and_retries_only_the_profile(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    profiles.fail["save"] = ServiceRefused("Check the responsibilities and working style.", 422)
    step = made(qtbot, profiles=profiles, monitors=monitors)
    finished, _ = collect(step)
    step.watch_yes.click()
    step.form.goals.setPlainText(GOALS)
    step.finish.click()
    qtbot.waitUntil(lambda: not step.busy and bool(profiles.saves))
    assert step.status.text() == (
        "The daily update is set up. Couldn’t save Ruby’s profile. "
        "Check the responsibilities and working style."
    )
    assert not step.form.isEnabled() and not step.watch_no.isEnabled()
    assert step.responsibilities.isEnabled()
    step.finish.click()
    qtbot.waitUntil(lambda: bool(finished))
    assert len(profiles.saves) == 2 and len(monitors.created) == 1


def test_both_failing_says_so(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    profiles.fail["save"] = RuntimeError("socket closed")
    monitors.fail["create"] = ServiceRefused("Too many requests", 429)
    step = made(qtbot, profiles=profiles, monitors=monitors)
    step.watch_yes.click()
    step.form.goals.setPlainText(GOALS)
    step.finish.click()
    qtbot.waitUntil(lambda: not step.busy and bool(profiles.saves) and bool(monitors.created))
    assert step.status.text() == (
        "Couldn’t save Ruby’s profile or set up the daily update. Try again."
    )
    assert step.finish.text() == "Try again"


def test_skip_after_a_partial_save_reports_what_was_saved(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    monitors.fail["create"] = ServiceRefused("boom", 500)
    step = made(qtbot, profiles=profiles, monitors=monitors)
    finished, skipped = collect(step)
    step.watch_yes.click()
    step.form.goals.setPlainText(GOALS)
    step.finish.click()
    qtbot.waitUntil(lambda: not step.busy and bool(monitors.created))
    step.skip.click()
    assert skipped == []
    assert finished[0]["profile"] is not None and finished[0]["monitor"] is None


def test_non_admin_sees_no_profile_fields(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    step = made(qtbot, admin=False, profiles=profiles, monitors=monitors)
    finished, _ = collect(step)
    for widget in (
        step.heading,
        step.responsibilities,
        step.style_heading,
        step.ask_consequential,
        step.ask_writes,
        step.consequential_note,
    ):
        assert widget.isHidden()
    assert not step.watch_question.isHidden()
    step.watch_yes.click()
    step.form.goals.setPlainText(GOALS)
    step.finish.click()
    qtbot.waitUntil(lambda: bool(finished))
    assert profiles.saves == [] and len(monitors.created) == 1
    assert finished[0]["profile"] is None


def test_non_admin_finishing_with_the_default_sends_the_daily_update(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    step = made(qtbot, admin=False, profiles=profiles, monitors=monitors)
    finished, _ = collect(step)
    step.finish.click()
    qtbot.waitUntil(lambda: bool(finished))
    assert profiles.saves == []
    assert [call[2] for call in monitors.created] == [module.DEFAULT_GOALS]


def test_non_admin_finishing_without_monitoring_sends_nothing(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    step = made(qtbot, admin=False, profiles=profiles, monitors=monitors)
    finished, _ = collect(step)
    step.watch_no.click()
    step.finish.click()
    qtbot.waitUntil(lambda: bool(finished))
    assert profiles.saves == [] and monitors.created == []


def test_a_403_on_the_profile_hides_it_and_says_why(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    profiles.fail["save"] = ServiceRefused("Aedrova could not authorize this workspace", 403)
    step = made(qtbot, profiles=profiles, monitors=monitors)
    finished, _ = collect(step)
    step.watch_yes.click()
    step.form.goals.setPlainText(GOALS)
    step.finish.click()
    qtbot.waitUntil(lambda: not step.busy and bool(profiles.saves))
    assert step.status.text() == (
        "The daily update is set up. Only workspace owners and admins can change Ruby’s profile."
    )
    assert step.responsibilities.isHidden() and step.ask_writes.isHidden()
    assert step.finish.text() == "Finish"
    step.finish.click()
    qtbot.waitUntil(lambda: bool(finished))
    assert len(profiles.saves) == 1 and len(monitors.created) == 1
    assert finished[0]["profile"] is None and finished[0]["monitor"]["id"] == "m1"


def test_double_click_sends_once(qtbot):
    profiles = FakeProfiles()
    profiles.gate = threading.Event()
    step = made(qtbot, profiles=profiles)
    finished, _ = collect(step)
    step.finish.click()
    step.finish.click()
    assert not step.finish.isEnabled() and not step.skip.isEnabled()
    assert step.status.text() == "Saving…"
    assert step.status.property("role") == "muted"
    profiles.gate.set()
    qtbot.waitUntil(lambda: bool(finished))
    assert len(profiles.saves) == 1 and len(finished) == 1


def test_closing_first_stops_delivery(qtbot):
    profiles = FakeProfiles()
    profiles.gate = threading.Event()
    step = made(qtbot, profiles=profiles)
    finished, _ = collect(step)
    step.finish.click()
    step.close()
    profiles.gate.set()
    qtbot.waitUntil(lambda: bool(profiles.saves))
    qtbot.wait(100)
    assert step.closed and finished == []


def test_deleting_first_is_safe(qtbot):
    profiles = FakeProfiles()
    profiles.gate = threading.Event()
    parent = QWidget()
    qtbot.addWidget(parent)
    step = BudWorkStep(bud(), WORKSPACE, profiles, FakeMonitors(), admin=True, parent=parent)
    step.finish.click()
    parent.deleteLater()
    qtbot.wait(50)
    profiles.gate.set()
    qtbot.waitUntil(lambda: bool(profiles.saves))
    qtbot.wait(100)  # no RuntimeError from a deleted widget


def test_build_work_step_is_the_onboarding_hook(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    profiles, monitors = FakeProfiles(), FakeMonitors()
    the_bud = bud()
    results = []
    clients = {"workspace": WORKSPACE, "profiles": profiles, "monitors": monitors, "admin": True}
    step = build_work_step(parent, the_bud, clients, results.append)
    assert isinstance(step, BudWorkStep) and step.parent() is parent
    step.finish.click()
    qtbot.waitUntil(lambda: bool(results))
    assert results[0]["bud"] == the_bud["id"]
    other = build_work_step(parent, the_bud, clients, results.append)
    other.skip.click()
    assert results[-1] is None


def test_admin_defaults_to_hidden_profile_when_not_given(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    clients = {"workspace": WORKSPACE, "profiles": FakeProfiles(), "monitors": FakeMonitors()}
    step = build_work_step(parent, bud(), clients, lambda _result: None)
    assert step.responsibilities.isHidden()


def test_monitor_form_stacks_for_narrow_screens(qtbot):
    form = MonitorForm("Ruby", stacked=True)
    qtbot.addWidget(form)
    form.build_sources(bud()["connections"], [])
    form.goals.setPlainText("  " + GOALS + " ")
    form.clock.setTime(QTime(8, 15))
    form.clock.setTimezone("Europe/Paris")
    assert form.fields() == {
        "goals": GOALS,
        "sources": [],
        "local_time": "08:15",
        "tz": "Europe/Paris",
        "days": "daily",
    }
    assert form.time_finished()


def test_an_existing_daily_update_counts_as_set_up(qtbot):
    profiles, monitors = FakeProfiles(), FakeMonitors()
    profiles.fail["save"] = ServiceRefused("boom", 500)
    monitors.fail["create"] = ServiceRefused("This Bud already has your daily update.", 409)
    step = made(qtbot, profiles=profiles, monitors=monitors)
    finished, _ = collect(step)
    step.watch_yes.click()
    step.form.goals.setPlainText(GOALS)
    step.finish.click()
    qtbot.waitUntil(lambda: not step.busy and bool(monitors.created))
    assert step.status.text() == (
        "The daily update is already set up. Couldn’t save Ruby’s profile. Try again."
    )
    assert not step.form.isEnabled() and not step.watch_yes.isEnabled()
    step.finish.click()
    qtbot.waitUntil(lambda: bool(finished))
    # The daily update is never sent again; it is reported as set up, without its details.
    assert len(monitors.created) == 1 and len(profiles.saves) == 2
    assert finished[0]["monitor"] == {"existing": True}


def test_an_existing_daily_update_alone_finishes(qtbot):
    monitors = FakeMonitors()
    monitors.fail["create"] = ServiceRefused("Already set up.", 409)
    step = made(qtbot, admin=False, monitors=monitors)
    finished, _ = collect(step)
    step.watch_yes.click()
    step.form.goals.setPlainText(GOALS)
    step.finish.click()
    qtbot.waitUntil(lambda: bool(finished))
    assert finished[0]["monitor"] == {"existing": True}


def test_long_responsibilities_show_a_quiet_counter(qtbot):
    profiles = FakeProfiles()
    step = made(qtbot, profiles=profiles)
    step.responsibilities.setText("x" * 499)
    assert step.responsibilities_counter.isHidden()
    step.responsibilities.setText("x" * 500)
    assert not step.responsibilities_counter.isHidden()
    assert step.responsibilities_counter.text() == "500 / 600"
    assert step.responsibilities_counter.property("role") == "muted"
    step.responsibilities.setText("x" * 650)  # a long paste is kept, not cut
    assert step.responsibilities.text() == "x" * 650
    assert step.responsibilities_counter.property("role") == "error"
    assert not step.finish.isEnabled()
    step.responsibilities.setText("x" * 600)
    assert step.finish.isEnabled()
    step.responsibilities.setText("  " + "x" * 600 + "  ")  # spaces at the ends are not counted
    assert step.responsibilities_counter.text() == "600 / 600"
    assert step.responsibilities_counter.property("role") == "muted"
    assert step.finish.isEnabled()


def test_buttons_and_status_line_up_with_the_fields(qtbot):
    step = made(qtbot)
    assert step.actions.contentsMargins().right() == 16
    assert step.status.contentsMargins().right() == 16
