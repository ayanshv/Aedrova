"""Agents in the sidebar: what your builds are doing, ordered by what needs you.

It reads the run ledger that Build queue uses. A run that waits on you comes first, then runs in
progress, then the latest finished one. A row is the task and one word of status; the only colour
is the accent on "Needs you". Clicking a row opens that run in the build queue.
"""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

WAITING = ("paused", "needs_review", "interrupted")
ACTIVE = ("running", "queued")
FINISHED = ("completed", "failed", "cancelled")
STATUS = {
    "running": "Working",
    "queued": "Queued",
    "paused": "Needs you",
    "needs_review": "Review",
    "interrupted": "Stopped",
    "completed": "Done",
    "failed": "Failed",
    "cancelled": "Cancelled",
}
FINISHED_LIMIT = 2
SHOWN_LIMIT = 6


def ordered(rows):
    """Waiting runs first, then active, then the newest finished, each newest first."""
    result = []
    for states, limit in ((WAITING, None), (ACTIVE, None), (FINISHED, FINISHED_LIMIT)):
        group = [r for r in rows if r.get("state") in states]
        group.sort(key=lambda r: r.get("updated", 0), reverse=True)
        result.extend(group if limit is None else group[:limit])
    return result[:SHOWN_LIMIT]


def short_task(task, limit=21):
    line = " ".join(str(task).split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "\u2026"


class AgentRuns(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.setObjectName("AgentRuns")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(1)
        self.signature = None
        self.hide()
        self.timer = QTimer(self)
        self.timer.setInterval(3000)
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    def rows(self):
        window = self.window_
        user = window.current_user() if hasattr(window, "current_user") else None
        if not user:
            return []
        queue = getattr(window, "execution_queue", None)  # never start one just to look
        if queue is None:
            return []
        try:
            return queue.ledger.rows(str(user.id), window.workspace_id)
        except Exception:  # a busy or closing ledger: show nothing this time
            return []

    def poll(self):
        if self.window_.isVisible():
            self.sync(self.rows())

    def sync(self, rows):
        runs = ordered(rows)
        theme = self.window_.theme
        signature = (tuple((r["id"], r["state"], r["task"]) for r in runs), theme.name)
        if signature == self.signature:
            return
        self.signature = signature
        while self.column.count():
            part = self.column.takeAt(0).widget()
            if part is not None:
                part.deleteLater()
        self.setVisible(bool(runs))
        if not runs:
            return
        heading = QLabel("Agents")
        heading.setProperty("role", "section")
        heading.setContentsMargins(10, 0, 0, 2)
        self.column.addWidget(heading)
        for run in runs:
            self.column.addWidget(self.row(run, theme))

    def row(self, run, theme):
        control = QPushButton()
        control.setObjectName("AgentRunRow")
        control.setCursor(Qt.CursorShape.PointingHandCursor)
        control.setFixedHeight(28)
        word = STATUS.get(run["state"], run["state"])
        control.setAccessibleName(f"{short_task(run['task'])}. {word}.")
        control.setToolTip(f"{run['task']}\n{word}")
        inner = QHBoxLayout(control)
        inner.setContentsMargins(10, 0, 6, 0)
        inner.setSpacing(8)
        text = QLabel(short_task(run["task"]))
        status = QLabel(word)
        needs = run["state"] in WAITING and run["state"] != "interrupted"
        color = theme.accent_text if needs else theme.muted
        status.setStyleSheet(f"color:{color}; font-size:11px; background:transparent;")
        for part in (text, status):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        text.setStyleSheet("background:transparent; font-size:13px;")
        inner.addWidget(text, 1)
        inner.addWidget(status)
        control.clicked.connect(lambda _=False, r=run["id"]: self.open_run(r))
        return control

    def open_run(self, run_id):
        from aedrova.desktop.execution import execution_queue

        execution_queue(self.window_).show_history(selected_run=run_id)
