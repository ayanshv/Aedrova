"""What a Bud session reads from the channel it came from.

A session starts with an explicit list of items pulled from one channel. The owner can
remove any of them, add more by hand, and let new messages in the channel follow the
session while it works. Nothing outside the source channel is added automatically.
"""

from dataclasses import dataclass

PREVIEW_CHARS = 160


@dataclass(frozen=True)
class ContextItem:
    kind: str  # "message" | "decision" | "file" | "thread"
    ref: str
    channel_id: str
    label: str
    preview: str
    added_at: float
    live: bool = False


def _preview(text):
    text = " ".join(str(text).split())
    return text if len(text) <= PREVIEW_CHARS else text[: PREVIEW_CHARS - 1] + "…"


def _message_item(message, *, live=False):
    return ContextItem(
        "message",
        message["id"],
        message["channel_id"],
        message.get("author", ""),
        _preview(message.get("body", "")),
        float(message.get("created", 0.0)),
        live,
    )


def select_items(channel_id, anchor_id, messages, pins, files):
    """The anchor message, its thread, pinned Decisions and files shared in the channel."""
    thread_of = {m["id"]: m.get("thread_id") for m in messages}
    anchor_thread = thread_of.get(anchor_id) or anchor_id
    items = []
    for message in messages:
        if message["channel_id"] != channel_id:
            continue
        in_thread = message["id"] == anchor_thread or message.get("thread_id") == anchor_thread
        if message["id"] == anchor_id or in_thread:
            items.append(_message_item(message))
    for pin in pins:
        if pin["channel_id"] == channel_id and pin.get("kind") == "decision":
            items.append(
                ContextItem(
                    "decision",
                    pin["id"],
                    channel_id,
                    f"Decision · {pin.get('by', '')}".strip(" ·"),
                    _preview(pin.get("body", "")),
                    float(pin.get("created", 0.0)),
                )
            )
    for file in files:
        if file["channel_id"] == channel_id:
            size = f"{round(file.get('size', 0) / 1000)} KB"
            items.append(
                ContextItem("file", file["id"], channel_id, file["name"], size, 0.0)
            )
    return items


class SessionContext:
    def __init__(self, channel_id, items=None, following=True):
        self.channel_id = channel_id
        self.following = following
        self._items = {}
        self._removed = set()
        for item in items or []:
            self.add(item)

    @property
    def items(self):
        return tuple(self._items.values())

    @property
    def words(self):
        return sum(len(i.preview.split()) for i in self._items.values())

    def add(self, item, manual=False):
        if item.channel_id != self.channel_id and not manual:
            raise PermissionError("Only items from the source channel are added automatically.")
        self._removed.discard(item.ref)
        self._items[item.ref] = item

    def remove(self, ref):
        self._items.pop(ref, None)
        self._removed.add(ref)

    def follow(self, message):
        """Add a new message from the source channel while following. Otherwise ignore it."""
        if (
            not self.following
            or message["channel_id"] != self.channel_id
            or message["id"] in self._removed
            or message["id"] in self._items
        ):
            return None
        item = _message_item(message, live=True)
        self._items[item.ref] = item
        return item
