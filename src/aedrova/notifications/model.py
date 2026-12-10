"""What a notification is: its type, where it came from, where it leads and how loud it is.

Pure data, no Qt. Every event Aedrova can tell a person about is registered in `TYPES`;
anything else (a tool call, a file read, a step update) is not a notification at all.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

NORMAL, IMPORTANT, CRITICAL = "normal", "important", "critical"
PRIORITIES = (NORMAL, IMPORTANT, CRITICAL)

AI, BUD, COLLABORATION, WORKSPACE = "ai", "bud", "collaboration", "workspace"
CATEGORIES = (AI, BUD, COLLABORATION, WORKSPACE)
CATEGORY_LABELS = {
    AI: "Agent",
    BUD: "Buds",
    COLLABORATION: "People",
    WORKSPACE: "Workspace",
}

SOUNDS = (
    "general",
    "agent_done",
    "build_success",
    "failure",
    "mention",
    "approval",
    "important",
)
SOUND_LABELS = {
    "general": "General",
    "agent_done": "Agent done",
    "build_success": "Build success",
    "failure": "Failure",
    "mention": "Mention",
    "approval": "Approval",
    "important": "Important",
}


@dataclass(frozen=True)
class EventType:
    key: str
    category: str
    label: str
    priority: str = NORMAL
    sound: str = "general"


def _types(*items):
    return {item.key: item for item in items}


TYPES = _types(
    # AI activity: the central Agent and its builds.
    EventType("ai.build_done", AI, "Build finished", NORMAL, "build_success"),
    EventType("ai.task_done", AI, "Agent finished", NORMAL, "agent_done"),
    EventType("ai.error", AI, "Agent stopped with an error", IMPORTANT, "failure"),
    EventType("ai.needs_approval", AI, "Agent needs your approval", IMPORTANT, "approval"),
    EventType("ai.tests_done", AI, "Checks finished", NORMAL, "build_success"),
    EventType("ai.needs_input", AI, "Agent has a question", IMPORTANT, "approval"),
    EventType("ai.long_done", AI, "Long operation finished", NORMAL, "agent_done"),
    # Bud activity.
    EventType("bud.task_done", BUD, "Bud finished a task", NORMAL, "agent_done"),
    EventType("bud.findings", BUD, "Bud shared findings", NORMAL, "general"),
    EventType("bud.needs_attention", BUD, "Bud needs you", IMPORTANT, "approval"),
    EventType("bud.issue", BUD, "Bud ran into a problem", IMPORTANT, "failure"),
    # Collaboration.
    EventType("people.mention", COLLABORATION, "Mention", IMPORTANT, "mention"),
    EventType("people.message", COLLABORATION, "Message", NORMAL, "mention"),
    EventType("people.assignment", COLLABORATION, "Assigned to you", IMPORTANT, "important"),
    EventType("people.review", COLLABORATION, "Review requested", IMPORTANT, "important"),
    EventType("people.invite", COLLABORATION, "Invitation", NORMAL, "general"),
    EventType("people.decision", COLLABORATION, "Important decision", IMPORTANT, "important"),
    # Workspace.
    EventType("workspace.deploy_done", WORKSPACE, "Deploy finished", NORMAL, "build_success"),
    EventType("workspace.deploy_failed", WORKSPACE, "Deploy failed", CRITICAL, "failure"),
    EventType(
        "workspace.integration", WORKSPACE, "Integration needs attention", IMPORTANT, "important"
    ),
    EventType("workspace.status", WORKSPACE, "Workspace update", NORMAL, "general"),
    EventType("workspace.approval", WORKSPACE, "Approval waiting", IMPORTANT, "approval"),
)


@dataclass(frozen=True)
class Destination:
    """Where a click leads. Every field is optional; the most specific one present wins."""

    workspace_id: str | None = None
    channel_id: str | None = None
    thread_id: str | None = None
    message_id: str | None = None
    bud_id: str | None = None
    task_id: str | None = None
    build_id: str | None = None
    view: str | None = None  # "invites", "builds", "connectors" and similar pages

    def as_dict(self):
        return {k: v for k, v in self.__dict__.items() if v}

    @classmethod
    def from_dict(cls, data):
        data = data or {}
        return cls(**{k: str(data[k]) for k in cls.__dataclass_fields__ if data.get(k)})


@dataclass(frozen=True)
class Notification:
    key: str  # idempotency key: the same key is the same notification on every device
    type: str
    title: str
    body: str = ""
    source: str = ""  # who or what: a person's name, a Bud's name, "Agent"
    user_id: str | None = None  # who it is for
    workspace_id: str | None = None
    destination: Destination = field(default_factory=Destination)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    priority: str | None = None  # None takes the type's priority
    actor_id: str | None = None  # who caused it; never notify people about their own actions
    read: bool = False
    dismissed: bool = False
    group_count: int = 1
    server_id: str | None = None

    def __post_init__(self):
        if self.type not in TYPES:
            raise ValueError(f"Unknown notification type: {self.type}")
        if self.priority is not None and self.priority not in PRIORITIES:
            raise ValueError(f"Unknown priority: {self.priority}")
        if not self.key:
            raise ValueError("A notification needs an idempotency key")

    @property
    def kind(self) -> EventType:
        return TYPES[self.type]

    @property
    def category(self):
        return self.kind.category

    @property
    def level(self):
        return self.priority or self.kind.priority

    @property
    def group_key(self):
        """Bursts group by workspace, type and place: five mentions in one thread are one."""
        d = self.destination
        place = d.thread_id or d.channel_id or d.task_id or d.bud_id or d.build_id or d.view
        return (self.workspace_id, self.type, place)

    def with_(self, **changes):
        return replace(self, **changes)

    def to_record(self):
        return {
            "key": self.key,
            "type": self.type,
            "title": self.title,
            "body": self.body,
            "source": self.source,
            "user_id": self.user_id,
            "workspace_id": self.workspace_id,
            "destination": self.destination.as_dict(),
            "created_at": self.created_at.isoformat(),
            "priority": self.level,
            "actor_id": self.actor_id,
            "read": self.read,
            "dismissed": self.dismissed,
            "group_count": self.group_count,
            "server_id": self.server_id,
        }

    @classmethod
    def from_record(cls, data):
        created = data.get("created_at")
        if isinstance(created, str):
            created = datetime.fromisoformat(created.replace("Z", "+00:00"))
        if created is None:
            created = datetime.now(UTC)
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        return cls(
            key=str(data["key"]),
            type=str(data["type"]),
            title=str(data.get("title") or TYPES[data["type"]].label)[:200],
            body=str(data.get("body") or "")[:600],
            source=str(data.get("source") or "")[:80],
            user_id=data.get("user_id") and str(data["user_id"]),
            workspace_id=data.get("workspace_id") and str(data["workspace_id"]),
            destination=Destination.from_dict(data.get("destination")),
            created_at=created,
            priority=data.get("priority") if data.get("priority") in PRIORITIES else None,
            actor_id=data.get("actor_id") and str(data["actor_id"]),
            read=bool(data.get("read")),
            dismissed=bool(data.get("dismissed")),
            group_count=max(1, int(data.get("group_count") or 1)),
            server_id=data.get("server_id") and str(data["server_id"]),
        )
