"""A Bud task's live state inside the private chat: one line, finished steps and approvals.

Every line shown here comes from a server state. Nothing animates without one, and the
state line only changes when the server reports a different state.
"""

import webbrowser
from datetime import UTC, datetime
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget
from shiboken6 import isValid

from aedrova.desktop.agent_stream import ActivityRow
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.google_cards import GoogleFileCard
from aedrova.desktop.jobs import deliver, owns_signals
from aedrova.dots.tasks import TERMINAL, task_gone

POLL_INTERVAL = 2000
MAX_BACKOFF = 30000
LOST = "Couldn’t follow this task."
WAITING = "waiting_for_children"
MAX_PARTS = 4
NAME_LIMIT = 40
NOT_STARTED_AFTER = 60  # seconds a task may sit unclaimed before the line says so


def waited_seconds(created_at, now=None):
    """Seconds since an ISO time, 0 when it is missing or unreadable."""
    try:
        then = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
    except ValueError:
        return 0
    if then.tzinfo is None:
        then = then.replace(tzinfo=UTC)
    return max(0, int(((now or datetime.now(UTC)) - then).total_seconds()))


def retry_delay(interval, failures):
    """Wait twice as long after each failed refresh in a row, up to 30 seconds."""
    return min(interval * 2**failures, MAX_BACKOFF)


def state_text(state, error=None, *, waited=0, bud=""):
    reason = " ".join(str(error or "").split())
    if state == "assigned" and waited >= NOT_STARTED_AFTER:
        return (bud + " has not started yet") if bud else "Has not started yet"
    if state in ("assigned", "planning", "running"):
        return "Working on it"
    if state == "waiting_for_app":
        return "Waiting for Aedrova to open"
    if state == "awaiting_approval":
        return "Waiting for your approval"
    if state == WAITING:
        return "Waiting"
    if state == "blocked":
        return "Blocked: " + reason if reason else "Blocked"
    if state == "completed":
        return "Done"
    if state == "cancelled":
        return "Stopped"
    if state == "failed":
        return "Couldn’t finish: " + reason if reason else "Couldn’t finish"
    return ""


def part_name(child):
    """A delegated part is named for its Bud, or its title once that Bud is gone."""
    return " ".join(str(child.get("name") or child.get("title") or "Part").split())


def waiting_text(children):
    """Waiting for the parts still open, named in order; at most four names."""
    children = [c for c in children if isinstance(c, dict)]
    open_parts = [c for c in children if c.get("state") not in TERMINAL] or children
    names = list(dict.fromkeys(part_name(c) for c in open_parts))
    if not names:
        return "Waiting"
    shown, more = names[:MAX_PARTS], len(names) - MAX_PARTS
    if more > 0:
        return "Waiting for " + ", ".join(shown) + " and " + str(more) + " more"
    if len(shown) == 1:
        return "Waiting for " + shown[0]
    return "Waiting for " + ", ".join(shown[:-1]) + " and " + shown[-1]


def part_approval(approval, task_id):
    """True when the approval belongs to one of this task's delegated parts."""
    owner = approval.get("task")
    return bool(owner) and owner != task_id


def approval_shown(state, approval, task_id):
    """The card shows the task's own pending approval, or a part's while the task waits."""
    if not isinstance(approval, dict) or not approval.get("id"):
        return False
    if state == "awaiting_approval":
        return True
    return state == WAITING and part_approval(approval, task_id)


def approval_text(approval, task_id):
    """The action to approve; a part's approval says which Bud is asking."""
    preview = str(approval.get("preview") or "")
    if not part_approval(approval, task_id):
        return preview
    name = " ".join(str(approval.get("name") or "").split()) or "A Bud"
    if len(name) > NAME_LIMIT:
        name = name[:NAME_LIMIT] + "…"
    return name + " wants to: " + preview


def handoff_request(handoff, heading):
    """The hand-off request, with its context under a short heading when there is any."""
    request = str(handoff.get("request") or "").strip()
    context = str(handoff.get("context") or "").strip()
    return request + "\n\n" + heading + "\n" + context if context else request


def google_link(url):
    """The address to open when it is a Google Docs, Slides or Sheets one, else None.

    Only such an address opens from a card; the card's url is data from the website."""
    try:
        parts = urlsplit(str(url or ""))
        ok = (
            parts.scheme == "https"
            and parts.hostname == "docs.google.com"
            and not (parts.username or parts.password or parts.port)
        )
    except ValueError:
        return None
    return parts.geturl() if ok else None


def clean_cards(value, limit=4):
    """The file cards of a saved reply: only Google addresses, at most four, never an error."""
    if not isinstance(value, list):
        return []
    return [c for c in value if isinstance(c, dict) and google_link(c.get("url"))][:limit]


def card_of(value):
    """The Google file card a step or an approval carries, or None for today's text."""
    card = value.get("card") if isinstance(value, dict) else None
    return card if isinstance(card, dict) and card else None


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


@owns_signals()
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
    # Hand-offs only ask; the chat opens the build dialog or the other Bud's chat, prefilled.
    build_requested = Signal(str)
    ask_requested = Signal(str, str)
    # A card in the view grew or shrank (an image loaded or failed, an approval settled).
    layout_changed = Signal()

    def __init__(self, tasks, task, bud, *, interval=POLL_INTERVAL, workspace=None, parent=None):
        super().__init__(parent)
        self.tasks, self.task, self.bud = tasks, dict(task), dict(bud)
        self.workspace = workspace or self.task.get("workspace") or self.bud.get("workspace_id")
        self.interval = interval
        self.only_when_visible = False  # a view in the message area polls only while shown
        self.state = None
        self.terminal = False
        self.settled = False
        self.lost = False
        self.failures = 0
        self.closed = False
        self.deciding = False
        self.calls = []
        self.step_rows, self.shown_steps = [], set()
        # Google file cards: finished steps' and decided approvals', in the order they came.
        self.step_cards = []
        # The pending approval's card, shown in place of the text preview, and its approval id.
        self.approval_view, self.approval_view_id = None, None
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
        self.parts = QVBoxLayout()
        self.parts.setContentsMargins(40, 0, 20, 0)
        self.parts.setSpacing(2)
        self.part_rows = []
        layout.addLayout(self.parts)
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
        self.approval_cards = QVBoxLayout()
        self.approval_cards.setContentsMargins(74, 0, 20, 4)
        layout.addLayout(self.approval_cards)
        self.note = label("", "muted", wrap=True)
        self.note.setContentsMargins(28, 0, 20, 0)
        self.note.hide()
        layout.addWidget(self.note)
        self.handoff_note = label("", "muted", wrap=True)
        self.handoff_note.setContentsMargins(28, 0, 20, 0)
        self.handoff_note.hide()
        layout.addWidget(self.handoff_note)
        self.handoff_button = button("Build with Aedrova", role="outline")
        self.handoff_button.clicked.connect(self.hand_off)
        self.handoff_button.hide()
        handoff = QHBoxLayout()
        handoff.setContentsMargins(28, 0, 20, 4)
        handoff.addWidget(self.handoff_button)
        handoff.addStretch()
        layout.addLayout(handoff)
        self.handoff = None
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
        if self.only_when_visible and not self.isVisible():
            self.timer.start(self.interval)  # nobody is looking: ask again later, ask nothing now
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
        self.drop_card()
        self.show_parts([])
        self.handoff = None
        self.handoff_button.hide()
        self.handoff_note.hide()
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
            card = card_of(step) if step.get("state") == "done" else None
            if card is not None:
                self.add_step_card(self.make_card(card, self.bud.get("name", "Bud")))
                continue
            row = ActivityRow(
                step_text(step),
                author=self.bud.get("name", "Bud"),
                character_config=self.character_config,
            )
            self.step_rows.append(row)
            self.steps.addWidget(row)
        approval = detail.get("approval")
        state = self.task.get("state")
        if approval_shown(state, approval, self.task.get("id")):
            self.approval = approval
            card = card_of(approval)
            if card is None:
                self.retire_card()
                self.preview.setText(approval_text(approval, self.task.get("id")))
                self.approval_card.show()
            else:
                self.approval_card.hide()
                self.show_card(approval, card)
        else:
            self.approval = None
            self.approval_card.hide()
            self.retire_card()
        self.approve.setEnabled(not self.deciding)
        self.decline.setEnabled(not self.deciding)
        children = detail.get("children")
        if state == WAITING and isinstance(children, list):
            self.show_parts(children)
            self.state_line.setText(waiting_text(children))
        elif state != WAITING:
            self.show_parts([])
        if state != self.state:
            self.state = state
            if state != WAITING or not isinstance(children, list):
                self.state_line.setText(self.state_copy(state))
            self.changed.emit(state)
        elif state == "assigned":
            self.state_line.setText(self.state_copy(state))  # the minute may have passed
        if state == "waiting_for_app":
            self.state_line.setText(
                "Using the browser" if self.task.get("device_online") else state_text(state)
            )
        self.show_handoff(state)
        if state in TERMINAL and not self.terminal:
            self.terminal = True
            self.timer.stop()
            self.finished.emit(dict(self.task))
        if state in TERMINAL or state == "blocked":
            # Slice 1: a blocked task needs the person, so following stops here too.
            self.settle()

    def state_copy(self, state):
        return state_text(
            state,
            self.task.get("error"),
            waited=waited_seconds(self.task.get("created_at")),
            bud=self.bud.get("name", ""),
        )

    def make_card(self, card, bud_name, *, approval=False):
        tasks, workspace = self.tasks, self.workspace
        view = GoogleFileCard(
            card,
            load=lambda file_id, slide: tasks.preview_image(workspace, file_id, slide),
            bud_name=bud_name,
            approval=approval,
        )
        view.open_requested.connect(self.open_file)
        view.changed.connect(self.layout_changed)
        return view

    def add_step_card(self, card):
        """A card joins the finished steps, at the same indent as a step's row."""
        self.step_cards.append(card)
        holder = QWidget()
        box = QHBoxLayout(holder)
        box.setContentsMargins(74, 2, 20, 10)
        box.addWidget(card)
        box.addStretch(1)
        self.steps.addWidget(holder)
        self.layout_changed.emit()

    def show_card(self, approval, card):
        """The approval's card, built once per approval and kept across polls."""
        approval_id = approval.get("id")
        if self.approval_view is not None and self.approval_view_id == approval_id:
            return
        self.retire_card()
        task_id = self.task.get("id")
        bud_name = self.bud.get("name", "Bud")
        if part_approval(approval, task_id):
            bud_name = " ".join(str(approval.get("name") or "").split()) or "A Bud"
        view = self.make_card(card, bud_name, approval=True)
        view.decided.connect(lambda approve, v=view: self.card_decided(v, approve))
        self.approval_view, self.approval_view_id = view, approval_id
        self.approval_cards.addWidget(view)
        self.layout_changed.emit()

    def card_decided(self, view, approve):
        if view is not self.approval_view:
            return
        if not self.decide(approve, card=view):
            view.reopen()

    def retire_card(self):
        """The approval is no longer pending. A card whose answer was accepted here stays as a
        quiet line among the steps; one still waiting on its answer, or answered elsewhere,
        leaves."""
        view = self.approval_view
        if view is None:
            return
        if not view.settled:
            self.drop_card()
            return
        self.approval_view, self.approval_view_id = None, None
        self.approval_cards.removeWidget(view)
        self.add_step_card(view)

    def drop_card(self):
        view = self.approval_view
        self.approval_view, self.approval_view_id = None, None
        if view is not None:
            self.approval_cards.removeWidget(view)
            view.hide()
            view.deleteLater()
            self.layout_changed.emit()

    def open_file(self, url):
        link = google_link(url)
        if link:
            webbrowser.open(link)

    def show_parts(self, children):
        """One row per delegated part with its state, at most four, updated as polls arrive."""
        children = [c for c in children if isinstance(c, dict)][:MAX_PARTS]
        while len(self.part_rows) < len(children):
            row = label("", "muted", wrap=True)
            self.part_rows.append(row)
            self.parts.addWidget(row)
        for row, child in zip(self.part_rows, children, strict=False):
            row.setText(part_name(child) + " · " + state_text(child.get("state")))
            row.setAccessibleName(part_name(child) + " part state")
            row.show()
        for row in self.part_rows[len(children) :]:
            row.hide()

    def visible_parts(self):
        return [row for row in self.part_rows if not row.isHidden()]

    def show_handoff(self, state):
        """A finished task's hand-off: a button to Aedrova or a Bud, or a note when it can't."""
        handoff = self.task.get("handoff")
        target = handoff.get("target") if isinstance(handoff, dict) else None
        name = " ".join(str(self.task.get("handoff_name") or "").split())
        note = " ".join(str(self.task.get("handoff_note") or "").split())
        done = state == "completed" and not self.lost and isinstance(handoff, dict)
        if done and target == "main":
            self.handoff_button.setText("Build with Aedrova")
            self.handoff_button.setAccessibleName("Open the build dialog with this request")
        elif done and target and name:
            shown = name if len(name) <= NAME_LIMIT else name[:NAME_LIMIT] + "…"
            self.handoff_button.setText("Ask " + shown.replace("&", "&&"))
            self.handoff_button.setAccessibleName("Open " + name + " with this request")
        else:
            target = None
        self.handoff = handoff if target else None
        self.handoff_button.setVisible(bool(target))
        self.handoff_note.setText(note if done and not target else "")
        self.handoff_note.setVisible(bool(done and not target and note))

    def hand_off(self):
        handoff = self.handoff
        if not handoff or self.closed:
            return
        if handoff.get("target") == "main":
            self.build_requested.emit(handoff_request(handoff, "Context:"))
        else:
            heading = "From " + self.bud.get("name", "Bud") + ":"
            self.ask_requested.emit(str(handoff["target"]), handoff_request(handoff, heading))

    def decide(self, approve, *, card=None):
        """Send the person's answer. A Google card settles once the answer is accepted and comes
        back undecided if it isn't. False when nothing was sent."""
        if not self.approval or self.deciding or self.closed or self.lost:
            return False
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
                if card is not None and card is self.approval_view and isValid(card):
                    card.reopen()  # a card retired meanwhile stays gone
                return
            self.note.hide()
            if card is not None and card is self.approval_view and isValid(card):
                card.settle(approve)
            value = result["value"] or {}
            if (value.get("task") or {}).get("id", self.task["id"]) != self.task["id"]:
                # A part's approval answers with the part's detail; refresh this task instead.
                self.approval = None
                self.approval_card.hide()
                self.retire_card()
                if not self.settled:
                    self.timer.start(0)
                return
            self.apply(value)

        self.run(lambda: self.tasks.decide(approval_id, approve), done)
        return True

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
