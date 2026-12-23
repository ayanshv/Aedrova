"""The Work, Files and People tabs of a signed-in workspace."""

import json
import time
from pathlib import PurePath

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

from aedrova.agents.context import authorize
from aedrova.desktop.dialogs import inset_group, label
from aedrova.desktop.empty_state import EmptySpot
from aedrova.desktop.tab_layout import (
    AFTER_SECTION,
    BEFORE_SECTION,
    CentredPanel,
    note,
    row,
    section,
    tab_page,
)

RECENT = 5  # the rest are one row away
TITLE_CHARS = 70
NAMES = 2  # file names shown before "+N"
STATES = {
    "queued": "Waiting",
    "running": "Running",
    "completed": "Completed",
    "failed": "Stopped with a problem",
    "cancelled": "Cancelled",
    "paused": "Paused",
    "interrupted": "Interrupted",
}


def ago(seconds):
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    return f"{int(seconds // 86400)} d ago"


def task_title(task):
    first = next(iter(task.strip().splitlines()), "Build")
    return first if len(first) <= TITLE_CHARS else first[: TITLE_CHARS - 1].rstrip() + "…"


def changed_files(saved):
    """'3 files: hints.py, quiz.py, +1 · +48 −7', or nothing when it was not recorded."""
    try:
        count, added, removed, paths = json.loads(saved)
    except (TypeError, ValueError):
        return ""
    if not count:
        return "No files changed"
    names = [PurePath(path).name for path in paths[:NAMES]]
    if count > len(names):
        names.append(f"+{count - len(names)}")
    noun = "file" if count == 1 else "files"
    return f"{count} {noun}: {', '.join(names)} · +{added} −{removed}"


class RecentBuilds(QWidget):
    """The latest builds from this computer, kept current while the tab is open."""

    def __init__(self, window):
        super().__init__()
        self.host = window
        self.shown = None
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(0)
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh)
        self.refresh()

    def rows(self):
        from aedrova.desktop.execution import execution_queue

        try:
            queue = execution_queue(self.host)
            user, workspace = queue.identity(), self.host.workspace_id
            authorize(self.host.account_dialog.snapshot, workspace, user)
        except (PermissionError, AttributeError):
            return []
        return queue.ledger.rows(user, workspace)[:RECENT]

    def refresh(self):
        values = [
            (
                r["id"],
                task_title(r["task"]),
                " · ".join(
                    part
                    for part in (
                        changed_files(r.get("summary")),
                        ago(time.time() - r["updated"]),
                    )
                    if part
                ),
                r["state"],
            )
            for r in self.rows()
        ]
        if values == self.shown:
            return  # unchanged: never rebuild under the pointer
        self.shown = values
        while self.column.count():
            widget = self.column.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.column.addWidget(label("Recent builds", "section"))
        self.column.addSpacing(AFTER_SECTION)
        if not values:
            words = label(
                "No builds yet. Start one above, or ask your agent in a conversation.",
                "muted",
                wrap=True,
            )
            spot = EmptySpot("builds", pieces=(words,))
            self.column.addWidget(spot, 0, Qt.AlignmentFlag.AlignLeft)
            self.column.addWidget(words)
            return
        group = QWidget()
        inner = QVBoxLayout(group)
        inner.setContentsMargins(0, 0, 0, 0)
        controls = []
        for identifier, title, detail, state in values:
            control = row("terminal", title, detail, lambda run=identifier: self.open(run))
            control.setProperty("build", True)
            control.set_status(
                STATES.get(state, state.capitalize()),
                {"completed": "good", "failed": "bad", "running": "live"}.get(state, "neutral"),
            )
            control.title.setTextFormat(Qt.TextFormat.PlainText)
            control.detail.setTextFormat(Qt.TextFormat.PlainText)
            control.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            controls.append(control)
        inner.addWidget(inset_group(controls))
        self.column.addWidget(group)

    def open(self, run_id):
        from aedrova.desktop.execution import execution_queue

        execution_queue(self.host).show_history(selected_run=run_id)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)


def work_page(window):
    from aedrova.desktop.build_evidence import SharedBuilds
    from aedrova.desktop.builds import open_build
    from aedrova.desktop.execution import execution_queue

    page, column = tab_page("Work", "Plans, builds and reviews from your team.")
    section(
        column,
        "",
        [
            row(
                "terminal",
                "Start a build",
                "Plan, code and test in a separate local copy",
                lambda: open_build(window),
                primary=True,
            )
        ],
    )
    column.addSpacing(BEFORE_SECTION)
    page.recent = RecentBuilds(window)
    column.addWidget(page.recent)
    section(
        column,
        "More",
        [
            row(
                "activity",
                "All builds and usage",
                "Resume, review or cancel any build",
                lambda: execution_queue(window).show_history(),
            ),
            row(
                "context",
                "Shared build evidence",
                "Reviews and receipts your team shared",
                lambda: SharedBuilds(window).show(),
            ),
        ],
    )
    note(column, "You can also mention your agent in a conversation to start a build.")
    column.addStretch(1)
    return page


def files_page(window, search=""):
    """The shared files themselves, with their search, in the tab."""
    from aedrova.desktop.collaboration import ChatPanel

    panel = ChatPanel(window.collaboration, "files")
    panel.setWindowFlags(Qt.WindowType.Widget)
    panel.setObjectName("ConversationFiles")
    panel.shown_once = True  # a tab, not an arriving window
    panel.search.setAccessibleName("Search files")
    panel.search.setPlaceholderText("Search files by name or message…")
    panel.search.setText(search)
    dress_panel(panel, "Files", "What your team has shared in conversations you can see.")
    layout = panel.layout()
    panel.empty_spot = EmptySpot("files", pieces=(panel.notice,))
    layout.insertWidget(
        layout.indexOf(panel.notice), panel.empty_spot, 0, Qt.AlignmentFlag.AlignLeft
    )
    panel.empty_spot.hide()  # shown only once the list is known to be empty
    layout.addStretch(0)  # holds everything at the top while the list is hidden
    return panel


def dress_panel(panel, title, subtitle):
    """Give an existing panel the same header, column and gaps as the other tabs."""
    layout = panel.layout()
    layout.itemAt(0).widget().hide()
    layout.setSpacing(0)
    layout.insertWidget(0, label(title, "heading"))
    layout.insertSpacing(1, 4)
    layout.insertWidget(2, label(subtitle, "muted", wrap=True))
    layout.insertSpacing(3, 24)
    layout.insertSpacing(layout.indexOf(panel.search) + 1, 12)
    panel.results.setSpacing(0)
    CentredPanel(panel)


def dress_people(panel):
    dress_panel(panel, "People", "Everyone in this conversation.")
