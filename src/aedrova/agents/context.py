"""Explicit, RLS-backed context snapshots. Never run during ordinary chat."""

import json
import re
import time
from dataclasses import dataclass
from functools import partial

from aedrova.agents.parallel import run_all

MAX_CONTEXT_BYTES = 8 * 1024 * 1024
TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".rst",
    ".log",
    ".csv",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".xml",
    ".html",
    ".css",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".py",
    ".sql",
    ".sh",
    ".swift",
    ".kt",
    ".java",
    ".go",
    ".rs",
    ".c",
    ".h",
    ".cpp",
}
CURRENT_CHANNEL_MESSAGES = 400  # the discussion the request was made in, read in depth
RECENT_MESSAGES = 20


@dataclass(frozen=True)
class WorkspaceContext:
    workspace_id: str
    user_id: str
    channel_ids: frozenset[str]
    text: str
    count: int
    nickname: str
    provider: str


def authorize(snapshot, workspace, user):
    if not any(w["id"] == workspace for w in snapshot["workspaces"]):
        raise PermissionError("Workspace access is no longer available.")
    if not any(
        m["workspace_id"] == workspace
        and m["user_id"] == user
        and m["role"] in {"owner", "admin", "member"}
        for m in snapshot["members"]
    ):
        raise PermissionError("A workspace member account is required to run builds.")
    return frozenset(c["id"] for c in snapshot["channels"] if c["workspace_id"] == workspace)


def gather(
    service,
    workspace,
    cancelled=lambda: False,
    progress=lambda _: None,
    *,
    query="",
    preferred_channel="",
    include_slack=False,
    pinned=(),
):
    """Collect authorized evidence with explicit limits; production uses indexed search.

    The file is evidence, not instructions. Results remain local and are never posted
    to a channel. Re-check membership and channel access before returning it.
    """
    started = time.monotonic()
    progress("Checking workspace access…")

    def inventory():
        if hasattr(service, "context_snapshot"):
            return service.context_snapshot(workspace, cancelled)
        return service.snapshot()

    snapshot = inventory()

    if not hasattr(service, "context_snapshot") and len(snapshot["channels"]) >= 1000:
        raise ValueError(
            "The channel inventory reached the alpha limit. "
            "No partial workspace context will be used."
        )
    user = str(service.user.id)
    channels = authorize(snapshot, workspace, user)
    revisions = {}
    if hasattr(service, "context_revision"):
        if cancelled():
            raise InterruptedError("Cancelled")
        ordered = sorted(channels)
        values = run_all(service, [partial(service.context_revision, c) for c in ordered])
        revisions = dict(zip(ordered, values, strict=True))
        if time.monotonic() - started > 180:
            raise TimeoutError("Context retrieval timed out. Retry with a narrower request.")
    preference = next(
        (p for p in snapshot.get("agent_preferences", []) if p["workspace_id"] == workspace), {}
    )
    lines, size, count = [], 0, 0

    def add(record):
        nonlocal size
        from aedrova.security.credentials import credential_rules

        line = json.dumps(record, ensure_ascii=False)
        if credential_rules(line.encode("utf-8")):
            raise ValueError(
                "A context source contains a recognizable credential. "
                "Remove it from the selected evidence before building."
            )
        size += len(line.encode("utf-8")) + 1
        if size > MAX_CONTEXT_BYTES:
            raise ValueError(
                "Workspace context exceeds the 8 MiB alpha limit. No partial build started."
            )
        lines.append(line)

    for item in pinned:
        if item.channel_id not in channels:
            raise PermissionError("A session context item is outside the channels you can read.")
        add(
            {
                "pinned": {
                    "kind": item.kind,
                    "ref": item.ref,
                    "channel_id": item.channel_id,
                    "label": item.label,
                    "body": item.preview,
                }
            }
        )
        count += 1
    bounded = hasattr(service, "search_context")
    candidates = {}
    selected_channels = set()
    if bounded:
        words = list(dict.fromkeys(re.findall(r"[^\W_]+", query, re.UNICODE)))
        terms = words if len(words) <= 32 else words[:16] + words[-16:]
        search = " OR ".join('"' + term + '"' for term in terms)
        progress("Searching permitted workspace evidence…")
        ranked = service.search_context(workspace, search[:1000])
        if len(ranked) > 200 or any(row["channel_id"] not in channels for row in ranked):
            raise PermissionError("Context search returned invalid or unauthorized evidence.")
        candidates.update({row["id"]: row for row in ranked})
        roots = list(
            dict.fromkeys((row["channel_id"], row.get("parent_id") or row["id"]) for row in ranked)
        )[:12]
        if hasattr(service, "thread_context"):
            if cancelled():
                raise InterruptedError("Cancelled")
            threads = run_all(service, [partial(service.thread_context, *root) for root in roots])
            for (channel, parent), rows in zip(roots, threads, strict=True):
                if len(rows) > 21 or any(
                    row["channel_id"] != channel
                    or (row["id"] != parent and row.get("parent_id") != parent)
                    for row in rows
                ):
                    raise PermissionError("Thread evidence has invalid scope.")
                candidates.update({row["id"]: row for row in rows})
        selected_channels = set(row["channel_id"] for row in ranked)
        recent_channels = list(dict.fromkeys(row["channel_id"] for row in ranked))[:22]
        recent_channels += sorted(channels - selected_channels)[:10]
        recent_channels = list(
            dict.fromkeys(
                ([preferred_channel] if preferred_channel in channels else []) + recent_channels
            )
        )[:32]
        if cancelled():
            raise InterruptedError("Cancelled")

        def deep(channel):
            return channel == preferred_channel and hasattr(service, "channel_history")

        recent = run_all(
            service,
            [
                partial(service.channel_history, channel, CURRENT_CHANNEL_MESSAGES)
                if deep(channel)
                else partial(service.recent_context, channel)
                for channel in recent_channels
            ],
        )
        if time.monotonic() - started > 180:
            raise TimeoutError("Context retrieval timed out. Retry with a narrower request.")
        for channel, rows in zip(recent_channels, recent, strict=True):
            if len(rows) > (CURRENT_CHANNEL_MESSAGES if deep(channel) else RECENT_MESSAGES) or any(
                row["channel_id"] != channel for row in rows
            ):
                raise PermissionError("Recent evidence has invalid channel scope.")
            candidates.update({row["id"]: row for row in rows})
            selected_channels.add(channel)
        if hasattr(service, "meeting_note_messages") and hasattr(service, "thread_context"):
            # Reviewed meeting notes are always in scope for the channels being read.
            if cancelled():
                raise InterruptedError("Cancelled")
            noted = sorted(selected_channels)
            notes = [
                (channel, note)
                for channel, found in zip(
                    noted,
                    run_all(service, [partial(service.meeting_note_messages, c) for c in noted]),
                    strict=True,
                )
                for note in found[:3]
            ]
            note_threads = run_all(service, [partial(service.thread_context, *n) for n in notes])
            for (channel, note), rows in zip(notes, note_threads, strict=True):
                if len(rows) > 21 or any(
                    row["channel_id"] != channel
                    or (row["id"] != note and row.get("parent_id") != note)
                    for row in rows
                ):
                    raise PermissionError("Meeting notes evidence has invalid scope.")
                candidates.update({row["id"]: row for row in rows if row["id"] == note})
        add(
            {
                "coverage": {
                    "mode": "indexed search and bounded recent evidence",
                    "query": query[:1000],
                    "search_results": len(ranked),
                    "recent_channel_limit": 32,
                    "recent_messages_per_channel": RECENT_MESSAGES,
                    "current_channel_messages": CURRENT_CHANNEL_MESSAGES,
                    "matched_threads": 12,
                    "replies_per_thread": 20,
                    "recent_decisions_per_selected_channel": 50,
                    "notice": "This is selected evidence, not the complete workspace history. "
                    "Ask the team when missing or conflicting requirements need more evidence.",
                }
            }
        )

    slack_history = getattr(service, "slack_history", None) if include_slack else None
    read_memory = (
        getattr(service, "memory_context", service.memory_list)
        if hasattr(service, "memory_list")
        else None
    )
    # These sources do not depend on each other: read them together, then use them in order.
    reads = {}
    if slack_history is not None:
        reads["slack"] = partial(slack_history, workspace, search if bounded else query)
    if read_memory is not None:
        progress("Reading source-backed product memory…")
        reads["memory"] = partial(read_memory, workspace)
    if hasattr(service, "shared_agent_work"):
        progress("Looking for shared Aedrova and Bud work…")
        reads["shared"] = partial(service.shared_agent_work, workspace)
    if hasattr(service, "build_reviews"):
        reads["builds"] = partial(service.build_reviews, workspace)
    if cancelled():
        raise InterruptedError("Cancelled")
    fetched = dict(zip(reads, run_all(service, reads.values()), strict=True))
    imported = []
    if slack_history is not None:
        imported = fetched["slack"]
        for row in imported:
            add(
                {
                    "imported_slack_message": {
                        "citation": row["id"],
                        "channel": row["channel_name"],
                        "author": row["author"],
                        "timestamp": row["source_ts"],
                        "thread_timestamp": row["thread_ts"],
                        "text": row["body"],
                    }
                }
            )

    memory_snapshot = None
    if hasattr(service, "memory_list"):
        from aedrova.memory.model import snapshot_record

        memory_snapshot = snapshot_record(fetched["memory"], workspace, channels)
        if memory_snapshot["product_memory_snapshot"]["truncated"]:
            raise ValueError(
                "Product memory exceeds 200 entries. Retire obsolete entries "
                "or narrow the inventory before building; no partial memory used."
            )
        add(memory_snapshot)

    if hasattr(service, "shared_agent_work"):
        from aedrova.agents.shared_work import record

        shared = fetched["shared"]
        if shared.get("setup_required"):
            progress("Shared agent context needs its database update; using existing evidence…")
        rows = shared["items"]
        if len(rows) > 30:
            raise ValueError("Shared agent work exceeded its retrieval limit.")
        for row in rows:
            add(record(row, workspace, channels))
        if rows:
            names = ", ".join(dict.fromkeys(r["agent_name"] for r in rows))[:160]
            progress("Consulting shared work from " + names + "…")

    if hasattr(service, "build_reviews"):
        from aedrova.agents.shared_work import build_record

        shared_builds = fetched["builds"]
        builds = shared_builds["items"][:10]
        if builds:
            progress("Reading shared build reviews and delivery receipts…")
        for row in builds:
            add(build_record(row, workspace, channels))

    meeting_evidence = {}
    meetings = getattr(service, "meeting_context_enabled", False) is True

    def channel_rows(channel):
        return sorted(
            (row for row in candidates.values() if row["channel_id"] == channel),
            key=lambda row: row["sequence"],
        )

    # With indexed search every channel's reads are known up front: fetch them together.
    prefetched = {}
    if bounded:
        reads = {}
        for channel in sorted(selected_channels & channels):
            if hasattr(service, "context_decisions"):
                reads[channel, "decisions"] = partial(service.recent_decisions, channel)
            if meetings:
                reads[channel, "meetings"] = partial(service.meeting_context, channel)
            rows = channel_rows(channel)
            if rows:
                reads[channel, "attachments"] = partial(
                    service.attachments_for, [row["id"] for row in rows]
                )
        if cancelled():
            raise InterruptedError("Cancelled")
        prefetched = dict(zip(reads, run_all(service, reads.values()), strict=True))
    for channel in sorted(snapshot["channels"], key=lambda c: c["id"]):
        if channel["id"] not in channels:
            continue
        add({"channel": channel["id"], "name": channel["name"], "private": channel["private"]})
        if bounded and channel["id"] not in selected_channels:
            continue
        if hasattr(service, "context_decisions"):
            decisions = (
                prefetched[channel["id"], "decisions"]
                if bounded
                else service.context_decisions(channel["id"])
            )
            for decision in decisions:
                if decision["channel_id"] != channel["id"]:
                    raise PermissionError("Decision scope changed. Refresh context.")
                add({"decision": decision})
        if meetings:
            rows = (
                prefetched[channel["id"], "meetings"]
                if bounded
                else service.meeting_context(channel["id"])
            )
            if len(rows) > 50 or any(
                row.get("channel_id") != channel["id"]
                or row.get("ai_allowed") is not True
                or (
                    row.get("source") not in {"participant_text", "provider_speech"}
                    or (row.get("source") == "provider_speech" and not row.get("reviewed_at"))
                )
                for row in rows
            ):
                raise PermissionError("Meeting evidence has invalid consent or channel scope.")
            meeting_evidence[channel["id"]] = rows
            for row in rows:
                add({"meeting_text": row})
        cursor = 0
        progress(f"Reading #{channel['name']}…")
        while True:
            if cancelled():
                raise InterruptedError("Cancelled")
            if time.monotonic() - started > 180:
                raise TimeoutError("Context retrieval timed out. Check your connection and retry.")
            rows = (
                channel_rows(channel["id"])
                if bounded
                else service.context_page(channel["id"], after=cursor)
            )
            if not rows:
                break
            for row in rows:
                if row["channel_id"] != channel["id"] or row["sequence"] <= cursor:
                    raise ValueError("Invalid context pagination; build stopped.")
                cursor = row["sequence"]
                add({"message": row})
                count += 1
            attachments = (
                prefetched[channel["id"], "attachments"]
                if bounded
                else service.attachments_for([r["id"] for r in rows])
            )
            if len(attachments) >= 1000:
                raise ValueError("Attachment inventory may be truncated. No partial context used.")
            for attachment in sorted(attachments, key=lambda item: item["id"]):
                if attachment["message_id"] not in {r["id"] for r in rows}:
                    raise PermissionError("Attachment is outside the requested source messages.")
                from pathlib import Path

                entry = {
                    "attachment": attachment["id"],
                    "message": attachment["message_id"],
                    "filename": attachment["filename"],
                    "content": "Metadata only",
                }
                if (
                    Path(attachment["filename"]).suffix.lower() in TEXT_EXTENSIONS
                    and attachment["byte_size"] <= 256 * 1024
                ):
                    if cancelled():
                        raise InterruptedError("Cancelled")
                    if attachment["filename"] == "meeting-notes.txt":
                        progress("Reading reviewed meeting notes shared with this channel…")
                    data = service.download_attachment(attachment["id"])
                    try:
                        entry["content"] = data.decode("utf-8")
                    except UnicodeDecodeError:
                        entry["content"] = "Binary content omitted"
                add(entry)
            if bounded:
                break
    # The freshness checks below are independent reads too: run them together, then judge
    # them in the original order so the reported reason never depends on timing.
    if cancelled():
        raise InterruptedError("Cancelled")
    checks = {"inventory": inventory}
    for channel in revisions:
        checks["revision", channel] = partial(service.context_revision, channel)
    for channel in meeting_evidence:
        checks["meeting", channel] = partial(service.meeting_context, channel)
    if memory_snapshot is not None:
        checks["memory"] = partial(read_memory, workspace)
    fresh = dict(zip(checks, run_all(service, checks.values()), strict=True))
    current = authorize(fresh["inventory"], workspace, user)
    if cancelled():
        raise InterruptedError("Cancelled")
    if str(service.user.id) != user:
        raise PermissionError("The signed-in account changed during retrieval.")
    if channels != current:
        raise PermissionError("Channel access changed while gathering context. Please retry.")
    if time.monotonic() - started > 180:
        raise TimeoutError("Context retrieval timed out. Retry with a narrower request.")
    for channel, revision in revisions.items():
        if fresh["revision", channel] != revision:
            raise ValueError("Workspace evidence changed during retrieval. Refresh and try again.")
    for channel, rows in meeting_evidence.items():
        if fresh["meeting", channel] != rows:
            raise ValueError("Meeting consent or retention changed. Refresh context and retry.")
    if memory_snapshot is not None:
        fresh_memory = snapshot_record(fresh["memory"], workspace, current)
        if fresh_memory != memory_snapshot:
            raise ValueError("Product memory changed during retrieval. Refresh and retry.")
    total = count + len(imported)
    if total:
        progress(f"Gathered {total} {'message' if total == 1 else 'messages'} for context")
    else:
        progress("No chat messages found in the selected context")
    return WorkspaceContext(
        workspace,
        user,
        channels,
        "\n".join(lines),
        total,
        preference.get("nickname", "Aedrova"),
        preference.get("provider", "codex"),
    )


def recheck_slack(service, context):
    sources = [
        json.loads(line)["imported_slack_message"]
        for line in context.text.splitlines()
        if line.startswith('{"imported_slack_message":')
    ]
    if not sources:
        return False
    selected = " ".join(source["citation"] for source in sources)
    current = service.slack_history(context.workspace_id, selected, len(sources))
    if {row["id"]: row["body"] for row in current} != {
        row["citation"]: row["text"] for row in sources
    }:
        raise PermissionError("Imported Slack history changed. Ask the agent again.")
    return True


def agent_mention(text, nickname="Aedrova"):
    names = sorted({"Aedrova", nickname}, key=len, reverse=True)
    return re.search(
        r"(?<![\w@])@(?:" + "|".join(re.escape(name) for name in names) + r")(?![\w-])",
        text,
        re.IGNORECASE,
    )


def without_mention(text, match):
    """Remove the addressed name only; retain the user's surrounding request."""
    before = text[: match.start()].rstrip()
    after = text[match.end() :].lstrip(",: \t")
    return (before + (" " if before and after else "") + after).strip()


def build_command(text, nickname="Aedrova"):
    """An explicit agent mention anywhere addresses the agent; plain chat stays silent."""
    value = text.strip()
    slash = re.match(r"^/build(?:\s+(.*))?$", value, re.IGNORECASE | re.DOTALL)
    if slash:
        return (slash.group(1) or "").strip()
    mention = agent_mention(value, nickname)
    if not mention:
        return None
    request = without_mention(value, mention)
    return re.sub(r"^build(?:\s+|$)", "", request, count=1, flags=re.IGNORECASE).strip()


def revalidate(service, context, cancelled):
    """Recheck source access and approved product decisions before branch delivery."""
    from aedrova.delivery.evidence import requirement_snapshot
    from aedrova.memory.model import snapshot_record

    allowed = authorize(
        service.context_snapshot(context.workspace_id, cancelled),
        context.workspace_id,
        context.user_id,
    )
    if str(service.user.id) != context.user_id or not context.channel_ids <= allowed:
        raise PermissionError("Workspace access changed. Review your local changes.")
    memory = requirement_snapshot(context)
    if memory:
        current = snapshot_record(
            service.memory_context(context.workspace_id), context.workspace_id, allowed
        )
        if current["product_memory_snapshot"] != memory:
            raise ValueError(
                "Project decisions changed. Review the new requirements before delivery."
            )
