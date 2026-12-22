"""Hand a channel message to the agent or to your own Bud, with the channel as context."""

from uuid import uuid4

from aedrova.agents.session_context import SessionContext, select_items

DEMO_NOTE = "Saved locally. Agent execution isn’t connected in demo mode."


def _rows(window):
    """Channel messages, pins and files in the plain shape `select_items` reads."""
    channel = window.channel_id
    messages, pins, files = [], [], []
    for root in window.channel.messages:
        for message in [root, *root.replies]:
            if message.unsent or message.session:  # a session card is not channel content
                continue
            messages.append(
                {
                    "id": message.id,
                    "channel_id": channel,
                    "thread_id": None if message is root else root.id,
                    "author": message.author,
                    "body": message.body,
                    "created": float(message.sequence),
                }
            )
            if message.decision or message.pinned:
                pins.append(
                    {
                        "id": message.id,
                        "channel_id": channel,
                        "kind": "decision",
                        "body": message.body,
                        "by": message.author,
                    }
                )
            if message.attachment:
                files.append(
                    {
                        "id": message.attachment_id or message.id,
                        "channel_id": channel,
                        "name": message.attachment,
                        "size": 0,
                    }
                )
    return messages, pins, files


def recipient_prefix(window, to):
    if to == "bud":
        rows = [
            r
            for r in window.account_dialog.snapshot.get("dots", [])
            if r["workspace_id"] == window.workspace_id
        ]
        user = str(window.current_user().id) if window.current_user() else ""
        own = [
            r
            for r in rows
            if user and user in {str(r.get(k)) for k in ("user_id", "owner_id", "created_by")}
        ]
        chosen = (own or rows[:1] or [None])[0]
        return "@" + chosen["name"] if chosen else None
    preferences = window.account_dialog.snapshot.get("agent_preferences", [])
    nickname = next(
        (p["nickname"] for p in preferences if p["workspace_id"] == window.workspace_id), "Aedrova"
    )
    return "@" + nickname


def hand_off(window, message_id, to="agent"):
    """Start a session from a message. Returns the session id, or None when it cannot run."""
    if not (window.connected and window.connected.active):
        window.notify(DEMO_NOTE)
        return None
    anchor = window._local_message(message_id)
    if not anchor:
        return None
    prefix = recipient_prefix(window, to)
    if not prefix:
        window.notify("Create your Bud first, or hand this to the agent.")
        return None
    messages, pins, files = _rows(window)
    context = SessionContext(
        window.channel_id, select_items(window.channel_id, message_id, messages, pins, files)
    )
    session = uuid4().hex[:8]
    window.session_contexts[session] = context
    window.pending_pinned = context.items
    window.session_seen = {m["id"] for m in messages}
    window.start_agent_request(f"{prefix} {anchor.body}".strip())
    channel_name = getattr(window.channel, "name", window.channel_id)
    title = anchor.body[:60] or "New session"
    window.session_titles[session] = (title, channel_name)
    window.session_pane.open(session, title, context, channel_name)
    post_card(window, session, title, to, len(context.items), channel_name)
    recipient = "your Bud" if to == "bud" else "the agent"
    window.session_pane.log(f"Handed to {recipient}")
    window.session_pane.log(f"Read {len(context.items)} items from # {channel_name}")
    refresh_session_rows(window)
    return session


def post_card(window, session, title, to, count, channel_name):
    """Leaves a card in the channel so everyone can see the session and open it."""
    from datetime import UTC, datetime

    controller = getattr(window, "connected", None)
    if controller is None or not getattr(controller, "active", False):
        return
    who = "your Bud" if to == "bud" else "the agent"
    key = (window.workspace_id, window.channel_id)
    controller.agent_replies.setdefault(key, []).append(
        {
            "id": "agent-session-" + session,
            "sender_id": "agent:Aedrova",
            "agent_name": "Aedrova",
            "body": "Taking this. I read the channel first and will ask before anything merges.",
            "channel_id": window.channel_id,
            "parent_id": None,
            "created_at": datetime.now(UTC).isoformat(),
            "sequence": 0,
            "_reply_to": None,
            "_session": {
                "id": session,
                "title": title,
                "diff": "",
                "route": f"You → {who} · {count} {'item' if count == 1 else 'items'}"
                f" from # {channel_name}",
            },
        }
    )
    controller.render_local_messages()


def take_pinned(window):
    """The hand-off context for the run being started. A later, unrelated run gets none."""
    items = getattr(window, "pending_pinned", ())
    window.pending_pinned = ()
    return items


def open_session(window, session):
    if session in window.session_titles:
        title, channel_name = window.session_titles[session]
        window.session_pane.open(session, title, window.session_contexts[session], channel_name)


def refresh_session_rows(window):
    from PySide6.QtWidgets import QPushButton

    page = getattr(window, "build_page", None)
    if page is not None:
        page.refresh()
    layout = window.session_rows_layout
    while layout.count():
        widget = layout.takeAt(0).widget()
        if widget:
            widget.deleteLater()
    if window.session_titles:
        from PySide6.QtWidgets import QLabel

        caption = QLabel("Sessions")
        caption.setObjectName("SessionCaption")
        layout.addWidget(caption)
    for session, (title, channel_name) in window.session_titles.items():
        row = QPushButton("   " + title)
        row.setObjectName("SessionRow")
        row.setFlat(True)
        row.setToolTip(f"From # {channel_name}")
        row.setAccessibleName("Session " + title)
        row.clicked.connect(
            lambda _=False, s=session, t=title, c=channel_name: window.session_pane.open(
                s, t, window.session_contexts[s], c
            )
        )
        layout.addWidget(row)
    window.session_rows.setVisible(bool(window.session_titles))


def sync_following(window):
    """Messages that arrive in the source channel reach a session that follows it."""
    pane = window.session_pane
    if pane.isHidden() or not pane.context or pane.context.channel_id != window.channel_id:
        return
    messages, _, _ = _rows(window)
    for message in messages:
        if message["id"] not in window.session_seen:
            window.session_seen.add(message["id"])
            pane.on_message(message)


def install(window):
    window.session_contexts = {}
    window.session_titles = {}
    window.pending_pinned = ()
    window.session_seen = set()

    def open_review():
        studio = getattr(window, "build_dialog", None)
        if studio is not None:
            window.open_review_panel(studio)

    window.session_pane.review_requested.connect(open_review)
    from PySide6.QtCore import QTimer

    window.session_sync = QTimer(window)
    window.session_sync.setInterval(1000)
    window.session_sync.timeout.connect(lambda: sync_following(window))
    window.session_sync.start()
    window.hand_off = lambda message_id, to="agent": hand_off(window, message_id, to)
    window.messages.action_requested.connect(
        lambda action, identifier: (
            window.hand_off(identifier, action.removeprefix("hand-"))
            if action.startswith("hand-")
            else open_session(window, identifier)
            if action == "open-session"
            else None
        )
    )
