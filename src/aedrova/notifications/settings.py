"""A person's notification preferences on this device.

Stored as one JSON value so a newer app version can add fields without losing older ones.
Settings are per device on purpose: a person may want sound on a laptop and silence on a
desktop in a shared office.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from aedrova.notifications.model import CATEGORIES, SOUNDS

PREVIEW_FULL, PREVIEW_SENDER, PREVIEW_HIDDEN = "full", "sender", "hidden"
PREVIEWS = (PREVIEW_FULL, PREVIEW_SENDER, PREVIEW_HIDDEN)
QUIET_SILENCE, QUIET_DEFER = "silence", "defer"
SETTINGS_KEY = "notifications/v1"


@dataclass
class CategoryPreference:
    desktop: bool = True
    in_app: bool = True
    sound: bool = True


@dataclass
class QuietHours:
    enabled: bool = False
    start: int = 22 * 60  # minutes after local midnight
    end: int = 8 * 60
    days: list[int] = field(default_factory=lambda: list(range(7)))  # Monday is 0
    mode: str = QUIET_SILENCE
    allowed: list[str] = field(default_factory=list)  # categories that still reach you

    def active(self, moment):
        """True when `moment` (a local, aware or naive datetime) falls in quiet hours.

        A window that crosses midnight belongs to the day it started on, so "Friday 22:00
        to 08:00" also silences early Saturday morning.
        """
        if not self.enabled or self.start == self.end:
            return False
        minute = moment.hour * 60 + moment.minute
        day = moment.weekday()
        if self.start < self.end:
            return day in self.days and self.start <= minute < self.end
        if minute >= self.start:
            return day in self.days
        return minute < self.end and (day - 1) % 7 in self.days


def _default_categories():
    return {
        "ai": CategoryPreference(),
        "bud": CategoryPreference(),
        "collaboration": CategoryPreference(),
        # Workspace status changes are useful in the feed but rarely worth a banner.
        "workspace": CategoryPreference(desktop=True, in_app=True, sound=False),
    }


@dataclass
class NotificationSettings:
    enabled: bool = True
    desktop: bool = True
    sounds: bool = True
    volume: float = 0.6
    preview: str = PREVIEW_FULL
    categories: dict[str, CategoryPreference] = field(default_factory=_default_categories)
    sound_choice: dict[str, str] = field(default_factory=dict)  # event sound -> sound id
    custom_sounds: dict[str, str] = field(default_factory=dict)  # sound id -> stored file
    quiet: QuietHours = field(default_factory=QuietHours)

    def category(self, key):
        return self.categories.get(key) or CategoryPreference()

    def sound_for(self, sound):
        """The sound id to play for an event sound: the person's choice, or the default.

        "none" means this sound is turned off.
        """
        return self.sound_choice.get(sound, sound)

    def to_json(self):
        return json.dumps(asdict(self), sort_keys=True)

    @classmethod
    def from_json(cls, text):
        try:
            data = json.loads(text) if text else {}
        except (TypeError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        result = cls()
        for name in ("enabled", "desktop", "sounds"):
            if isinstance(data.get(name), bool):
                setattr(result, name, data[name])
        try:
            result.volume = min(1.0, max(0.0, float(data.get("volume", result.volume))))
        except (TypeError, ValueError):
            pass
        if data.get("preview") in PREVIEWS:
            result.preview = data["preview"]
        for key, value in (data.get("categories") or {}).items():
            if key in CATEGORIES and isinstance(value, dict):
                result.categories[key] = CategoryPreference(
                    **{k: bool(v) for k, v in value.items() if k in ("desktop", "in_app", "sound")}
                )
        custom = data.get("custom_sounds") or {}
        if isinstance(custom, dict):
            result.custom_sounds = {
                str(k): str(v) for k, v in custom.items() if str(k).startswith("custom:")
            }
        for key, value in (data.get("sound_choice") or {}).items():
            if key in SOUNDS and (
                value in SOUNDS or value == "none" or value in result.custom_sounds
            ):
                result.sound_choice[key] = value
        quiet = data.get("quiet") or {}
        if isinstance(quiet, dict):
            q = result.quiet
            q.enabled = bool(quiet.get("enabled", q.enabled))
            for name in ("start", "end"):
                value = quiet.get(name)
                if isinstance(value, int) and 0 <= value < 24 * 60:
                    setattr(q, name, value)
            days = quiet.get("days")
            if isinstance(days, list):
                q.days = sorted({d for d in days if isinstance(d, int) and 0 <= d < 7})
            if quiet.get("mode") in (QUIET_SILENCE, QUIET_DEFER):
                q.mode = quiet["mode"]
            allowed = quiet.get("allowed")
            if isinstance(allowed, list):
                q.allowed = [c for c in allowed if c in CATEGORIES]
        return result


def load(store):
    """Read settings from a QSettings-like store with `value(key)`."""
    return NotificationSettings.from_json(store.value(SETTINGS_KEY, "") or "")


def save(store, settings):
    store.setValue(SETTINGS_KEY, settings.to_json())
