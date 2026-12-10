"""Notification controller, center, settings page and real event sources, offscreen."""

import wave
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from test_connected import setup

from aedrova.desktop import notification_events, notify_native
from aedrova.desktop.notification_center import NotificationCenter, group_feed
from aedrova.desktop.notifications import controller, emit, from_server
from aedrova.notifications.model import Destination, Notification


class FakeBackend(notify_native.Backend):
    name = "fake"
    native = True

    def __init__(self, state=notify_native.AUTHORIZED, plays_sound=False):
        super().__init__()
        self.state = state
        self.plays_sound = plays_sound
        self.shown = []
        self.withdrawn = []
        self.requested = 0

    def request_permission(self):
        self.requested += 1

    def show(self, key, title, body, *, group, sound=None, actions=True):
        self.shown.append((key, title, body, group, sound))
        return True

    def withdraw(self, group):
        self.withdrawn.append(group)


@pytest.fixture
def app_in_background(monkeypatch):
    monkeypatch.setattr(
        QApplication,
        "applicationState",
        staticmethod(lambda: Qt.ApplicationState.ApplicationInactive),
    )


@pytest.fixture
def ready(qtbot, tmp_path, app_in_background):
    window, service = setup(qtbot, tmp_path)
    target = controller(window)
    backend = FakeBackend()
    target.use_backend(backend)
    played = []
    target.sound_player.play = lambda path, volume: played.append((path, volume)) or True
    target.flush_timer.stop()
    target.poll_timer.stop()
    return window, service, target, backend, played


def mention(window, key="m1", channel="c2", **values):
    return emit(
        window,
        "people.mention",
        key=key,
        title="Maya mentioned you",
        body="Can you review this?",
        source="Maya",
        workspace_id="w",
        destination=Destination(workspace_id="w", channel_id=channel),
        **values,
    )


def test_an_event_reaches_the_banner_the_center_and_the_bell(ready):
    window, _, target, backend, played = ready
    decision = mention(window)
    assert decision.desktop and decision.record
    [(key, title, body, group, sound)] = backend.shown
    assert (key, title, body) == ("m1", "Maya mentioned you", "Can you review this?")
    assert played and played[0][0].name == "mention.wav"
    assert target.unread() == 1
    assert window.notification_bell.count == 1
    assert "1 unread" in window.notification_bell.accessibleName()
    # The same event again, from any path, changes nothing.
    assert mention(window).reason == "duplicate"
    assert len(backend.shown) == 1


def test_native_sound_is_left_to_the_system_when_it_plays_one(ready):
    window, _, target, backend, played = ready
    backend.plays_sound = True
    mention(window)
    assert backend.shown[0][4].name == "mention.wav"
    assert played == []


def test_preview_privacy_applies_to_banners_only(ready):
    window, _, target, backend, _ = ready
    target.settings.preview = "hidden"
    mention(window)
    assert backend.shown[0][1:3] == ("Aedrova", "New activity")
    assert target.feed()[0].body == "Can you review this?"


def test_first_banner_asks_for_permission_in_context(ready):
    window, _, target, backend, played = ready
    backend.state = notify_native.NOT_DETERMINED
    decision = mention(window)
    assert decision.desktop and backend.requested == 1 and backend.shown == []
    assert played  # the sound still tells the person something happened
    assert target.unread() == 1


def test_denied_permission_keeps_the_center_working(ready):
    window, _, target, backend, _ = ready
    backend.state = notify_native.DENIED
    mention(window)
    assert backend.shown == [] and target.unread() == 1


def test_center_groups_filters_reads_and_dismisses(ready, qtbot):
    window, _, target, backend, _ = ready
    for index in range(3):
        mention(window, key=f"m{index}")
    emit(
        window,
        "ai.build_done",
        key="b1",
        title="Agent finished the build",
        workspace_id="w",
        destination=Destination(workspace_id="w", channel_id="c"),
    )
    center = NotificationCenter(window, target)
    qtbot.addWidget(center)
    entries = center.entries()
    assert [len(e.items) for e in entries] == [1, 3]
    assert entries[1].title == "3 mentions"
    center.set_category("ai")
    assert [e.latest.key for e in center.entries()] == ["b1"]
    center.set_category(None)
    target.mark_read(entries[1].keys)
    assert target.unread() == 1
    center.read_all()
    assert target.unread() == 0 and window.notification_bell.count == 0
    target.dismiss(["b1"])
    assert [n.key for n in target.feed()] == ["m2", "m1", "m0"]
    assert backend.withdrawn


def test_old_items_in_one_place_stay_separate():
    start = datetime(2026, 12, 9, 12, tzinfo=UTC)

    def item(key, minutes):
        return Notification(
            key=key,
            type="people.mention",
            title="t",
            workspace_id="w",
            destination=Destination(channel_id="c"),
            created_at=start - timedelta(minutes=minutes),
        )

    entries = group_feed([item("a", 0), item("b", 10), item("c", 90)])
    assert [e.keys for e in entries] == [["a", "b"], ["c"]]


def test_clicking_a_banner_opens_its_place_and_marks_it_read(ready, monkeypatch):
    window, _, target, backend, _ = ready
    opened = []
    monkeypatch.setattr(window, "switch_channel", lambda channel: opened.append(channel))
    monkeypatch.setattr(window, "open_thread", lambda thread: opened.append(thread))
    emit(
        window,
        "people.message",
        key="r1",
        title="Maya replied in a thread",
        workspace_id="w",
        destination=Destination(workspace_id="w", channel_id="c2", thread_id="t1"),
    )
    target.activate("r1", "open")
    assert opened == ["c2", "t1"]
    assert target.unread() == 0
    assert target.store.outbox[-1] == {"action": "read", "keys": ["r1"]}


def test_mark_as_read_action_does_not_navigate(ready, monkeypatch):
    window, _, target, backend, _ = ready
    opened = []
    monkeypatch.setattr(window, "switch_channel", lambda channel: opened.append(channel))
    mention(window)
    target.activate("m1", "read")
    assert opened == [] and target.unread() == 0


def test_only_workspaces_the_person_can_see(ready):
    window, _, target, backend, _ = ready
    decision = emit(window, "ai.build_done", key="x", title="Done", workspace_id="elsewhere")
    assert decision.reason == "no_access" and target.feed() == []


def test_server_feed_is_merged_once_and_other_devices_stay_quiet(ready, qtbot):
    window, service, target, backend, _ = ready
    now = datetime.now(UTC).isoformat()
    rows = [
        {
            "id": "chat:7",
            "key": "chat:7",
            "chat_kind": "mention",
            "title": "Maya mentioned you",
            "body": "Hi @You",
            "source": "Maya",
            "actor_id": "maya",
            "workspace_id": "w",
            "destination": {"workspace_id": "w", "channel_id": "c2"},
            "priority": "important",
            "created_at": now,
            "read": False,
            "dismissed": False,
        },
        {
            "id": 9,
            "key": "build:other-device:1:done",
            "type": "ai.build_done",
            "title": "Agent finished the build",
            "workspace_id": "w",
            "destination": {"workspace_id": "w"},
            "created_at": now,
            "read": False,
        },
    ]
    sent = []
    service.notification_feed = lambda since=None: {"notifications": rows}
    service.notification_action = lambda action, keys: sent.append((action, keys))
    service.record_notification = lambda data: sent.append(("record", data["key"]))
    target.sync()
    qtbot.waitUntil(lambda: not target.syncing)
    assert [s[0] for s in backend.shown] == ["chat:7"]
    assert {n.key for n in target.feed()} == {"chat:7", "build:other-device:1:done"}
    # Read on another device: the next fetch marks it read here too, with no new banner.
    rows[0] = {**rows[0], "read": True}
    target.sync()
    qtbot.waitUntil(lambda: not target.syncing)
    assert target.store.records["chat:7"].read and len(backend.shown) == 1
    # Changes made here are pushed on the next sync.
    target.mark_read(["build:other-device:1:done"])
    qtbot.waitUntil(lambda: ("read", ["build:other-device:1:done"]) in sent)


def test_local_events_are_recorded_for_other_devices(ready, qtbot):
    window, service, target, backend, _ = ready
    sent = []
    service.notification_feed = lambda since=None: {"notifications": []}
    service.notification_action = lambda action, keys: sent.append((action, keys))
    service.record_notification = lambda data: sent.append(("record", data["key"]))
    emit(window, "ai.build_done", key="b1", title="Done", workspace_id="w")
    qtbot.waitUntil(lambda: ("record", "b1") in sent)
    assert target.store.outbox == []


def test_missing_migration_keeps_notifications_local(ready, qtbot):
    window, service, target, backend, _ = ready

    class Missing(Exception):
        code = "PGRST202"

    def feed(since=None):
        raise Missing()

    service.notification_feed = feed
    service.record_notification = lambda data: None
    target.sync()
    qtbot.waitUntil(lambda: not target.syncing)
    assert target.server_available is False
    mention(window)
    assert target.unread() == 1


def test_connection_failure_requeues_changes(ready, qtbot):
    window, service, target, backend, _ = ready
    calls = []

    def broken(data):
        calls.append(data)
        raise ConnectionError("offline")

    service.notification_feed = lambda since=None: {"notifications": []}
    service.record_notification = broken
    emit(window, "ai.build_done", key="b1", title="Done", workspace_id="w")
    qtbot.waitUntil(lambda: bool(calls) and not target.syncing)
    assert target.store.outbox and target.store.outbox[0]["action"] == "record"


def test_records_survive_a_restart_without_repeating_banners(ready, tmp_path):
    window, _, target, backend, _ = ready
    mention(window)
    from aedrova.notifications.store import NotificationStore

    reopened = NotificationStore(target.store.path)
    assert "m1" in reopened.records and "m1" in reopened.delivered


def test_from_server_ignores_unknown_rows():
    assert from_server({"key": "x", "type": "nope"}, "u") is None
    assert from_server({"key": "x", "chat_kind": "unknown"}, "u") is None
    n = from_server({"key": "chat:1", "chat_kind": "dm", "title": "Hi"}, "u")
    assert n.type == "people.message" and n.user_id == "u"


def fake_build(window, **values):
    return SimpleNamespace(
        window=window,
        workspace="w",
        generation=1,
        run_id="run1",
        origin_channel="c",
        invalidated=False,
        background_run=False,
        **values,
    )


def test_build_outcomes_become_the_right_notifications(ready):
    window, _, target, backend, _ = ready
    dialog = fake_build(window)
    ok = {"ok": True, "text": "Done", "commands": [{"state": "passed"}, {"state": "failed"}]}
    notification_events.build_outcome(dialog, False, ok)
    notification_events.build_outcome(dialog, False, ok, cancelled=True)
    dialog.generation = 2
    notification_events.build_outcome(dialog, False, {"ok": False, "text": "Provider error\nx"})
    dialog.generation = 3
    notification_events.build_outcome(dialog, True, {"ok": True, "text": "Plan"})
    types = [(n.type, n.title, n.level) for n in reversed(target.feed())]
    assert types == [
        ("ai.build_done", "Agent finished the build · checks failed", "important"),
        ("ai.error", "Agent stopped before finishing", "important"),
        ("ai.needs_input", "Plan ready for your review", "important"),
    ]
    assert target.feed()[1].body == "Provider error"


def test_approval_question_and_bud_task_events(ready):
    window, _, target, backend, _ = ready
    dialog = fake_build(window, bud={"name": "Ledger"})
    notification_events.build_needs_approval(dialog, {"tool": "Bash"})
    notification_events.build_needs_answer(dialog, {"question": "Which branch?"})
    bud = {"id": "b", "name": "Ledger", "workspace_id": "w"}
    notification_events.bud_task_state(window, bud, {"id": "t1"}, "running")
    notification_events.bud_task_state(window, bud, {"id": "t1", "error": "No access"}, "blocked")
    notification_events.bud_task_state(window, bud, {"id": "t1", "error": "No access"}, "blocked")
    titles = [n.title for n in reversed(target.feed())]
    assert titles == ["Ledger needs your approval", "Ledger has a question", "Ledger is blocked"]
    assert target.feed()[0].destination.bud_id == "b"


def test_agent_reply_finished(ready):
    window, _, target, backend, _ = ready
    notification_events.agent_reply(window, "w", "c", None, "## Summary\nAll good", "Aedrova")
    notification_events.agent_reply(window, "w", "c", "t", "Failed", "Aedrova", successful=False)
    feed = target.feed()
    assert {(n.type, n.title) for n in feed} == {
        ("ai.task_done", "Aedrova replied"),
        ("ai.error", "Aedrova couldn’t finish replying"),
    }
    assert next(n for n in feed if n.type == "ai.task_done").body == "Summary"


def write_wav(path, seconds=0.4):
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(22050)
        stream.writeframes(b"\0\0" * int(seconds * 22050))


def test_settings_page_saves_choices_tests_and_manages_sounds(ready, qtbot, tmp_path):
    window, _, target, backend, played = ready
    from aedrova.desktop.preferences import SettingsDialog
    from aedrova.notifications.settings import load

    dialog = SettingsDialog(window)
    qtbot.addWidget(dialog)
    page = dialog.notification_page
    assert "notifications" in dialog.view.pages
    page.preview_choice.setCurrentIndex(page.preview_choice.findData("sender"))
    page.category_boxes[("collaboration", "desktop")].setChecked(False)
    page.quiet.setChecked(True)
    page.day_buttons[6].setChecked(False)
    page.allowed_boxes["ai"].setChecked(True)
    saved = load(window.settings)
    assert saved.preview == "sender" and not saved.categories["collaboration"].desktop
    assert saved.quiet.enabled and 6 not in saved.quiet.days and saved.quiet.allowed == ["ai"]
    page.enabled.setChecked(False)
    assert not page.desktop.isEnabled() and load(window.settings).enabled is False
    page.enabled.setChecked(True)
    # The test reports what really happened.
    page.send_test()
    assert backend.shown and "Click it" in page.test_result.text()
    backend.state = notify_native.DENIED
    page.send_test()
    assert "System Settings" in page.test_result.text()
    # Sounds: choose, turn off, add a custom one, reject a bad one, restore defaults.
    box = page.sound_boxes["mention"]
    box.setCurrentIndex(box.findData("none"))
    assert load(window.settings).sound_choice["mention"] == "none"
    good = tmp_path / "ding.wav"
    write_wav(good)
    sound_id = page.import_sound(str(good))
    assert sound_id and box.findData(sound_id) >= 0
    bad = tmp_path / "long.wav"
    write_wav(bad, seconds=6)
    assert page.import_sound(str(bad)) is None and "5 seconds" in page.sound_note.text()
    box.setCurrentIndex(box.findData(sound_id))
    assert load(window.settings).sound_choice["mention"] == sound_id
    page.restore_sounds()
    assert load(window.settings).sound_choice == {}
    assert box.currentData() == "mention"
    played.clear()
    page.preview("failure")
    assert played and played[0][0].name == "failure.wav"


def test_bell_opens_the_center_and_settings_link(ready, qtbot):
    window, _, target, backend, _ = ready
    mention(window)
    window.notification_bell.click()
    center = window.notification_center
    assert center is not None and center.isVisible()
    assert center.entries()[0].latest.key == "m1"
    center.open_settings()
    dialog = window.preferences_dialog
    qtbot.addWidget(dialog)
    assert dialog.view.sections.currentIndex() == dialog.view.pages["notifications"]


def test_notification_settings_rows_wrap_not_scroll_sideways(qtbot, tmp_path, monkeypatch):
    # Windows fonts run wider than macOS ones; every row of controls has to wrap.
    import test_settings_structure as structure

    from aedrova.desktop.preferences import SettingsDialog

    monkeypatch.setattr("aedrova.desktop.preferences.application_origin", lambda: "")
    window, _ = structure.setup(qtbot, tmp_path)
    dialog = SettingsDialog(window)
    qtbot.addWidget(dialog)
    dialog.resize(dialog.minimumWidth() or 560, 620)
    dialog.show()
    dialog.view.show_section("notifications")
    qtbot.wait(5)
    page = dialog.view.sections.currentWidget()
    assert page.horizontalScrollBar().maximum() == 0
    assert page.widget().minimumSizeHint().width() <= page.viewport().width() * 0.75


def test_wakeups_follow_realtime_replacement_and_ignore_deleted_sources(ready):
    from shiboken6 import delete

    from aedrova.identity.realtime import RealtimeWakeups

    window, _, target, _, _ = ready
    original = RealtimeWakeups(window)
    replacement = RealtimeWakeups(window)
    window.connected.realtime = original
    target.watch_wakeups()
    original.changed.emit()
    assert target.wake_timer.isActive()
    target.wake_timer.stop()

    window.connected.realtime = replacement
    target.watch_wakeups()
    original.changed.emit()
    assert not target.wake_timer.isActive()
    replacement.changed.emit()
    assert target.wake_timer.isActive()
    target.wake_timer.stop()

    delete(replacement)
    target.watch_wakeups()
    assert target.watched_wakeups is None
    window.connected.realtime = None


def test_queued_notification_sync_is_cancelled_when_controller_is_deleted(ready, qtbot):
    from shiboken6 import delete

    _, _, target, _, _ = ready
    target.store.queue("read", {"keys": ["queued"]})
    target.can_sync = lambda: True
    target.push_outbox()
    delete(target)
    qtbot.wait(20)
