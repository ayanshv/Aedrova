"""A Bud task's live state inside the private chat: one line, finished steps and approvals.

Every line shown here comes from a server state. Nothing animates without one, and the
state line only changes when the server reports a different state.
"""

from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget
from shiboken6 import isValid

from aedrova.desktop.agent_stream import ActivityRow
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.jobs import deliver
from aedrova.dots.tasks import TERMINAL, task_gone

POLL_INTERVAL = 2000
MAX_BACKOFF = 30000
LOST = "Couldn’t follow this task."


def retry_delay(interval, failures):
    """Wait twice as long after each failed refresh in a row, up to 30 seconds."""
    return min(interval * 2**failures, MAX_BACKOFF)


def state_text(state, error=None):
    reason = " ".join(str(error or "").split())
    if state in ("assigned", "planning", "running"):
        return "Working on it"
    if state == "awaiting_approval":
        return "Waiting for your approval"
    if state == "blocked":
        return "Blocked: " + reason if reason else "Blocked"
    if state == "completed":
        return "Done"
    if state == "cancelled":
        return "Stopped"
    if state == "failed":
        return "Couldn’t finish: " + reason if reason else "Couldn’t finish"
    return ""


def step_text(step):
    """A finished step's summary, with a web link to what it made when there is one."""
    summary = str(step.get("summary") or step.get("tool") or "").strip()
    ref = str(step.get("external_ref") or "").strip()
    try:
        link = urlsplit(ref).scheme == "https" and bool(urlsplit(ref).hostname)
    except ValueError:
        link = False
    if link:
        summary = summary.removesuffix(": " + ref).removesuffix(ref).strip() or "Done"
        summary += " · [" + ref + "](" + ref + ")"
    if step.get("state") == "failed":
        summary = "Didn’t complete · " + summary
    return summary


class CallSignals(QObject):
    result = Signal(object)


class Call(QRunnable):
    def __init__(self, operation):
        super().__init__()
        self.operation, self.signals = operation, CallSignals()

    def run(self):
        try:
            result = {"value": self.operation()}
        except Exception as error:
            result = {"error": str(error), "gone": task_gone(error)}
        deliver(self.signals.result, result)


class BudTaskView(QWidget):
    changed = Signal(str)
    finished = Signal(dict)
    # Emitted once when following ends: a terminal state, blocked, or a task we can't follow.
    settled_signal = Signal(dict)

    def __init__(self, tasks, task, bud, *, interval=POLL_INTERVAL, parent=None):
        super().__init__(parent)
        self.tasks, self.task, self.bud = tasks, dict(task), dict(bud)
        self.interval = interval
        self.state = None
        self.terminal = False
        self.settled = False
        self.lost = False
        self.failures = 0
        self.closed = False
        self.deciding = False
        self.calls = []
        self.step_rows, self.shown_steps = [], set()
        self.character_config = None
        if self.bud.get("id"):
            from aedrova.desktop.dots import shelf_rows

            self.character_config = shelf_rows([self.bud])[0]["config"]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.steps = QVBoxLayout()
        self.steps.setSpacing(4)
        layout.addLayout(self.steps)
        self.state_line = label("", "muted", wrap=True)
        self.state_line.setContentsMargins(28, 0, 20, 0)
        self.state_line.setAccessibleName(self.bud.get("name", "Bud") + " task state")
        layout.addWidget(self.state_line)
        self.approval_card = QFrame()
        self.approval_card.setObjectName("AgentCardPanel")
        card = QVBoxLayout(self.approval_card)
        card.setContentsMargins(16, 14, 16, 14)
        card.setSpacing(10)
        self.preview = label("", wrap=True)
        self.preview.setAccessibleName("Action waiting for your approval")
        card.addWidget(self.preview)
        actions = QHBoxLayout()
        self.approve = button("Approve", "Approve this action", "primary")
        self.approve.clicked.connect(lambda: self.decide(True))
        self.decline = button("Not now", "Don’t take this action", "outline")
        self.decline.clicked.connect(lambda: self.decide(False))
        actions.addWidget(self.approve)
        actions.addWidget(self.decline)
        actions.addStretch()
        card.addLayout(actions)
        self.approval_card.hide()
        holder = QHBoxLayout()
        holder.setContentsMargins(74, 0, 20, 4)
        holder.addWidget(self.approval_card)
        layout.addLayout(holder)
        self.note = label("", "muted", wrap=True)
        self.note.setContentsMargins(28, 0, 20, 0)
        self.note.hide()
        layout.addWidget(self.note)
        self.approval = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.poll)
        self.apply({"task": self.task, "steps": [], "approval": None})
        if not self.settled:
            self.timer.start(self.interval)

    def cancellable(self):
        return not self.closed and not self.terminal and not self.lost

    def run(self, operation, done):
        call = Call(operation)
        self.calls.append(call)

        def finished(result):
            if call in self.calls:
                self.calls.remove(call)
            # The view can be destroyed with its window while a call is in flight.
            if not self.closed and isValid(self):
                done(result)

        call.signals.result.connect(finished)
        QThreadPool.globalInstance().start(call)

    def poll(self):
        if self.closed or self.settled:
            return
        task_id = self.task["id"]
        self.run(lambda: self.tasks.get(task_id), self.polled)

    def polled(self, result):
        if self.settled:
            return
        if result.get("gone"):
            self.lose()
            return
        if "error" in result:
            self.failures += 1
            self.note.setText("Couldn’t refresh. Trying again.")
            self.note.show()
            self.timer.start(retry_delay(self.interval, self.failures))
            return
        self.failures = 0
        self.note.hide()
        self.apply(result["value"])
        if not self.settled and not self.closed:
            self.timer.start(self.interval)

    def lose(self):
        """The service says this task is gone or not ours to see; stop following it."""
        self.lost = True
        self.note.hide()
        self.approval = None
        self.approval_card.hide()
        self.state_line.setText(LOST)
        self.settle()

    def settle(self):
        self.timer.stop()
        if not self.settled:
            self.settled = True
            self.settled_signal.emit(dict(self.task))

    def apply(self, detail):
        task = detail.get("task") or {}
        self.task.update(task)
        for step in detail.get("steps") or []:
            key = step.get("seq")
            if step.get("state") not in ("done", "failed") or key in self.shown_steps:
                continue
            self.shown_steps.add(key)
            row = ActivityRow(
                step_text(step),
                author=self.bud.get("name", "Bud"),
                character_config=self.character_config,
            )
            self.step_rows.append(row)
            self.steps.addWidget(row)
        approval = detail.get("approval")
        state = self.task.get("state")
        if state == "awaiting_approval" and approval and approval.get("id"):
            self.approval = approval
            self.preview.setText(str(approval.get("preview") or ""))
            self.approval_card.show()
        else:
            self.approval = None
            self.approval_card.hide()
        self.approve.setEnabled(not self.deciding)
        self.decline.setEnabled(not self.deciding)
        if state != self.state:
            self.state = state
            self.state_line.setText(state_text(state, self.task.get("error")))
            self.changed.emit(state)
        if state in TERMINAL and not self.terminal:
            self.terminal = True
            self.timer.stop()
            self.finished.emit(dict(self.task))
        if state in TERMINAL or state == "blocked":
            # Slice 1: a blocked task needs the person, so following stops here too.
            self.settle()

    def decide(self, approve):
        if not self.approval or self.deciding or self.closed or self.lost:
            return
        approval_id = self.approval["id"]
        self.deciding = True
        self.approve.setEnabled(False)
        self.decline.setEnabled(False)

        def done(result):
            self.deciding = False
            if result.get("gone"):
                self.lose()
                return
            if "error" in result:
                self.note.setText(result["error"] or "Couldn’t send your answer. Try again.")
                self.note.show()
                self.approve.setEnabled(True)
                self.decline.setEnabled(True)
                return
            self.note.hide()
            self.apply(result["value"])

        self.run(lambda: self.tasks.decide(approval_id, approve), done)

    def cancel(self, done=None):
        """Ask the server to stop this task. The line changes once the server says so."""
        if not self.cancellable():
            return
        task_id = self.task["id"]

        def stopped(result):
            if result.get("gone"):
                self.lose()
            elif "error" in result:
                self.note.setText(result["error"] or "Couldn’t stop this task. Try again.")
                self.note.show()
            else:
                self.note.hide()
                self.apply(result["value"])
            if done:
                done(result)

        self.run(lambda: self.tasks.cancel(task_id), stopped)

    def stop(self):
        """Stop following the task, for example when the chat closes. The task keeps running."""
        self.closed = True
        self.timer.stop()
