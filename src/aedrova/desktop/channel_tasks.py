"""The line above a message box that shows a Bud's task started from a channel mention.

Everyone who can read the conversation sees one short line. The person who asked, and
admins, get the task's own view instead, with its steps and the buttons that act on it.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from shiboken6 import isValid

from aedrova.desktop.bud_task_view import NOT_STARTED_AFTER, BudTaskView, waited_seconds
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.jobs import deliver, owns_signals

OPEN = frozenset({"queued", "working", "needs_approval", "needs_app"})
TASK_STATE = {
    "queued": "assigned",
    "working": "running",
    "needs_approval": "awaiting_approval",
    "needs_app": "waiting_for_app",
    "failed": "failed",
    "stopped": "cancelled",
}
INDENT = 28  # the left edge the task view's own state line draws at
LINE_REFRESH = 5000  # ms between checks of the clock for the "has not started" text
VIEW_POLL = 3000


def line_text(row, *, bud, person, now):
    """The one line everyone sees for a task row, or "" when nothing should show."""
    state = row.get("state")
    if state == "queued":
        waited = waited_seconds(row.get("created_at"), now)
        return bud + (
            " has not started yet" if waited >= NOT_STARTED_AFTER else " is working on it"
        )
    if state == "working":
        return bud + " is working on it"
    if state == "needs_approval":
        return "Waiting for " + person + " to approve"
    if state == "needs_app":
        return "Waiting for " + person + "’s computer"
    if state == "failed":
        return bud + " couldn’t finish"
    if state == "stopped":
        return "Stopped"
    return ""


@dataclass
class ChannelTaskContext:
    """What the strip needs to know about the person looking and the workspace."""

    user_id: str
    admin: bool
    people: dict
    buds: dict
    tasks: object
    workspace: str
    now: object = lambda: datetime.now(UTC)  # noqa: E731
    interval: int = VIEW_POLL
    extra: dict = field(default_factory=dict)


class RetrySignals(QObject):
    result = Signal(object)


@owns_signals()
class Retry(QRunnable):
    def __init__(self, operation):
        super().__init__()
        self.operation, self.signals = operation, RetrySignals()

    def run(self):
        try:
            result = {"value": self.operation()}
        except Exception as error:
            result = {"error": str(error) or "Try again in a moment."}
        deliver(self.signals.result, result)


class ChannelTaskStrip(QWidget):
    """Tasks of one conversation: the channel itself (thread=None) or one thread."""

    def __init__(self, *, thread=None, parent=None):
        super().__init__(parent)
        self.thread, self.context = thread, None
        self.entries = {}  # task id -> {"kind", "widget", "row", "line"}
        self.calls = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.box = layout
        self.timer = QTimer(self)
        self.timer.setInterval(LINE_REFRESH)
        self.timer.timeout.connect(self.tick)
        self.hide()

    @property
    def lines(self):
        return [e["line"] for e in self.entries.values() if e["line"] is not None]

    def line_texts(self):
        return [line.text() for line in self.lines if line.text()]

    def configure(self, context):
        self.context = context

    def deciding(self, row):
        c = self.context
        return bool(c and c.tasks) and (c.admin or str(row.get("author_id")) == str(c.user_id))

    def show_rows(self, rows, *, thread=None):
        """Draw the rows that belong to this conversation; drop what is no longer open."""
        parent = self.thread if thread is None else thread
        mine = [
            r
            for r in rows or []
            if self.context
            and r.get("task_id")
            and (r.get("parent_id") or None) == parent
            and r.get("state") in OPEN | {"failed", "stopped"}
        ]
        keep = {str(r["task_id"]) for r in mine}
        for task_id in [t for t in self.entries if t not in keep]:
            self.remove(task_id)
        for r in mine:
            self.draw(r)
        self.setVisible(bool(self.entries))
        self.timer.start() if self.entries else self.timer.stop()

    def draw(self, row):
        c, task_id = self.context, str(row["task_id"])
        kind = "view" if self.deciding(row) else "line"
        entry = self.entries.get(task_id)
        if entry and entry["kind"] != kind:
            self.remove(task_id)
            entry = None
        if entry is None:
            entry = self.build(row, kind)
            self.entries[task_id] = entry
            self.box.addWidget(entry["widget"])
        entry["row"] = row
        bud = c.buds.get(str(row.get("dot_id")), {})
        if entry["line"] is not None:
            entry["line"].setText(self.line_for(row, bud))
        if entry.get("again") is not None:
            entry["again"].setVisible(row.get("state") == "failed")

    def line_for(self, row, bud):
        c = self.context
        person = c.people.get(str(row.get("author_id")), "someone")
        return line_text(row, bud=bud.get("name") or "A Bud", person=person, now=c.now())

    def build(self, row, kind):
        c = self.context
        bud = c.buds.get(str(row.get("dot_id")), {})
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        entry = {"kind": kind, "widget": holder, "row": row, "line": None, "again": None}
        if kind == "line":
            line = label("", "muted", wrap=True)
            line.setAccessibleName((bud.get("name") or "Bud") + " task state")
            indent = QHBoxLayout()
            indent.setContentsMargins(INDENT, 2, 20, 2)
            indent.addWidget(line)
            box.addLayout(indent)
            entry["line"] = line
            return entry
        task = {
            "id": str(row["task_id"]),
            "state": TASK_STATE.get(row.get("state"), "assigned"),
            "created_at": row.get("created_at"),
        }
        view = BudTaskView(
            c.tasks,
            task,
            {**bud, "name": bud.get("name") or "Bud"},
            interval=c.interval,
            workspace=c.workspace,
        )
        view.only_when_visible = True
        box.addWidget(view)
        again = button("Try again", "Start this request again", "outline")
        again.clicked.connect(lambda _=False, t=str(row["task_id"]): self.retry(t))
        again.setVisible(row.get("state") == "failed")
        actions = QHBoxLayout()
        actions.setContentsMargins(INDENT, 0, 20, 4)
        actions.addWidget(again)
        actions.addStretch(1)
        box.addLayout(actions)
        entry.update(view=view, again=again)
        return entry

    def retry(self, task_id):
        entry, c = self.entries.get(task_id), self.context
        if not entry or not c:
            return
        row = entry["row"]
        bud = c.buds.get(str(row.get("dot_id")), {})
        from aedrova.desktop.dots import shelf_rows

        avatar = shelf_rows([bud])[0]["config"] if bud.get("name") else {}
        entry["again"].setEnabled(False)
        call = Retry(
            lambda: c.tasks.create_channel(
                c.workspace, str(row["dot_id"]), str(row["prompt_id"]), avatar
            )
        )
        self.calls.append(call)

        def done(result, button=entry["again"]):
            if call in self.calls:
                self.calls.remove(call)
            if isValid(button):
                button.setEnabled(True)

        call.signals.result.connect(done)
        QThreadPool.globalInstance().start(call)

    def tick(self):
        """Refresh the clock-based text. No network is used."""
        for entry in self.entries.values():
            if entry["line"] is not None:
                bud = self.context.buds.get(str(entry["row"].get("dot_id")), {})
                entry["line"].setText(self.line_for(entry["row"], bud))

    def remove(self, task_id):
        entry = self.entries.pop(task_id, None)
        if not entry:
            return
        view = entry.get("view")
        if view is not None:
            view.stop()
        self.box.removeWidget(entry["widget"])
        entry["widget"].hide()
        entry["widget"].setParent(None)
        entry["widget"].deleteLater()

    def clear(self):
        for task_id in list(self.entries):
            self.remove(task_id)
        self.timer.stop()
        self.hide()
