"""The Bud profile shows what the server holds and saves only through one PUT."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from aedrova.agents.managed import ServiceRefused
from aedrova.desktop import bud_monitor_dialog as monitor_module
from aedrova.desktop import bud_profile_dialog as module
from aedrova.desktop.bud_profile_dialog import BudProfileDialog

NOW = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)
WORKSPACE = str(uuid4())


def bud(**changes):
    value = {
        "id": str(uuid4()),
        "name": "Ruby",
        "role": "Builder · Keeps the release on track",
        "connections": [
            {"provider": "github", "resource": "aedrova/desktop", "status": "Connected"},
            {"provider": "notion", "resource": "Roadmap", "status": "Error"},
            {
                "provider": "figma",
                "resource": "Design system",
                "status": "Connected",
                "actions": "reconnect",
            },
            {"provider": "stripe", "resource": "", "status": "Revoked"},
        ],
    }
    value.update(changes)
    return value


class FakeProfiles:
    def __init__(self, *, can_edit=True, responsibilities="Watch the release.", style=None):
        self.profile = {
            "workspace": WORKSPACE,
            "dot": "d",
            "responsibilities": responsibilities,
            "style": style or "ask_consequential",
        }
        self.can_edit = can_edit
        self.gets, self.saves, self.activities = 0, [], 0
        self.fail = {}
        self.items = [
            {"id": str(i), "summary": f"Entry {i}", "created": 1796565600}  # epoch seconds
            for i in range(10)
        ]

    def check(self, name):
        error = self.fail.pop(name, None)
        if error:
            raise error

    def get(self, workspace, dot):
        self.gets += 1
        self.check("get")
        return {"profile": dict(self.profile), "can_edit": self.can_edit}

    def save(self, workspace, dot, responsibilities, style):
        self.saves.append((workspace, dot, responsibilities, style))
        self.check("save")
        self.profile.update(responsibilities=responsibilities, style=style)
        return {"profile": dict(self.profile), "can_edit": self.can_edit}

    def activity(self, workspace, dot):
        self.activities += 1
        self.check("activity")
        return [dict(item) for item in self.items]


class FakeTasks:
    def __init__(self, items=None):
        self.items = (
            items
            if items is not None
            else [{"id": str(i), "title": f"Task {i}", "state": "running"} for i in range(7)]
            + [{"id": "done", "title": "Finished task", "state": "completed"}]
        )

    def listing(self, workspace, dot):
        return [dict(item) for item in self.items]

    def get(self, task_id):
        return {"task": {"id": task_id, "state": "running"}}


class FakeMonitors:
    def __init__(self, items=()):
        self.items = [dict(item) for item in items]
        self.listings = 0

    def listing(self, workspace, dot):
        self.listings += 1
        return [dict(item) for item in self.items]


def monitor(**changes):
    value = {
        "id": str(uuid4()),
        "goals": "Open pull requests",
        "sources": [],
        "days": "weekdays",
        "local_time": "09:00",
        "tz": "UTC",
        "enabled": True,
        "next_run": "2026-12-07T09:00:00Z",
        "last_status": None,
        "last_task_state": None,
        "paused_reason": None,
        "mine": True,
    }
    value.update(changes)
    return value


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setattr(module, "local_now", lambda: NOW)
    monkeypatch.setattr(monitor_module, "local_now", lambda: NOW)
    monkeypatch.setattr(monitor_module, "system_timezone", lambda: "UTC")


def opened(qtbot, profiles=None, tasks=None, monitors=None, the_bud=None):
    dialog = BudProfileDialog(
        None,
        the_bud or bud(),
        WORKSPACE,
        profiles or FakeProfiles(),
        tasks or FakeTasks(),
        monitors or FakeMonitors([monitor()]),
    )
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: dialog.loaded and not dialog.pending)
    return dialog


def texts(lines):
    return [line.text() for line in lines]


def test_loads_and_shows_each_section(qtbot):
    dialog = opened(qtbot)
    assert dialog.windowTitle() == "Aedrova · Ruby"
    assert dialog.name_line.text() == "Ruby"
    assert dialog.role_line.text() == "Navigator"
    assert dialog.description.text() == "Keeps the release on track"
    assert dialog.responsibilities.toPlainText() == "Watch the release."
    assert not dialog.responsibilities.isReadOnly()
    assert dialog.ask_consequential.isChecked() and not dialog.ask_writes.isChecked()
    assert dialog.ask_consequential.text() == "Ask me before consequential actions"
    assert dialog.ask_writes.text() == "Ask me before every change."
    assert dialog.consequential_note.text() == "Sending, publishing, deleting and money always ask."
    assert texts(dialog.app_lines) == [
        "GitHub · aedrova/desktop",
        "Notion · Roadmap",
        "Reconnect Notion in Configure",
        "Figma · Design system",
        "Reconnect to allow actions",
    ]
    assert dialog.daily_line.text() == "Next update: tomorrow at 9:00 AM"
    assert dialog.daily_button.text() == "Daily update"
    assert texts(dialog.task_lines) == [f"Task {i} · Working on it" for i in range(5)]
    assert len(dialog.activity_lines) == 8
    assert dialog.activity_lines[0].text() == "Entry 0 · Today at 2:00 PM"
    assert not dialog.save.isHidden()
    assert dialog.status.text() == ""


def test_when_done_reads_epoch_seconds_and_iso_text():
    assert module.when_done(1796565600, NOW) == "Today at 2:00 PM"
    assert module.when_done(1796565600.5, NOW) == "Today at 2:00 PM"
    assert module.when_done("2026-12-05T14:00:00Z", NOW) == "Yesterday at 2:00 PM"
    assert module.when_done("soon", NOW) == ""
    assert module.when_done(True, NOW) == ""
    assert module.when_done(10**20, NOW) == ""


def test_every_label_is_plain_text(qtbot):
    the_bud = bud(name="<b>Ruby</b>", role="Builder · <i>bold</i>")
    profiles = FakeProfiles()
    profiles.items = [{"id": "x", "summary": "<a href='x'>link</a>", "created": None}]
    tasks = FakeTasks([{"id": "t", "title": "<script>", "state": "blocked", "error": "<b>no</b>"}])
    dialog = opened(qtbot, profiles, tasks, the_bud=the_bud)
    for line in dialog.findChildren(QLabel):
        assert line.textFormat() == Qt.TextFormat.PlainText
    assert texts(dialog.task_lines) == ["<script> · Blocked: <b>no</b>"]
    assert texts(dialog.activity_lines) == ["<a href='x'>link</a>"]


def test_empty_sections_say_so_plainly(qtbot):
    profiles = FakeProfiles(responsibilities="")
    profiles.items = []
    dialog = opened(
        qtbot, profiles, FakeTasks([]), FakeMonitors(), the_bud=bud(connections=[], role="")
    )
    assert dialog.role_line.text() == "" and dialog.role_line.isHidden()
    assert dialog.description.isHidden()
    assert texts(dialog.app_lines) == ["No apps connected yet."]
    assert dialog.daily_line.text() == "No daily update yet."
    assert texts(dialog.task_lines) == ["Nothing in progress."]
    assert texts(dialog.activity_lines) == ["No activity yet."]


def test_non_admin_sees_read_only(qtbot):
    profiles = FakeProfiles(can_edit=False, style="ask_writes")
    dialog = opened(qtbot, profiles)
    assert dialog.save.isHidden()
    assert dialog.responsibilities.isHidden()
    assert dialog.responsibilities_text.text() == "Watch the release."
    assert dialog.ask_consequential.isHidden() and dialog.ask_writes.isHidden()
    assert dialog.style_text.text() == "Ask me before every change."
    assert dialog.edit_note.text() == "Only workspace owners and admins can change this."
    dialog.save_changes()
    assert profiles.saves == []


def test_save_sends_one_put_with_style_and_text(qtbot):
    profiles = FakeProfiles()
    dialog = opened(qtbot, profiles)
    dialog.responsibilities.setPlainText("  Review every pull request.  ")
    dialog.ask_writes.setChecked(True)
    dialog.save.click()
    dialog.save.click()  # a second click while saving sends nothing more
    qtbot.waitUntil(lambda: dialog.status.text() == "Saved.")
    assert profiles.saves == [
        (WORKSPACE, dialog.bud["id"], "Review every pull request.", "ask_writes")
    ]
    assert dialog.responsibilities.toPlainText() == "Review every pull request."
    assert dialog.ask_writes.isChecked()


def test_too_long_responsibilities_cannot_be_saved(qtbot):
    profiles = FakeProfiles()
    dialog = opened(qtbot, profiles)
    dialog.responsibilities.setPlainText("x" * 601)
    assert not dialog.save.isEnabled()
    assert dialog.status.text() == "Keep responsibilities under 600 characters."
    dialog.save_changes()
    assert profiles.saves == []
    dialog.responsibilities.setPlainText("x" * 600)
    assert dialog.save.isEnabled() and dialog.status.text() == ""


def test_a_403_on_save_is_plain_and_turns_read_only(qtbot):
    profiles = FakeProfiles()
    profiles.fail["save"] = ServiceRefused("Aedrova could not authorize this workspace", 403)
    dialog = opened(qtbot, profiles)
    dialog.responsibilities.setPlainText("New text")
    dialog.save.click()
    qtbot.waitUntil(lambda: dialog.status.text() != "")
    assert dialog.status.text() == "Only workspace owners and admins can change this profile."
    assert dialog.status.property("role") == "error"
    assert dialog.save.isHidden()
    # What the person typed is kept, read-only, not replaced by the server's copy.
    assert dialog.responsibilities.toPlainText() == "New text"
    assert dialog.responsibilities_text.text() == "New text"
    assert dialog.responsibilities.isHidden() and not dialog.responsibilities_text.isHidden()
    assert profiles.profile["responsibilities"] == "Watch the release."


def test_a_422_on_save_shows_the_service_sentence(qtbot):
    profiles = FakeProfiles()
    profiles.fail["save"] = ServiceRefused("Check the responsibilities and working style.", 422)
    dialog = opened(qtbot, profiles)
    dialog.save.click()
    qtbot.waitUntil(lambda: dialog.status.text() != "")
    assert dialog.status.text() == "Check the responsibilities and working style."
    assert not dialog.save.isHidden() and dialog.save.isEnabled()


def test_a_404_is_shown_plainly(qtbot):
    profiles = FakeProfiles()
    profiles.fail["get"] = ServiceRefused("Aedrova could not authorize this workspace", 404)
    dialog = BudProfileDialog(
        None, bud(), WORKSPACE, profiles, FakeTasks(), FakeMonitors()
    )  # fmt: skip
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.status.text() != "")
    assert dialog.status.text() == module.UNAVAILABLE
    assert dialog.save.isHidden() and not dialog.retry.isHidden()
    dialog.retry.click()
    qtbot.waitUntil(lambda: dialog.loaded)
    assert dialog.retry.isHidden() and dialog.status.text() == ""
    assert dialog.responsibilities.toPlainText() == "Watch the release."


def test_a_404_on_save_is_shown_plainly(qtbot):
    profiles = FakeProfiles()
    profiles.fail["save"] = ServiceRefused("Not found", 404)
    dialog = opened(qtbot, profiles)
    dialog.save.click()
    qtbot.waitUntil(lambda: dialog.status.text() != "")
    assert dialog.status.text() == module.UNAVAILABLE


def test_a_section_that_fails_says_so_without_raw_errors(qtbot):
    profiles = FakeProfiles()
    profiles.fail["activity"] = RuntimeError("Traceback: boom")

    class Broken(FakeTasks):
        def listing(self, workspace, dot):
            raise RuntimeError("socket closed")

    dialog = opened(qtbot, profiles, Broken())
    assert texts(dialog.task_lines) == ["Couldn’t load the work in progress."]
    assert texts(dialog.activity_lines) == ["Couldn’t load recent activity."]
    assert dialog.responsibilities.toPlainText() == "Watch the release."


def test_daily_update_button_opens_that_dialog(qtbot):
    monitors = FakeMonitors([monitor()])
    dialog = opened(qtbot, monitors=monitors)
    dialog.daily_button.click()
    qtbot.waitUntil(lambda: dialog.monitor_dialog is not None and dialog.monitor_dialog.loaded)
    assert dialog.monitor_dialog.bud["id"] == dialog.bud["id"]
    assert dialog.monitor_dialog.monitors is monitors
    first = dialog.monitor_dialog
    dialog.daily_button.click()
    assert dialog.monitor_dialog is first
    monitors.items = [monitor(enabled=False, next_run=None)]
    first.reject()
    qtbot.waitUntil(lambda: dialog.daily_line.text() == "Updates are off.")


def test_paused_daily_update_reads_plainly(qtbot):
    dialog = opened(
        qtbot, monitors=FakeMonitors([monitor(paused_reason="GitHub was disconnected")])
    )
    assert dialog.daily_line.text() == "Paused: GitHub was disconnected"


def test_closing_stops_delivery(qtbot):
    profiles = FakeProfiles()
    dialog = BudProfileDialog(None, bud(), WORKSPACE, profiles, FakeTasks(), FakeMonitors())
    qtbot.addWidget(dialog)
    dialog.reject()
    qtbot.wait(100)
    assert dialog.closed and not dialog.loaded


def test_header_action_hidden_when_tasks_off(qtbot, tmp_path, monkeypatch):
    from test_bud_chat import ready_chat

    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: None)
    _, _, off, _, _ = ready_chat(qtbot, tmp_path / "off")
    qtbot.wait(100)
    assert off.profile_action.isHidden()
    off.reject()

    class On:
        api = object()

        def enabled(self):
            return True

        def listing(self, workspace, dot):
            return []

    profiles = FakeProfiles()
    monkeypatch.setattr("aedrova.desktop.bud_chat.task_client", lambda _service: On())
    monkeypatch.setattr("aedrova.desktop.bud_chat.profile_client", lambda _tasks: profiles)
    monkeypatch.setattr("aedrova.desktop.bud_chat.monitor_client", lambda _tasks: FakeMonitors())
    _, _, chat, _, _ = ready_chat(qtbot, tmp_path / "on")
    qtbot.waitUntil(lambda: not chat.profile_action.isHidden())
    assert chat.profile_action.text() == "Profile"
    chat.profile_action.click()
    qtbot.waitUntil(lambda: chat.profile_dialog is not None and chat.profile_dialog.loaded)
    assert chat.profile_dialog.bud["id"] == chat.bud["id"]
    assert profiles.gets == 1
    chat.reject()
    assert chat.profile_dialog.closed


def test_unavailable_copy_names_the_likely_cause():
    assert module.UNAVAILABLE == (
        "This Bud’s profile isn’t available. It may have been removed from the workspace."
    )


@pytest.mark.parametrize(
    "error",
    [
        ServiceRefused("Aedrova could not authorize this workspace’s included AI.", 500),
        ServiceRefused("Internal Server Error", 502),
        ServiceRefused("Too many requests. Try again later.", 429),
        RuntimeError("Traceback (most recent call last): KeyError"),
    ],
)
def test_server_failures_read_as_the_calm_fallback(qtbot, error):
    profiles = FakeProfiles()
    profiles.fail["save"] = error
    dialog = opened(qtbot, profiles)
    dialog.save.click()
    qtbot.waitUntil(lambda: dialog.status.text() != "")
    assert dialog.status.text() == "Couldn’t save the profile. Try again."


def test_a_500_on_load_reads_as_the_calm_fallback(qtbot):
    profiles = FakeProfiles()
    profiles.fail["get"] = ServiceRefused("Aedrova could not authorize this workspace", 500)
    dialog = BudProfileDialog(None, bud(), WORKSPACE, profiles, FakeTasks(), FakeMonitors())
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.status.text() != "")
    assert dialog.status.text() == "Couldn’t load this profile. Try again."
    assert not dialog.retry.isHidden()


def test_an_unreachable_service_keeps_its_calm_sentence(qtbot):
    profiles = FakeProfiles()
    text = (
        "Could not reach the Bud connector service. It may be waking up. "
        "Check your connection and retry. Your chats still work."
    )
    profiles.fail["save"] = RuntimeError(text)
    dialog = opened(qtbot, profiles)
    dialog.save.click()
    qtbot.waitUntil(lambda: dialog.status.text() != "")
    assert dialog.status.text() == text


def test_default_size_fits_the_sections(qtbot):
    dialog = BudProfileDialog(None, bud(), WORKSPACE, FakeProfiles(), FakeTasks(), FakeMonitors())
    qtbot.addWidget(dialog)
    assert (dialog.width(), dialog.height()) == (560, 820)
    assert dialog.sections.contentsMargins().right() == 16
