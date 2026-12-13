"""Real Agent and Bud events, turned into notifications at the moment they happen.

Each function is called from the place in the app where the event already occurs. Tool calls,
step updates and progress lines are deliberately absent: only outcomes and moments that need
the person become notifications.
"""

from __future__ import annotations

from uuid import uuid4

from aedrova.desktop.notifications import emit
from aedrova.notifications.model import Destination

FIRST_LINE = 300


def first_line(text, limit=FIRST_LINE):
    for line in str(text or "").splitlines():
        line = line.strip().strip("#*_ ").strip()
        if line:
            return line[:limit]
    return ""


def agent_name(dialog):
    bud = getattr(dialog, "bud", None)
    if bud:
        return bud.get("name") or "Bud"
    teammate = getattr(dialog, "teammate", None)
    if teammate:
        return teammate.get("config", {}).get("name") or "Agent"
    return "Agent"


def build_place(dialog):
    window = dialog.window
    channel = getattr(window, "activity_channel", None) or getattr(dialog, "origin_channel", None)
    return Destination(workspace_id=dialog.workspace, channel_id=channel or None)


def build_needs_approval(dialog, request):
    name = agent_name(dialog)
    tool = str((request or {}).get("tool") or "an action")
    emit(
        dialog.window,
        "ai.needs_approval",
        key=f"approval:{uuid4()}",
        title=f"{name} needs your approval",
        body=f"Allow {tool}? Open Aedrova to review it.",
        source=name,
        workspace_id=dialog.workspace,
        destination=build_place(dialog),
    )


def build_needs_answer(dialog, question):
    name = agent_name(dialog)
    text = question.get("question") if isinstance(question, dict) else question
    emit(
        dialog.window,
        "ai.needs_input",
        key=f"question:{uuid4()}",
        title=f"{name} has a question",
        body=first_line(text) or "Answer it to continue the build.",
        source=name,
        workspace_id=dialog.workspace,
        destination=build_place(dialog),
    )


def build_outcome(dialog, plan, result, *, idle=False, cancelled=False):
    """A build or plan ended. Cancelling is the person's own action, so it stays quiet."""
    if cancelled or getattr(dialog, "invalidated", False):
        return
    name = agent_name(dialog)
    key = f"build:{getattr(dialog, 'run_id', None) or uuid4()}:{dialog.generation}"
    place = build_place(dialog)
    common = dict(source=name, workspace_id=dialog.workspace, destination=place)
    if not result.get("ok"):
        emit(
            dialog.window,
            "ai.error",
            key=key + ":error",
            title=f"{name} stopped before finishing",
            body=first_line(result.get("text")) or "Open Aedrova to see what happened.",
            **common,
        )
        return
    if idle and result.get("verification") != "blocked":
        emit(
            dialog.window,
            "ai.error",
            key=key + ":idle",
            title="Nothing was built",
            body=f"{name} made no changes. Review the last attempt in Builds.",
            **common,
        )
        return
    if plan:
        if result.get("question") or getattr(dialog, "background_run", False):
            return  # a question is announced on its own; a background plan continues
        emit(
            dialog.window,
            "ai.needs_input",
            key=key + ":plan",
            title="Plan ready for your review",
            body="Approve it to start the build.",
            **common,
        )
        return
    if result.get("verification"):
        from aedrova.agents.checks import STATUS

        passed = result["verification"] == "passed"
        emit(
            dialog.window,
            "ai.build_done" if passed else "ai.needs_input",
            key=key + ":checks",
            title=STATUS[result["verification"]],
            body="Review the local changes.",
            **common,
        )
        return
    commands = result.get("commands") or []
    passed = sum(c.get("state") == "passed" for c in commands)
    failed = sum(c.get("state") == "failed" for c in commands)
    if commands:
        checks = f"{passed} passed · {failed} failed"
        body = f"Checks: {checks}. Review the changes."
    else:
        body = "Review the changes."
    emit(
        dialog.window,
        "ai.build_done",
        key=key + ":done",
        title=f"{name} finished the build" + (" · checks failed" if failed else ""),
        body=body,
        priority="important" if failed else None,
        **common,
    )


def agent_reply(window, workspace, channel, parent, text, author, *, successful=True):
    """The central Agent (or a Bud answering in a channel) finished replying."""
    destination = Destination(
        workspace_id=workspace, channel_id=channel or None, thread_id=parent or None
    )
    name = author or "Agent"
    if not successful:
        emit(
            window,
            "ai.error",
            key=f"reply:{uuid4()}:error",
            title=f"{name} couldn’t finish replying",
            body=first_line(text) or "Open the conversation to try again.",
            source=name,
            workspace_id=workspace,
            destination=destination,
        )
        return
    emit(
        window,
        "ai.task_done",
        key=f"reply:{uuid4()}",
        title=f"{name} replied",
        body=first_line(text),
        source=name,
        workspace_id=workspace,
        destination=destination,
    )


BUD_STATES = {
    "awaiting_approval": ("bud.needs_attention", "{name} needs your approval"),
    "blocked": ("bud.needs_attention", "{name} is blocked"),
    "failed": ("bud.issue", "{name} couldn’t finish a task"),
}


def bud_task_state(window, bud, task, state):
    """A Bud task the person is following changed state.

    Finished tasks are announced by the server when the Bud posts its answer, so every
    device hears about them even with the chat closed. Only states that need the person
    are announced here.
    """
    if state not in BUD_STATES or not task:
        return
    kind, title = BUD_STATES[state]
    name = bud.get("name") or "Bud"
    body = task.get("error") if state in ("blocked", "failed") else ""
    emit(
        window,
        kind,
        key=f"bud-task:{task.get('id')}:{state}",
        title=title.format(name=name),
        body=first_line(body) or "Open the Bud’s chat to continue.",
        source=name,
        workspace_id=bud.get("workspace_id"),
        destination=Destination(
            workspace_id=bud.get("workspace_id"),
            bud_id=bud.get("id"),
            task_id=str(task.get("id") or "") or None,
        ),
    )
