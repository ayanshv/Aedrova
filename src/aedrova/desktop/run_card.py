"""A run as one quiet line in the thread: state, steps, files, clock. Click to see the steps.

It reads the RunTimeline the agent stream keeps, which is built only from lines the runtime
reported, so the card never shows work that did not happen. Collapsed it is one line; expanded
it lists the latest steps and the files changed, in place, without leaving the conversation.
"""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

STATE_WORDS = {
    "idle": "No run yet",
    "running": "Working",
    "done": "Finished",
    "failed": "Failed",
    "stopped": "Stopped",
}
STEP_WORDS = {
    "running": "",
    "done": "",
    "failed": "Failed",
    "waiting": "Needs you",
    "stopped": "Stopped",
}
SHOWN_STEPS = 8


def clock(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    minutes, rest = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {rest:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"


def summary(timeline, named=True):
    """The collapsed line, from the run's own record. Empty while nothing has happened.

    Unnamed leaves out the state and clock, for a page whose live line already shows them."""
    if not timeline.steps:
        return ""
    word = "Needs you" if timeline.waiting() else STATE_WORDS.get(timeline.state, timeline.state)
    steps = len(timeline.steps)
    parts = [word] if named else []
    parts += [f"{steps} step{'s' if steps != 1 else ''}"]
    failed = sum(1 for step in timeline.steps if step.state == "failed")
    if failed:
        parts.append(f"{failed} failed")
    files = len(timeline.changes)
    if files:
        parts.append(f"{files} file{'s' if files != 1 else ''}")
    if timeline.started and named:
        parts.append(clock(timeline.elapsed()))
    return " \u00b7 ".join(parts)


class RunCard(QFrame):
    changed = Signal()
    quiet = False

    def __init__(self, timeline, parent=None):
        super().__init__(parent)
        self.timeline = timeline
        self.setObjectName("RunCardRow")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(74, 2, 20, 8)  # the text column of an agent row
        self.frame = QFrame()
        self.frame.setObjectName("RunCard")
        outer.addWidget(self.frame)
        column = QVBoxLayout(self.frame)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.head = QPushButton()
        self.head.setObjectName("RunCardHead")
        self.head.setCheckable(True)
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.setFixedHeight(28)
        self.head.setToolTip("Show or hide the steps")
        row = QHBoxLayout(self.head)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(8)
        self.text = QLabel()
        self.arrow = QLabel("\u203a")
        for part in (self.text, self.arrow):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            part.setStyleSheet("background:transparent;")
        self.arrow.setProperty("role", "muted")
        row.addWidget(self.text, 1)
        row.addWidget(self.arrow)
        column.addWidget(self.head)
        self.body = QFrame()
        self.body.setObjectName("RunCardBody")
        self.lines = QVBoxLayout(self.body)
        self.lines.setContentsMargins(10, 4, 10, 8)
        self.lines.setSpacing(3)
        self.body.hide()
        column.addWidget(self.body)
        self.head.toggled.connect(self.expand)
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self.refresh)
        timeline.changed.connect(self.refresh)
        self.refresh()

    def expand(self, expanded):
        self.arrow.setText("\u2304" if expanded else "\u203a")
        self.body.setVisible(expanded)
        self.refresh()
        self.changed.emit()

    def refresh(self):
        live = self.timeline.state == "running" and not self.timeline.waiting()
        text = summary(self.timeline, named=not (self.quiet and live))
        self.text.setText(text)
        self.head.setAccessibleName(text)
        self.setVisible(bool(text))
        running = self.timeline.state == "running"
        if running and not self.tick.isActive():
            self.tick.start()
        elif not running:
            self.tick.stop()
        if not self.body.isHidden():
            self.fill()

    def fill(self):
        while self.lines.count():
            part = self.lines.takeAt(0).widget()
            if part is not None:
                part.deleteLater()
        steps = self.timeline.steps
        if len(steps) > SHOWN_STEPS:
            self.lines.addWidget(self.line(f"{len(steps) - SHOWN_STEPS} earlier steps", ""))
        for step in steps[-SHOWN_STEPS:]:
            word = STEP_WORDS.get(step.state, step.state)
            self.lines.addWidget(self.line(step.title, word))
        for path, change in list(self.timeline.changes.items())[:6]:
            counts = f"+{change.get('added', 0)} \u2212{change.get('removed', 0)}"
            self.lines.addWidget(self.line(path, counts, muted_title=False))

    def line(self, title, tail, muted_title=True):
        row = QFrame()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        left = QLabel(title if len(title) <= 80 else title[:79] + "\u2026")
        left.setProperty("role", "muted" if muted_title else "")
        right = QLabel(tail)
        right.setProperty("role", "muted")
        layout.addWidget(left, 1)
        layout.addWidget(right)
        return row
