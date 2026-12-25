"""Point a run at one channel message with “Build on this”."""

from aedrova.agents.session_context import ContextItem


def agent_prefix(window):
    """How a plain sentence typed in Build is addressed to the workspace agent."""
    preferences = window.account_dialog.snapshot.get("agent_preferences", [])
    nickname = next(
        (p["nickname"] for p in preferences if p["workspace_id"] == window.workspace_id), "Aedrova"
    )
    return "@" + nickname


def build_on(window, message_id):
    """Open Build with this message as the thing to work from. Nothing runs until you send."""
    anchor = window._local_message(message_id)
    if not anchor or window.channel.direct:
        return
    item = ContextItem(
        "message",
        anchor.id,
        window.channel_id,
        f"Build on this · {anchor.author}",
        anchor.body.strip(),  # the whole message, not a shortened preview
        float(anchor.sequence),
    )
    window.set_mode("build")
    window.build_page.set_reference(window.workspace_id, item)


def take_pinned(window):
    """The reference for the run being started. A later, unrelated run gets none."""
    items = getattr(window, "pending_pinned", ())
    window.pending_pinned = ()
    return items


def install(window):
    window.pending_pinned = ()
    window.build_on = lambda message_id: build_on(window, message_id)
    for view in (window.messages, window.thread_messages):
        view.action_requested.connect(
            lambda action, identifier: window.build_on(identifier) if action == "build-on" else None
        )
