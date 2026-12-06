"""The Daily update dialog shows and changes only what the server holds."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from PySide6.QtCore import Qt, QTime

from aedrova.agents.managed import ServiceRefused
from aedrova.desktop import bud_monitor_dialog as module
from aedrova.desktop.bud_monitor_dialog import BudMonitorDialog

NOW = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)
GOALS = "Open pull requests, failed deploys and anything blocking the release"


def bud(connections=None):
    return {
        "id": str(uuid4()),
        "name": "Ruby",
        "connections": connections
        if connections is not None
        else [
            {"provider": "github", "resource": "owner/repo", "status": "Connected"},
            {"provider": "notion", "resource": "Roadmap", "status": "Connected"},
        ],
    }


def monitor(**changes):
    value = {
        "id": str(uuid4()),
        "dot": "d",
        "goals": GOALS,
        "sources": [
            {
                "provider": "github",
                "resource": "owner/repo",
                "available": True,
                "reason": None,
                "fix": None,
            }
        ],
        "days": "weekdays",
        "local_time": "17:30",
        "tz": "UTC",
        "enabled": True,
        "next_run": "2026-12-07T09:00:00Z",
        "last_status": "created",
        "last_task_state": "completed",
        "paused_reason": None,
        "owner": "me",
        "mine": True,
        "last_local_date": None,
    }
    value.update(changes)
    return value


class FakeMonitors:
    def __init__(self, items=()):
        self.items = [dict(item) for item in items]
        self.listings, self.created, self.updates, self.runs = 0, [], [], []
        self.fail = {}

    def check(self, name):
        error = self.fail.pop(name, None)
        if error:
            raise error

    def listing(self, workspace, dot):
        self.listings += 1
        self.check("listing")
        return [dict(item) for item in self.items]

    def create(self, workspace, dot, goals, sources, local_time, tz, days):
        self.created.append((workspace, dot, goals, sources, local_time, tz, days))
        self.check("create")
        made = monitor(
            dot=dot,
            goals=goals,
            sources=[{**s, "available": True, "reason": None, "fix": None} for s in sources],
            local_time=local_time,
            tz=tz,
            days=days,
            last_status=None,
            last_task_state=None,
        )
        self.items = [made]
        return dict(made)

    def update(self, monitor_id, **fields):
        self.updates.append((monitor_id, fields))
        self.check("update")
        item = next(item for item in self.items if item["id"] == monitor_id)
        item.update(fields)
        if fields.get("enabled") is True:
            item["paused_reason"] = None
        on = item["enabled"] and not item["paused_reason"]
        item["next_run"] = "2026-12-07T09:00:00Z" if on else None
        return dict(item)

    def run_now(self, monitor_id):
        self.runs.append(monitor_id)
        self.check("run")
        item = next(item for item in self.items if item["id"] == monitor_id)
        return {"monitor": dict(item), "task": {"id": "t", "state": "assigned"}}


class FakeTasks:
    def __init__(self, states):
        self.states, self.gets = list(states), []

    def get(self, task_id):
        self.gets.append(task_id)
        state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if isinstance(state, Exception):
            raise state
        return {"task": {"id": task_id, **state}, "steps": [], "approval": None}


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setattr(module, "local_now", lambda: NOW)
    monkeypatch.setattr(module, "system_timezone", lambda: "UTC")


def opened(qtbot, monitors, tasks=None, the_bud=None):
    dialog = BudMonitorDialog(
        None, the_bud or bud(), "w", monitors, tasks or FakeTasks([{"state": "running"}]),
        interval=20,
    )  # fmt: skip
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: dialog.loaded)
    return dialog


def test_dialog_loads_existing_monitor_into_controls(qtbot):
    saved = monitor(tz="Asia/Tokyo")
    dialog = opened(qtbot, FakeMonitors([saved]))
    assert dialog.monitor["id"] == saved["id"]
    assert dialog.switch.isChecked() and not dialog.details.isHidden()
    assert dialog.goals.toPlainText() == GOALS
    assert dialog.sources[("github", "owner/repo")].isChecked()
    assert not dialog.sources[("notion", "Roadmap")].isChecked()
    assert dialog.sources[("notion", "Roadmap")].isEnabled()
    assert dialog.clock.time() == QTime(17, 30)
    assert dialog.clock.timezone() == "Asia/Tokyo"
    assert dialog.weekdays.isChecked()
    # Another zone than this computer's: say whose time, and the time where it is set.
    assert (
        dialog.next_line.text() == "Next update: tomorrow at 9:00 AM your time · 6:00 PM in Tokyo"
    )
    assert dialog.last_line.text() == "Last update: Posted in #general"
    assert dialog.paused.isHidden()
    assert not dialog.stop_updates.isHidden() and not dialog.run_now.isHidden()
    # The goals field takes focus, not the clock's hour field, which would light a hand.
    assert dialog.focusWidget() is dialog.goals
    assert dialog.goals.textInteractionFlags() & Qt.TextInteractionFlag.TextEditable
    assert dialog.title.textFormat() == Qt.TextFormat.PlainText


def test_save_sends_goals_sources_time_tz_days(qtbot):
    monitors = FakeMonitors()
    the_bud = bud()
    dialog = opened(qtbot, monitors, the_bud=the_bud)
    # Progressive: only the switch shows until it is turned on.
    assert not dialog.switch.isChecked()
    assert dialog.details.isHidden() and dialog.save.isHidden()
    assert dialog.status_block.isHidden()
    dialog.switch.click()
    assert not dialog.details.isHidden() and not dialog.save.isHidden()
    assert dialog.focusWidget() is dialog.goals
    assert dialog.goals.placeholderText()
    dialog.goals.setPlainText("  " + GOALS + "  ")
    dialog.sources[("github", "owner/repo")].click()
    dialog.clock.setTime(QTime(8, 3))
    dialog.clock.setTime(QTime(8, 15))
    dialog.clock.setTimezone("Europe/Paris")
    dialog.weekdays.click()
    assert monitors.created == [] and monitors.updates == []  # nothing saves until Save
    dialog.save.click()
    qtbot.waitUntil(lambda: bool(monitors.created) and not dialog.busy)
    assert monitors.created == [
        (
            "w",
            the_bud["id"],
            GOALS,
            [{"provider": "github", "resource": "owner/repo"}],
            "08:15",
            "Europe/Paris",
            "weekdays",
        )
    ]
    assert dialog.status.text() == "Saved."
    assert dialog.monitor["id"] == monitors.items[0]["id"]
    assert not dialog.stop_updates.isHidden()
    assert dialog.next_line.text() == (
        "Next update: tomorrow at 9:00 AM your time · 10:00 AM in Paris"
    )
    # A later Save edits the same daily update, and leaves on/off alone when unchanged.
    dialog.clock.setTime(QTime(9, 0))
    dialog.weekdays.click()
    dialog.save.click()
    qtbot.waitUntil(lambda: bool(monitors.updates) and not dialog.busy)
    [(monitor_id, fields)] = monitors.updates
    assert monitor_id == dialog.monitor["id"]
    assert fields == {
        "goals": GOALS,
        "sources": [{"provider": "github", "resource": "owner/repo"}],
        "local_time": "09:00",
        "tz": "Europe/Paris",
        "days": "daily",
    }
    # Turning the switch off and saving sends that change.
    dialog.switch.click()
    dialog.save.click()
    qtbot.waitUntil(lambda: len(monitors.updates) == 2 and not dialog.busy)
    assert monitors.updates[1][1]["enabled"] is False


def test_goals_are_required_and_counted_near_the_limit(qtbot):
    monitors = FakeMonitors()
    dialog = opened(qtbot, monitors)
    dialog.switch.click()
    dialog.save.click()
    assert dialog.status.text() == "Tell Ruby what to watch."
    assert monitors.created == []
    assert dialog.counter.isHidden()
    dialog.goals.setPlainText("x" * 420)
    assert not dialog.counter.isHidden() and dialog.counter.text() == "420 / 500"
    dialog.goals.setPlainText("x" * 501)
    assert dialog.counter.text() == "501 / 500"
    assert not dialog.save.isEnabled()
    dialog.goals.setPlainText("x" * 500)
    assert dialog.save.isEnabled()


def test_blocked_source_row_is_disabled_with_reason(qtbot):
    lapsed = {
        "provider": "notion",
        "resource": "Roadmap",
        "available": False,
        "reason": "expired",
        "fix": "Reconnect Notion in this Bud’s apps",
    }
    the_bud = bud(
        [
            {
                "provider": "github",
                "resource": "owner/repo",
                "status": "Connected",
                "actions": "reconnect",
            },
            {"provider": "notion", "resource": "Roadmap", "status": "Connected"},
            {"provider": "figma", "resource": "file", "status": "Error"},
        ]
    )
    dialog = opened(qtbot, FakeMonitors([monitor(sources=[lapsed])]), the_bud=the_bud)
    github = dialog.sources[("github", "owner/repo")]
    assert not github.isEnabled() and not github.isChecked()
    assert dialog.reasons[("github", "owner/repo")].text() == "Reconnect to include it"
    figma = dialog.sources[("figma", "file")]
    assert not figma.isEnabled()
    assert dialog.reasons[("figma", "file")].text() == "Reconnect to include it"
    # A source already in the daily update that lapsed keeps the server's reason and can
    # still be removed; once removed it can't be added back until it is reconnected.
    notion = dialog.sources[("notion", "Roadmap")]
    assert notion.isChecked() and notion.isEnabled()
    assert dialog.reasons[("notion", "Roadmap")].text() == "Reconnect Notion in this Bud’s apps"
    assert dialog.reasons[("notion", "Roadmap")].textFormat() == Qt.TextFormat.PlainText
    notion.click()
    assert not notion.isChecked() and not notion.isEnabled()


def test_no_connected_apps_says_so(qtbot):
    dialog = opened(qtbot, FakeMonitors([monitor(sources=[])]), the_bud=bud([]))
    assert dialog.sources == {}
    assert dialog.no_apps.text() == "Connect an app in Configure to include it."
    assert not dialog.no_apps.isHidden()


def test_paused_monitor_shows_reason_and_turn_back_on(qtbot):
    paused = monitor(
        paused_reason="Ruby can’t post in #general right now.", next_run=None, last_status="paused"
    )
    monitors = FakeMonitors([paused])
    dialog = opened(qtbot, monitors)
    assert not dialog.paused.isHidden()
    assert dialog.paused_line.text() == "Paused: Ruby can’t post in #general right now."
    assert dialog.paused_line.textFormat() == Qt.TextFormat.PlainText
    assert dialog.next_line.isHidden()
    assert dialog.run_now.isHidden()  # the server refuses a paused run
    assert not dialog.switch.isChecked()  # paused looks off until turned back on
    dialog.turn_on.click()
    qtbot.waitUntil(lambda: bool(monitors.updates) and not dialog.busy)
    assert monitors.updates == [(paused["id"], {"enabled": True})]
    assert dialog.paused.isHidden()
    assert dialog.next_line.text() == "Next update: tomorrow at 9:00 AM"
    assert not dialog.run_now.isHidden()


def test_run_now_shows_state_until_done(qtbot):
    saved = monitor(enabled=False, next_run=None)
    monitors = FakeMonitors([saved])
    tasks = FakeTasks([{"state": "running"}, {"state": "running"}, {"state": "completed"}])
    dialog = opened(qtbot, monitors, tasks)
    assert not dialog.run_now.isHidden()  # works while updates are off
    dialog.run_now.click()
    assert dialog.run_now.text() == "Running…" and not dialog.run_now.isEnabled()
    qtbot.waitUntil(lambda: dialog.status.text() == "Posted in #general", timeout=3000)
    assert monitors.runs == [saved["id"]]
    assert tasks.gets[:3] == ["t", "t", "t"]
    assert dialog.run_now.text() == "Run it now" and dialog.run_now.isEnabled()
    assert not dialog.switch.isChecked()  # a test run never turns updates on


def test_run_now_shows_the_plain_reason_when_it_fails(qtbot):
    tasks = FakeTasks([{"state": "failed", "error": "GitHub needs a fresh sign-in."}])
    dialog = opened(qtbot, FakeMonitors([monitor()]), tasks)
    dialog.run_now.click()
    qtbot.waitUntil(lambda: dialog.run_now.text() == "Run it now", timeout=3000)
    assert dialog.status.text() == "GitHub needs a fresh sign-in."


def test_closing_mid_run_stops_following(qtbot):
    tasks = FakeTasks([{"state": "running"}])
    dialog = opened(qtbot, FakeMonitors([monitor()]), tasks)
    dialog.run_now.click()
    qtbot.waitUntil(lambda: len(tasks.gets) >= 1, timeout=3000)
    dialog.reject()
    seen = len(tasks.gets)
    qtbot.wait(200)
    assert len(tasks.gets) <= seen + 1  # at most the request already on its way
    assert not dialog.timer.isActive()


def test_stop_updates_disables(qtbot):
    saved = monitor()
    monitors = FakeMonitors([saved])
    dialog = opened(qtbot, monitors)
    dialog.stop_updates.click()
    qtbot.waitUntil(lambda: bool(monitors.updates) and not dialog.busy)
    assert monitors.updates == [(saved["id"], {"enabled": False})]
    assert not dialog.switch.isChecked()
    assert dialog.next_line.text() == "Updates are off."
    assert dialog.stop_updates.isHidden()
    assert not dialog.details.isHidden()  # still editable, and Save turns it back on
    assert dialog.status.text() == (
        "Daily updates stopped. Turn the switch on and save to start again."
    )


def test_server_error_shown_plainly(qtbot):
    monitors = FakeMonitors()
    dialog = opened(qtbot, monitors)
    dialog.switch.click()
    dialog.goals.setPlainText(GOALS)
    monitors.fail["create"] = ServiceRefused("Choose a valid timezone.", 422)
    dialog.save.click()
    qtbot.waitUntil(lambda: not dialog.busy and bool(monitors.created))
    assert dialog.status.text() == "Choose a valid timezone."
    assert dialog.status.property("role") == "error"
    assert dialog.save.isEnabled() and dialog.monitor is None
    # Anything that isn't a plain service message gets one.
    monitors.fail["create"] = KeyError("monitor")
    dialog.save.click()
    qtbot.waitUntil(lambda: not dialog.busy and len(monitors.created) == 2)
    assert dialog.status.text() == "Couldn’t save the daily update. Try again."


def test_a_gone_monitor_resets_the_form(qtbot):
    monitors = FakeMonitors([monitor()])
    dialog = opened(qtbot, monitors)
    monitors.fail["update"] = ServiceRefused("Not found", 404)
    dialog.stop_updates.click()
    qtbot.waitUntil(lambda: not dialog.busy and bool(monitors.updates))
    assert dialog.status.text() == "This daily update no longer exists."
    assert dialog.monitor is None
    assert not dialog.switch.isChecked() and dialog.details.isHidden()
    assert dialog.goals.toPlainText() == ""
    assert dialog.status_block.isHidden()


def test_a_duplicate_loads_the_existing_one(qtbot):
    monitors = FakeMonitors()
    dialog = opened(qtbot, monitors)
    dialog.switch.click()
    dialog.goals.setPlainText("Something else")
    existing = monitor(goals="Made on another computer")
    monitors.items = [existing]
    monitors.fail["create"] = ServiceRefused(
        "This Bud already has a daily update. Edit it instead.", 409
    )
    dialog.save.click()
    qtbot.waitUntil(lambda: dialog.monitor is not None and not dialog.busy)
    assert dialog.monitor["id"] == existing["id"]
    # The typed text stays; nothing is saved on its own.
    assert dialog.goals.toPlainText() == "Something else"
    assert dialog.status.text() == "Loaded your existing daily update. Your typed text is kept."
    assert monitors.updates == [] and len(monitors.created) == 1
    assert dialog.next_line.text() == "Next update: tomorrow at 9:00 AM"


def test_load_failure_is_plain_and_retried(qtbot):
    monitors = FakeMonitors()
    monitors.fail["listing"] = RuntimeError("Could not reach the Bud connector service.")
    dialog = BudMonitorDialog(None, bud(), "w", monitors, FakeTasks([{}]), interval=20)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.status.text() != "")
    assert dialog.status.text() == "Could not reach the Bud connector service."
    assert not dialog.loaded and not dialog.retry.isHidden()
    assert dialog.switch.isHidden() or not dialog.switch.isEnabled()
    dialog.retry.click()
    qtbot.waitUntil(lambda: dialog.loaded)
    assert dialog.retry.isHidden() and dialog.switch.isEnabled()


@pytest.mark.parametrize(
    ("iso", "text"),
    [
        ("2026-12-06T18:05:00Z", "today at 6:05 PM"),
        ("2026-12-07T09:00:00Z", "tomorrow at 9:00 AM"),
        ("2026-12-09T00:30:00Z", "Wednesday at 12:30 AM"),
        ("2026-12-20T12:00:00Z", "Dec 20 at 12:00 PM"),
    ],
)
def test_when_reads_in_local_time(iso, text):
    assert module.when_text(iso, NOW) == text


def test_entry_hidden_when_tasks_off(qtbot, tmp_path, monkeypatch):
    from test_bud_chat import ready_chat

    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: None)
    _, _, off, _, _ = ready_chat(qtbot, tmp_path / "off")
    qtbot.wait(100)
    assert off.daily_update.isHidden()
    off.reject()

    class On:
        api = object()

        def enabled(self):
            return True

    monitors = FakeMonitors()
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: On())
    monkeypatch.setattr("aedrova.desktop.bud_chat.monitor_client", lambda _tasks: monitors)
    window, _, chat, _, _ = ready_chat(qtbot, tmp_path / "on")
    qtbot.waitUntil(lambda: not chat.daily_update.isHidden())
    assert chat.daily_update.text() == "Daily update"
    chat.daily_update.click()
    qtbot.waitUntil(lambda: chat.monitor_dialog is not None and chat.monitor_dialog.loaded)
    assert chat.monitor_dialog.bud["id"] == chat.bud["id"]
    assert monitors.listings == 1


def test_saving_a_paused_daily_update_keeps_it_paused(qtbot):
    paused = monitor(paused_reason="Ruby can’t post in #general right now.", next_run=None)
    monitors = FakeMonitors([paused])
    dialog = opened(qtbot, monitors)
    dialog.goals.setPlainText("Only failed deploys")
    dialog.save.click()
    qtbot.waitUntil(lambda: bool(monitors.updates) and not dialog.busy)
    [(_, fields)] = monitors.updates
    assert "enabled" not in fields and fields["goals"] == "Only failed deploys"
    assert not dialog.paused.isHidden() and not dialog.switch.isChecked()


@pytest.mark.parametrize(
    ("locale", "text"),
    [
        ("en_US", "Last update: Dec 6, posted in #general"),
        ("en_GB", "Last update: 6 Dec, posted in #general"),
    ],
)
def test_last_update_says_when(locale, text):
    from PySide6.QtCore import QLocale

    shown = module.last_text(monitor(last_local_date="2026-12-06"), QLocale(locale))
    assert shown == text
    assert module.last_text(monitor(), QLocale(locale)) == "Last update: Posted in #general"
    assert module.last_text(monitor(last_status=None)) == "No updates yet."


def test_a_half_typed_time_is_not_saved(qtbot):
    saved = monitor(local_time="11:30")
    monitors = FakeMonitors([saved])
    dialog = opened(qtbot, monitors)
    dialog.clock.hour_field.setText("")
    dialog.save.click()
    assert dialog.status.text() == "Finish the time first."
    assert monitors.updates == []
    # "1" on the way to "11": what is shown is what is sent.
    dialog.clock.hour_field.setFocus()
    dialog.clock.hour_field.selectAll()
    qtbot.keyClicks(dialog.clock.hour_field, "1")
    dialog.save.click()
    qtbot.waitUntil(lambda: bool(monitors.updates) and not dialog.busy)
    assert monitors.updates[0][1]["local_time"] == "01:30"
    assert dialog.clock.hour_field.text() == "1" and dialog.clock.minute_field.text() == "30"


def test_a_teammates_daily_update_is_read_only_and_can_be_stopped(qtbot):
    theirs = monitor(owner="teammate", mine=False, goals="Failing builds <b>now</b>")
    monitors = FakeMonitors([theirs])
    dialog = opened(qtbot, monitors)
    # The caller's own daily update starts empty.
    assert dialog.monitor is None and not dialog.switch.isChecked()
    assert dialog.details.isHidden() and dialog.status_block.isHidden()
    [block] = dialog.teammate_blocks
    assert not dialog.teammates.isHidden()
    assert block.heading.text() == "Set up by a teammate"
    assert block.goals.text() == "Failing builds <b>now</b>"
    assert block.goals.textFormat() == Qt.TextFormat.PlainText
    assert block.next_line.text() == "Next update: tomorrow at 9:00 AM"
    from PySide6.QtWidgets import QCheckBox, QLineEdit, QPlainTextEdit

    assert not block.findChildren(QPlainTextEdit) and not block.findChildren(QLineEdit)
    assert not block.findChildren(QCheckBox)
    block.stop.click()
    qtbot.waitUntil(lambda: bool(monitors.updates) and not dialog.busy)
    assert monitors.updates == [(theirs["id"], {"enabled": False})]
    [block] = dialog.teammate_blocks
    assert block.next_line.text() == "Updates are off." and block.stop.isHidden()
    assert dialog.status.text() == "Stopped your teammate’s daily update."
    assert dialog.monitor is None


def test_the_callers_own_daily_update_is_chosen(qtbot):
    theirs = monitor(owner="teammate", mine=False, goals="Theirs")
    mine = monitor(goals="Mine")
    dialog = opened(qtbot, FakeMonitors([theirs, mine]))
    assert dialog.monitor["id"] == mine["id"]
    assert dialog.goals.toPlainText() == "Mine"
    assert [b.monitor["id"] for b in dialog.teammate_blocks] == [theirs["id"]]
