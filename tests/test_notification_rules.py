"""Delivery rules for desktop and in-app notifications, with a frozen clock."""

import wave
from datetime import UTC, datetime, timedelta

import pytest

from aedrova.notifications import sounds
from aedrova.notifications.model import TYPES, Destination, Notification
from aedrova.notifications.service import Context, NotificationService, present
from aedrova.notifications.settings import NotificationSettings, QuietHours
from aedrova.notifications.store import NotificationStore

START = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)  # a Wednesday


class Clock:
    def __init__(self, now=START):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


def make(key="k1", type="people.mention", **values):
    values.setdefault("title", "Maya mentioned you")
    values.setdefault("body", "Can you look at the launch copy?")
    values.setdefault("source", "Maya")
    values.setdefault("user_id", "me")
    values.setdefault("workspace_id", "w1")
    values.setdefault("destination", Destination(workspace_id="w1", channel_id="c1"))
    values.setdefault("created_at", START)
    return Notification(key=key, type=type, **values)


def service(settings=None, clock=None):
    clock = clock or Clock()
    return NotificationService(settings, clock=clock, local_clock=clock), clock


CONTEXT = Context(user_id="me", workspaces={"w1"}, app_active=False)


def test_unknown_and_minor_events_are_not_notifications():
    with pytest.raises(ValueError):
        make(type="ai.tool_call")
    assert not any("tool" in key for key in TYPES)


def test_delivers_once_per_key():
    s, _ = service()
    first = s.submit(make(), CONTEXT)
    again = s.submit(make(), CONTEXT)
    assert first.desktop and first.record and first.sound == "mention"
    assert again.reason == "duplicate" and not again.record and not again.desktop


def test_remembered_keys_survive_a_restart():
    s, _ = service()
    s.remember(["k1"])
    assert s.submit(make(), CONTEXT).reason == "duplicate"


def test_targeting_other_users_and_unseen_workspaces():
    s, _ = service()
    assert s.submit(make(key="a", user_id="someone"), CONTEXT).reason == "other_user"
    assert s.submit(make(key="b", workspace_id="w2"), CONTEXT).reason == "no_access"
    unknown = Context(user_id="me", workspaces=None)
    assert s.submit(make(key="c"), unknown).reason == "no_access"
    assert s.submit(make(key="d"), Context()).reason == "signed_out"
    personal = make(key="e", type="people.invite", workspace_id=None)
    assert s.submit(personal, CONTEXT).desktop


def test_no_notification_for_my_own_actions():
    s, _ = service()
    decision = s.submit(make(actor_id="me"), CONTEXT)
    assert decision.reason == "self" and not decision.record


def test_viewing_the_destination_needs_no_notification():
    s, _ = service()
    context = Context(
        user_id="me",
        workspaces={"w1"},
        app_active=True,
        viewing=lambda d: d.channel_id == "c1",
    )
    decision = s.submit(make(), context)
    assert decision.reason == "viewing" and decision.notification.read
    assert not decision.record and not decision.desktop and decision.sound is None
    # The same place while Aedrova is in the background still notifies.
    background = Context(user_id="me", workspaces={"w1"}, viewing=lambda d: True)
    assert s.submit(make(key="k2"), background).desktop


def test_burst_groups_into_one_banner_and_one_sound():
    s, clock = service()
    first = s.submit(make(key="a"), CONTEXT)
    clock.advance(1)
    second = s.submit(make(key="b"), CONTEXT)
    clock.advance(1)
    third = s.submit(make(key="c"), CONTEXT)
    assert first.desktop and first.sound
    assert second.reason == third.reason == "grouped"
    assert second.record and not second.desktop and second.sound is None
    assert s.flush() == []
    clock.advance(7)
    [summary] = s.flush()
    assert summary.summary and summary.desktop and summary.sound is None
    assert summary.notification.group_count == 3
    assert summary.notification.title == "3 new mentions"
    assert s.flush() == []


def test_one_sound_per_burst_across_different_places():
    s, clock = service()
    first = s.submit(make(key="a"), CONTEXT)
    clock.advance(1)
    other = s.submit(
        make(key="b", type="ai.build_done", destination=Destination(build_id="b1")), CONTEXT
    )
    assert first.sound and other.desktop and other.sound is None
    clock.advance(5)
    later = s.submit(make(key="c", destination=Destination(channel_id="c9")), CONTEXT)
    assert later.sound == "mention"


def test_critical_is_never_grouped():
    s, clock = service()
    s.submit(make(key="a", type="workspace.deploy_failed"), CONTEXT)
    clock.advance(1)
    second = s.submit(make(key="b", type="workspace.deploy_failed"), CONTEXT)
    assert second.desktop and second.reason == "delivered"


def test_priority_defaults_and_overrides():
    assert make().level == "important"
    assert make(type="ai.build_done").level == "normal"
    assert make(type="ai.build_done", priority="critical").level == "critical"
    with pytest.raises(ValueError):
        make(priority="urgent")


def test_quiet_hours_silence_unless_category_allowed():
    settings = NotificationSettings()
    settings.quiet = QuietHours(enabled=True, start=14 * 60, end=16 * 60, allowed=["ai"])
    s, _ = service(settings)
    silenced = s.submit(make(key="a"), CONTEXT)
    assert silenced.reason == "quiet" and silenced.record and not silenced.desktop
    assert silenced.sound is None
    allowed = s.submit(make(key="b", type="ai.build_done"), CONTEXT)
    assert allowed.desktop


def test_quiet_hours_never_let_critical_through_either():
    settings = NotificationSettings()
    settings.quiet = QuietHours(enabled=True, start=14 * 60, end=16 * 60)
    s, _ = service(settings)
    critical = s.submit(make(type="workspace.deploy_failed"), CONTEXT)
    assert critical.reason == "quiet" and not critical.desktop


def test_quiet_hours_defer_releases_one_summary_afterwards():
    settings = NotificationSettings()
    settings.quiet = QuietHours(enabled=True, start=14 * 60, end=16 * 60, mode="defer")
    s, clock = service(settings)
    s.submit(make(key="a"), CONTEXT)
    s.submit(make(key="b", destination=Destination(channel_id="c2")), CONTEXT)
    assert s.flush() == []
    clock.advance(2 * 3600)
    [summary] = s.flush()
    assert summary.desktop and summary.sound == "mention"
    assert summary.notification.title == "2 notifications while quiet hours were on"


def test_deferred_items_read_elsewhere_are_dropped():
    settings = NotificationSettings()
    settings.quiet = QuietHours(enabled=True, start=14 * 60, end=16 * 60, mode="defer")
    s, clock = service(settings)
    s.submit(make(key="a"), CONTEXT)
    s.forget_read(["a"])
    clock.advance(2 * 3600)
    assert s.flush() == []


def test_quiet_hours_across_midnight_and_days():
    quiet = QuietHours(enabled=True, start=22 * 60, end=8 * 60, days=[4])  # Friday nights
    friday_late = datetime(2026, 12, 11, 23, 0)
    saturday_early = datetime(2026, 12, 12, 7, 0)
    saturday_late = datetime(2026, 12, 12, 23, 0)
    friday_morning = datetime(2026, 12, 11, 7, 0)
    assert quiet.active(friday_late) and quiet.active(saturday_early)
    assert not quiet.active(saturday_late) and not quiet.active(friday_morning)


def test_category_preferences_and_master_switches():
    settings = NotificationSettings()
    settings.categories["collaboration"].desktop = False
    s, _ = service(settings)
    decision = s.submit(make(key="a"), CONTEXT)
    assert decision.record and not decision.desktop and decision.sound == "mention"
    settings.sounds = False
    muted = s.submit(make(key="b", destination=Destination(channel_id="c2")), CONTEXT)
    assert muted.reason == "muted" and muted.record
    settings.categories["collaboration"].in_app = False
    assert not s.submit(make(key="c"), CONTEXT).record


def test_a_turned_off_sound_plays_nothing():
    settings = NotificationSettings()
    settings.sound_choice["mention"] = "none"
    s, _ = service(settings)
    decision = s.submit(make(), CONTEXT)
    assert decision.desktop and decision.sound is None


def test_stale_and_already_read_items_only_reach_the_center():
    s, clock = service()
    clock.advance(3600)
    stale = s.submit(make(key="a"), CONTEXT)
    read = s.submit(make(key="b", read=True), CONTEXT)
    assert stale.reason == "stale" and stale.record and not stale.desktop
    assert read.reason == "already_read" and not read.desktop


def test_preview_privacy():
    n = make()
    settings = NotificationSettings()
    assert present(n, settings) == ("Maya mentioned you", "Can you look at the launch copy?")
    settings.preview = "sender"
    assert present(n, settings) == ("Maya · Mention", "")
    settings.preview = "hidden"
    assert present(n, settings) == ("Aedrova", "New activity")


def test_settings_round_trip_and_reject_bad_values():
    settings = NotificationSettings(volume=0.3, preview="hidden")
    settings.quiet.enabled = True
    settings.quiet.days = [0, 1]
    settings.sound_choice["mention"] = "general"
    again = NotificationSettings.from_json(settings.to_json())
    assert again == settings
    broken = NotificationSettings.from_json(
        '{"volume": 9, "preview": "loud", "sound_choice": {"mention": "../../x"},'
        ' "quiet": {"start": 99999, "days": [9, 2], "allowed": ["nope", "ai"]}}'
    )
    assert broken.volume == 1.0 and broken.preview == "full"
    assert broken.sound_choice == {}
    assert broken.quiet.start == 22 * 60 and broken.quiet.days == [2]
    assert broken.quiet.allowed == ["ai"]
    assert NotificationSettings.from_json("not json") == NotificationSettings()


def test_store_keeps_read_state_retention_and_outbox(tmp_path):
    clock = Clock()
    path = tmp_path / "n.json"
    store = NotificationStore(path, clock=clock)
    store.add(make(key="a"))
    store.add(make(key="b", workspace_id="w2", created_at=START + timedelta(seconds=1)))
    assert [n.key for n in store.feed()] == ["b", "a"]
    assert [n.key for n in store.feed(workspaces={"w1"})] == ["a"]
    assert store.mark_read(["a"]) == ["a"] and store.mark_read(["a"]) == []
    store.add(make(key="a"))  # a server copy never makes a read item unread
    assert store.records["a"].read
    store.dismiss(["b"])
    assert [n.key for n in store.feed()] == ["a"]
    store.queue("read", {"keys": ["a"]})
    store.save()
    reopened = NotificationStore(path, clock=clock)
    assert reopened.records["a"].read and reopened.records["b"].dismissed
    assert reopened.take_outbox() == [{"action": "read", "keys": ["a"]}]
    clock.advance(31 * 24 * 3600)
    reopened.prune()
    assert reopened.records == {}


def test_store_survives_a_corrupt_file(tmp_path):
    path = tmp_path / "n.json"
    path.write_text("{broken")
    assert NotificationStore(path).feed() == []


def write_wav(path, seconds=0.5, rate=44100, width=2, channels=1):
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(channels)
        stream.setsampwidth(width)
        stream.setframerate(rate)
        stream.writeframes(b"\0" * int(seconds * rate) * width * channels)


def test_bundled_sounds_are_short_valid_wavs():
    from aedrova.notifications.model import SOUNDS

    for sound in SOUNDS:
        path = sounds.bundled(sound)
        assert path is not None, sound
        result = sounds.check(path)
        assert result.ok and result.seconds < 1.0, (sound, result)
    assert (sounds.LIBRARY / "LICENSE.md").is_file()


def test_custom_sound_validation(tmp_path):
    good = tmp_path / "ding.wav"
    write_wav(good)
    assert sounds.check(good).ok
    long = tmp_path / "long.wav"
    write_wav(long, seconds=6, rate=8000)
    assert "5 seconds" in sounds.check(long).problem
    short = tmp_path / "short.wav"
    write_wav(short, seconds=0.01)
    assert "too short" in sounds.check(short).problem
    fake = tmp_path / "fake.wav"
    fake.write_bytes(b"ID3" + b"\0" * 100)
    assert not sounds.check(fake).ok
    mp3 = tmp_path / "ding.mp3"
    mp3.write_bytes(b"\0")
    assert sounds.check(mp3).problem == "Choose a WAV file."
    big = tmp_path / "big.wav"
    write_wav(big, seconds=4, rate=96000, width=3, channels=2)
    assert "1 MB" in sounds.check(big).problem
    assert not sounds.check(tmp_path / "missing.wav").ok


def test_custom_sound_import_is_content_addressed(tmp_path):
    source = tmp_path / "ding.wav"
    write_wav(source)
    sound_id, stored = sounds.import_custom(source, tmp_path / "sounds")
    again, _ = sounds.import_custom(source, tmp_path / "sounds")
    assert sound_id == again and sound_id.startswith("custom:") and stored.is_file()
    assert sounds.resolve(sound_id, {sound_id: str(stored)}) == stored
    assert sounds.resolve("mention", {}) == sounds.bundled("mention")
    stored.unlink()
    assert sounds.resolve(sound_id, {sound_id: str(stored)}) is None
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"nope")
    with pytest.raises(ValueError):
        sounds.import_custom(bad, tmp_path / "sounds")
