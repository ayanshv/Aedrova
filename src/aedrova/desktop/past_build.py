"""One earlier build, read as a chat on the Build page: how it ended and what to do next.

The request and the outcome come from the run ledger. The agent's answer comes from the
conversation the build was asked in, so nothing extra is stored and access still applies.
"""

import json
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from aedrova.agents.context import authorize
from aedrova.agents.requests import visible
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.execution import STATE_WORDS, RunActions, execution_queue, offers
from aedrova.desktop.plain_errors import plain_error

ANSWERED = ("completed", "needs_review", "failed")  # these end when their answer is posted
FINISHED = ("completed", "needs_review")
GRACE = 60  # seconds the answer may be saved after the build is marked finished


def answer(rows, run):
    """The reply that ended this run, or nothing when none falls inside it."""
    if run["state"] not in ANSWERED:
        return ""
    found = []
    for row in rows:
        try:
            at = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError):
            continue
        if run["created"] <= at <= run["updated"] + GRACE:
            found.append((abs(at - run["updated"]), row["body"]))
    return min(found)[1] if found else ""


class PastBuild(RunActions, QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.queue = None
        self.row = None
        self.studio = None  # the review opened from here
        self.fetched = set()
        self.history = {}
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        self.status = label("", "muted")
        self.details = label("", "muted", wrap=True)
        column.addWidget(self.status)
        column.addWidget(self.details)
        column.addSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.review = button("Review changes", role="outline")
        self.retry = button("Start fresh attempt", role="outline")
        self.folder = button("Open saved files", role="outline")
        self.cancel = button("Cancel queued", role="outline")
        for control, act in (
            (self.review, self.review_result),
            (self.retry, self.resume),
            (self.folder, self.open_folder),
            (self.cancel, self.cancel_selected),
        ):
            control.clicked.connect(act)
            row.addWidget(control)
        row.addStretch(1)
        column.addLayout(row)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)
        self.hide()

    def open(self, run_id):
        """Show this run. False when it is not one of this person's builds here."""
        window = self.page.window_ref
        self.queue = execution_queue(window)
        self.user, self.workspace = self.queue.identity(), window.workspace_id
        self.studio = None
        self.fetched.clear()
        self.history.clear()
        self.row = {"id": run_id}
        self.row = self.selected() if self.valid() else None
        if self.row is None:
            return False
        self.show()
        self.timer.start()
        return True

    def close_run(self):
        self.timer.stop()
        self.row = self.studio = None
        self.history.clear()
        self.status.clear()
        self.details.clear()
        self.hide()

    def valid(self):
        window = self.page.window_ref
        try:
            if self.user != self.queue.identity() or self.workspace != window.workspace_id:
                return False
            self.allowed = authorize(window.account_dialog.snapshot, self.workspace, self.user)
            return True
        except (PermissionError, AttributeError):
            return False

    def selected(self):
        rows = self.queue.ledger.rows(self.user, self.workspace)
        return next((r for r in rows if r["id"] == self.row["id"]), None)

    def refresh(self):
        if self.row is None:
            return
        row = self.selected() if self.valid() else None
        if row is None:
            self.page.show_home()
            return
        self.row = row
        if self.queue.active and self.queue.active[0] == row["id"]:
            self.page.follow(row["task"])
            return
        when = datetime.fromtimestamp(row["updated"])
        words = STATE_WORDS.get(row["state"], row["state"].capitalize())
        self.status.setText(f"{words} \u00b7 {when:%b} {when.day}")
        said = self.reply(row)
        lines = []
        if row.get("summary"):
            count, added, removed, files = json.loads(row["summary"])
            if count:
                noun = "file" if count == 1 else "files"
                lines.append(f"{count} {noun} changed \u00b7 +{added} \u2212{removed}")
                lines.append(", ".join(str(name) for name in files[:12]))
        if row.get("problem") and not said:
            lines.append(plain_error(row["problem"]))
        self.details.setText("\n".join(lines))
        self.details.setVisible(bool(lines))
        rows = visible(json.loads(row.get("requests") or "[]"), self.allowed)
        self.page.why.show_rows(rows, "done" if row["state"] in FINISHED else "stopped")
        can = offers(self.queue, row)
        self.retry.setText(can["retry"])
        for control, name in (
            (self.retry, "retry"),
            (self.review, "review"),
            (self.folder, "folder"),
            (self.cancel, "cancel"),
        ):
            control.setVisible(bool(can[name]))
        self.page.show_past(row["task"], said)

    def reply(self, row):
        channel = json.loads(row["settings"]).get("origin_channel")
        connected = self.page.window_ref.connected
        if not channel or channel not in self.allowed or not connected:
            return ""
        rows = list(connected.agent_replies.get((self.workspace, channel), ()))
        for key, saved in connected.saved_agent_replies.items():
            if key[:2] == (self.workspace, channel):
                rows.extend(saved)
        rows.extend(self.history.get(channel, ()))
        said = answer(rows, row)
        if not said and row["state"] in ANSWERED and channel not in self.fetched:
            self.fetched.add(channel)
            self.fetch(channel)
        return said

    def fetch(self, channel):
        """A channel not opened yet this session has not loaded its replies."""
        connected = self.page.window_ref.connected
        service, run, workspace = connected.account.service, self.row["id"], self.workspace
        if not hasattr(service, "agent_reply_history"):
            return

        def read():
            try:
                return service.agent_reply_history(workspace, channel)
            except Exception:
                return []

        def loaded(rows):
            if self.row is not None and self.row["id"] == run:
                self.history[channel] = rows or []
                self.refresh()

        connected.enqueue(("past-build-reply", run), read, loaded)

    def resume(self):
        before = self.queue.active
        super().resume()
        if self.row is not None and self.queue.active and self.queue.active is not before:
            self.page.follow(self.row["task"])  # a fresh attempt has its own id

    def show_review(self, studio):
        self.studio = studio
        studio.open_review_panel(preview=True)
        self.page.place_side()
