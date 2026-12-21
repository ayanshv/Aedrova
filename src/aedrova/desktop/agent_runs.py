"""Agents in the sidebar: what your builds are doing, ordered by what needs you.

It reads the run ledger that Build queue uses. A run that waits on you comes first, then runs in
progress, then the latest finished one. A row is the task and one word of status; the only colour
is the accent on "Needs you". Clicking a row opens that run in the build queue.
"""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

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
SHOWN_LIMIT = 4


def ordered(rows, limit=SHOWN_LIMIT):
    """Waiting runs first, then active, then the newest finished, each newest first."""
    result = []
    for states, cap in ((WAITING, None), (ACTIVE, None), (FINISHED, FINISHED_LIMIT)):
        group = [r for r in rows if r.get("state") in states]
        group.sort(key=lambda r: r.get("updated", 0), reverse=True)
        result.extend(group if cap is None else group[:cap])
    return result[:limit]


def short_task(task, limit=60):
    line = " ".join(str(task).split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "\u2026"


class ElidedLabel(QLabel):
    """One line that shortens to the room it has, so two similar names stay distinguishable."""

    def __init__(self, text):
        super().__init__()
        self.full = text
        self.setMinimumWidth(40)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def fit(self):
        shown = self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideMiddle, self.width())
        if shown != self.text():
            self.setText(shown)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.fit()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.fit()


class AgentRuns(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.setObjectName("AgentRuns")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 14, 0, 0)  # the gap above exists only while shown
        self.column.setSpacing(2)
        self.signature = None
        self.last_rows = []
        self.limit = None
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

    def refit(self):
        """The window changed size: try the full list again."""
        self.limit = None
        self.sync(self.last_rows)

    HEADING = 24  # the "Agents" label and the gap under it
    GAPS = 16  # the gap above the section and the layout gap next to it

    def room(self):
        """How many rows fit above the lists without crowding them (0 when none do).

        Measured with this section hidden, then each row costs a known height, so a stale
        layout can never over-promise.
        """
        side = self.window_.sidebar
        if not side.isVisible():
            return SHOWN_LIMIT
        was = self.isVisible()
        self.hide()
        side.layout().invalidate()
        side.layout().activate()
        base = side.layout().minimumSize().height()
        self.setVisible(was)
        spare = side.height() - base - self.HEADING - self.GAPS
        return max(0, min(SHOWN_LIMIT, (spare + 2) // 42))

    def sync(self, rows):
        self.last_rows = rows
        theme = self.window_.theme
        candidates = ordered(rows)
        if candidates and self.limit is None:
            self.limit = self.room()
        count = min(len(candidates), SHOWN_LIMIT if self.limit is None else self.limit)
        if count == 0 and candidates and candidates[0]["state"] in WAITING:
            count = 1  # something waits on you: that is never the row to drop
        self.build(candidates[:count], theme)

    def build(self, runs, theme):
        signature = (tuple((r["id"], r["state"], r["task"]) for r in runs), theme.name)
        if signature == self.signature:
            return
        self.signature = signature
        while self.column.count():
            part = self.column.takeAt(0).widget()
            if part is not None:
                part.hide()
                part.setParent(None)
                part.deleteLater()
        self.setVisible(bool(runs))
        if not runs:
            return
        heading = QLabel("Agents")
        heading.setProperty("role", "section")
        heading.setContentsMargins(10, 0, 0, 4)
        self.column.addWidget(heading)
        for run in runs:
            self.column.addWidget(self.row(run, theme))

    def row(self, run, theme):
        control = QPushButton()
        control.setObjectName("AgentRunRow")
        control.setCursor(Qt.CursorShape.PointingHandCursor)
        control.setFixedHeight(40)
        word = STATUS.get(run["state"], run["state"])
        control.setAccessibleName(f"{short_task(run['task'])}. {word}.")
        control.setToolTip(f"{run['task']}\n{word}")
        inner = QVBoxLayout(control)
        inner.setContentsMargins(10, 4, 8, 4)
        inner.setSpacing(0)
        text = ElidedLabel(" ".join(str(run["task"]).split()))
        font = text.font()
        font.setPixelSize(14)
        text.setFont(font)
        text.setStyleSheet(f"background:transparent; color:{theme.text};")
        needs = run["state"] in WAITING and run["state"] != "interrupted"
        failed = run["state"] == "failed"
        color = theme.accent_text if needs else ("#D4474F" if failed else theme.secondary)
        if theme.name == "dark":
            color = theme.link if needs else ("#FF8A92" if failed else theme.secondary)
        status = QLabel(f"\u25cf  {word}")
        status.setStyleSheet(f"color:{color}; font-size:12px; background:transparent;")
        for part in (text, status):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        inner.addWidget(text)
        inner.addWidget(status)
        control.clicked.connect(lambda _=False, r=run["id"]: self.open_run(r))
        return control

    def open_run(self, run_id):
        from aedrova.desktop.execution import execution_queue

        execution_queue(self.window_).show_history(selected_run=run_id)
