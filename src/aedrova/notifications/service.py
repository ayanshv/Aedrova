"""The rules that decide whether, where and how loudly a notification reaches a person.

Pure Python with an injected clock, so every rule is testable without Qt or an OS:

* only registered event types exist; tool calls and step updates are never notifications
* the same idempotency key is delivered once, on every device, however often it arrives
* nobody is told about their own actions, or about a workspace they cannot see
* nothing pops up for the conversation, task or build the person is already looking at
* a burst of the same kind of event in the same place becomes one banner and one sound
* quiet hours silence or defer banners and sounds, except for categories the person allows
* priority never overrides the operating system's Focus or Do Not Disturb
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from aedrova.notifications.model import CRITICAL, IMPORTANT, TYPES, Notification
from aedrova.notifications.settings import (
    PREVIEW_HIDDEN,
    PREVIEW_SENDER,
    QUIET_DEFER,
    NotificationSettings,
)

GROUP_WINDOW = timedelta(seconds=8)
SOUND_GAP = timedelta(seconds=4)
STALE_AFTER = timedelta(minutes=15)
DEDUPE_LIMIT = 4000


@dataclass
class Context:
    """What the service needs to know about the person and the app right now."""

    user_id: str | None = None
    workspaces: set[str] | None = None  # None: not known yet, so workspace events wait
    app_active: bool = False
    viewing: object = None  # callable(Destination) -> bool


@dataclass
class Decision:
    notification: Notification
    record: bool = False  # store it and show it in the notification center
    desktop: bool = False  # show an operating system banner
    sound: str | None = None  # event sound key to play, at most one per burst
    reason: str = ""
    summary: bool = False  # replaces earlier banners of the same group


@dataclass
class _Group:
    started: datetime
    first: Notification
    latest: Notification
    pending: int = 0
    desktop: bool = False


@dataclass
class _Deferred:
    items: list[Notification] = field(default_factory=list)
    sound: str | None = None


class NotificationService:
    def __init__(
        self,
        settings: NotificationSettings | None = None,
        *,
        clock=lambda: datetime.now(UTC),
        local_clock=None,
        group_window=GROUP_WINDOW,
        sound_gap=SOUND_GAP,
    ):
        self.settings = settings or NotificationSettings()
        self.clock = clock
        self.local_clock = local_clock or (lambda: self.clock().astimezone())
        self.group_window = group_window
        self.sound_gap = sound_gap
        self.seen: OrderedDict[str, None] = OrderedDict()
        self.groups: dict[tuple, _Group] = {}
        self.deferred = _Deferred()
        self.last_sound: datetime | None = None

    # Idempotency -------------------------------------------------------------------

    def remember(self, keys):
        """Mark keys as already delivered, such as those stored from an earlier run."""
        for key in keys:
            self._mark(key)

    def _mark(self, key):
        self.seen[key] = None
        self.seen.move_to_end(key)
        while len(self.seen) > DEDUPE_LIMIT:
            self.seen.popitem(last=False)

    # Rules -------------------------------------------------------------------------

    def submit(self, notification: Notification, context: Context) -> Decision:
        n = notification
        if n.type not in TYPES:
            return Decision(n, reason="unknown")
        if n.key in self.seen:
            return Decision(n, reason="duplicate")
        if not context.user_id:
            return Decision(n, reason="signed_out")
        if n.user_id and n.user_id != context.user_id:
            return Decision(n, reason="other_user")
        if n.workspace_id and (
            context.workspaces is None or n.workspace_id not in context.workspaces
        ):
            return Decision(n, reason="no_access")
        if n.actor_id and n.actor_id == context.user_id:
            self._mark(n.key)
            return Decision(n, reason="self")
        if n.dismissed:
            self._mark(n.key)
            return Decision(n, reason="dismissed")
        self._mark(n.key)
        settings = self.settings
        preference = settings.category(n.category)
        decision = Decision(n, record=preference.in_app)
        if n.read:
            decision.reason = "already_read"
            return decision
        viewing = context.viewing
        if context.app_active and callable(viewing) and viewing(n.destination):
            # The person is looking right at it: nothing to tell them, nothing to keep.
            decision.notification = n.with_(read=True)
            decision.record = False
            decision.reason = "viewing"
            return decision
        now = self.clock()
        if now - n.created_at > STALE_AFTER:
            decision.reason = "stale"
            return decision
        desktop = settings.enabled and settings.desktop and preference.desktop
        sound = (
            self._sound(n) if settings.enabled and settings.sounds and preference.sound else None
        )
        if not desktop and not sound:
            decision.reason = "muted"
            return decision
        quiet = settings.quiet
        if quiet.active(self.local_clock()) and n.category not in quiet.allowed:
            if quiet.mode == QUIET_DEFER:
                self.deferred.items.append(n)
                if sound and not self.deferred.sound:
                    self.deferred.sound = sound
                decision.reason = "deferred"
            else:
                decision.reason = "quiet"
            return decision
        if n.level != CRITICAL:
            group = self.groups.get(n.group_key)
            if group and now - group.started < self.group_window:
                group.pending += 1
                group.latest = n
                group.desktop = group.desktop or desktop
                decision.reason = "grouped"
                return decision
        self.groups[n.group_key] = _Group(now, n, n, desktop=desktop)
        decision.desktop = desktop
        decision.sound = self._take_sound(sound, now)
        decision.reason = "delivered"
        return decision

    def _sound(self, n):
        sound = n.kind.sound
        if n.level in (IMPORTANT, CRITICAL) and sound == "general":
            sound = "important"
        return None if self.settings.sound_for(sound) == "none" else sound

    def _take_sound(self, sound, now):
        if not sound:
            return None
        if self.last_sound and now - self.last_sound < self.sound_gap:
            return None
        self.last_sound = now
        return sound

    def flush(self) -> list[Decision]:
        """Close bursts whose window has passed and release deferred banners after quiet hours.

        Call it on a timer, about once a second.
        """
        now = self.clock()
        result = []
        for key, group in list(self.groups.items()):
            if now - group.started < self.group_window:
                continue
            del self.groups[key]
            if group.pending and group.desktop:
                count = group.pending + 1
                latest = group.latest
                summary = latest.with_(
                    key=latest.key + ":summary",
                    title=summary_title(latest, count),
                    group_count=count,
                )
                result.append(Decision(summary, desktop=True, reason="burst", summary=True))
        deferred = self.deferred
        if deferred.items and not self.settings.quiet.active(self.local_clock()):
            items, sound = deferred.items, deferred.sound
            self.deferred = _Deferred()
            fresh = [n for n in items if not n.read]
            if fresh:
                latest = max(fresh, key=lambda n: n.created_at)
                summary = latest.with_(
                    key=latest.key + ":deferred",
                    title=deferred_title(len(fresh)) if len(fresh) > 1 else latest.title,
                    body="" if len(fresh) > 1 else latest.body,
                    group_count=len(fresh),
                )
                result.append(
                    Decision(
                        summary,
                        desktop=self.settings.enabled and self.settings.desktop,
                        sound=self._take_sound(sound, now),
                        reason="after_quiet",
                        summary=True,
                    )
                )
        return result

    def forget_read(self, keys):
        """Drop deferred items read on another device before quiet hours end."""
        keys = set(keys)
        self.deferred.items = [n for n in self.deferred.items if n.key not in keys]


def summary_title(n, count):
    label = TYPES[n.type].label
    if n.type == "people.mention":
        return f"{count} new mentions"
    if n.type == "people.message":
        return f"{count} new messages"
    return f"{label} · {count} updates"


def deferred_title(count):
    return f"{count} notifications while quiet hours were on"


def present(n: Notification, settings: NotificationSettings):
    """The title and body a banner shows, after the person's preview privacy choice.

    Full shows everything. Sender shows who or what and the kind of event, never content.
    Hidden says only that something happened, for screens other people can see.
    """
    if settings.preview == PREVIEW_HIDDEN:
        return "Aedrova", "New activity"
    if settings.preview == PREVIEW_SENDER:
        label = TYPES[n.type].label
        title = f"{n.source} · {label}" if n.source else label
        return title, ""
    return n.title, n.body
