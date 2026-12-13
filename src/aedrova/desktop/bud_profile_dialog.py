"""A Bud's profile: who it is, what it is responsible for, how it asks, and what it is doing.

Everything shown is read from the server and every change is sent straight back with one
PUT, so the same profile shows on every computer. Only owners and admins can change it;
everyone else reads the same words without any controls.
"""

from datetime import UTC, datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QPlainTextEdit,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop import bud_monitor_dialog as daily
from aedrova.desktop.bud_task_view import Call, state_text
from aedrova.desktop.controls import AppDialog
from aedrova.desktop.dialogs import button, label
from aedrova.dots.roles import NAMES, ROLES, purpose_from
from aedrova.dots.tasks import TERMINAL

LIMIT = 600  # characters the service takes for the responsibilities
TASKS_SHOWN = 5
ACTIVITY_SHOWN = 8
TITLE_LIMIT = 80
STYLES = {
    "ask_consequential": "Ask me before consequential actions",
    "ask_writes": "Ask me before every change.",
}
CONSEQUENTIAL_NOTE = "Sending, publishing, deleting and money always ask."
UNAVAILABLE = "This Bud’s profile isn’t available. It may have been removed from the workspace."
NOT_ALLOWED = "Only workspace owners and admins can change this profile."
TOO_LONG = "Keep responsibilities under 600 characters."
FALLBACK = {
    "load": "Couldn’t load this profile. Try again.",
    "save": "Couldn’t save the profile. Try again.",
}
# Sentences the service gives for a request it checked; anything else reads as the fallback.
SPOKEN = frozenset({400, 409, 422})
# The connector client's own calm sentences for a slow or unreachable service.
REACH = ("The Bud connector service is taking longer", "Could not reach the Bud connector service")
SECTION_FAILED = {
    "tasks": "Couldn’t load the work in progress.",
    "activity": "Couldn’t load recent activity.",
    "daily": "Couldn’t load the daily update.",
}
MONTHS = daily.MONTHS


def local_now():
    return datetime.now().astimezone()


def one_line(text):
    return " ".join(str(text or "").split())


def shortened(text, limit=TITLE_LIMIT):
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def calm(error, status):
    """The service's own sentence when it is one meant for people, else None: never a raw
    error, a server failure (5xx), a rate limit or the AI client's authorization sentence."""
    text = daily.plain(error)
    if not text:
        return None
    if status in SPOKEN:
        return text
    if status is None and not hasattr(error, "status") and text.startswith(REACH):
        return text
    return None


def role_label(role):
    """The current label for a saved role ("Navigator"), or "" when the Bud has no role."""
    prefix = str(role or "").split(" · ", 1)[0].strip().lower()
    return ROLES[prefix][0] if prefix in ROLES else ""


def app_rows(connections):
    """The Bud's apps as (name, reason) pairs, from the connections the app already has."""
    rows = []
    for connection in connections or ():
        if not isinstance(connection, dict) or not connection.get("provider"):
            continue
        status = connection.get("status")
        if status not in ("Connected", "Error"):
            continue
        provider = str(connection["provider"])
        name = daily.source_name(provider, one_line(connection.get("resource")))
        if status == "Error":
            reason = "Reconnect " + NAMES.get(provider, provider.title()) + " in Configure"
        elif connection.get("actions") == "reconnect":
            reason = "Reconnect to allow actions"
        else:
            reason = None
        rows.append((name, reason))
    return rows


def task_line(task):
    title = shortened(one_line(task.get("title") or task.get("request")) or "Untitled task")
    state = state_text(task.get("state"), task.get("error"))
    return title + " · " + state if state else title


def when_done(created, now):
    """When an entry was recorded, in the person's own time: "Today at 2:00 PM", "Dec 4".

    The service sends epoch seconds; ISO text is read too."""
    try:
        if isinstance(created, bool):
            return ""
        if isinstance(created, int | float):
            moment = datetime.fromtimestamp(created, tz=UTC)
        else:
            moment = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
        moment = moment.astimezone(now.tzinfo)
    except (TypeError, ValueError, OverflowError, OSError):
        return ""
    days = (now.date() - moment.date()).days
    if days == 0:
        return "Today at " + daily.clock_text(moment)
    if days == 1:
        return "Yesterday at " + daily.clock_text(moment)
    return f"{MONTHS[moment.month - 1]} {moment.day}"


def activity_line(item, now):
    summary = shortened(one_line(item.get("summary")), 160) or "Activity"
    when = when_done(item.get("created"), now) if item.get("created") else ""
    return summary + " · " + when if when else summary


class BudProfileDialog(AppDialog):
    def __init__(self, parent, bud, workspace, profiles, tasks, monitors):
        super().__init__(parent)
        self.bud, self.workspace = dict(bud), workspace
        self.profiles, self.tasks, self.monitors = profiles, tasks, monitors
        self.name = one_line(self.bud.get("name")) or "This Bud"
        self.profile, self.can_edit = None, False
        self.loaded = self.busy = self.closed = False
        self.pending, self.jobs = set(), []
        self.monitor_dialog = None
        self.app_lines, self.daily_lines, self.task_lines, self.activity_lines = [], [], [], []
        self.setWindowTitle("Aedrova · " + self.name)
        self.setMinimumSize(480, 520)
        self.resize(560, 820)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        heading = QVBoxLayout()
        heading.setSpacing(2)
        self.name_line = label(self.name, "title")
        self.role_line = label(role_label(self.bud.get("role")), "muted")
        self.role_line.setVisible(bool(self.role_line.text()))
        self.description = label(one_line(purpose_from(self.bud.get("role"))), wrap=True)
        self.description.setVisible(bool(self.description.text()))
        self.description.setContentsMargins(0, 6, 0, 0)
        heading.addWidget(self.name_line)
        heading.addWidget(self.role_line)
        heading.addWidget(self.description)
        layout.addLayout(heading)

        scroll = QScrollArea()
        scroll.setObjectName("BudProfile")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        body = QWidget()
        body.setObjectName("BudProfileBody")
        body.setAutoFillBackground(False)
        self.sections = QVBoxLayout(body)
        self.sections.setContentsMargins(0, 4, 16, 4)
        self.sections.setSpacing(24)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        # Responsibilities: a text box for owners and admins, the same words for everyone else.
        column = self.section("Responsibilities")
        self.responsibilities = QPlainTextEdit()
        self.responsibilities.setObjectName("ProfileBio")
        self.responsibilities.setAccessibleName("What " + self.name + " is responsible for")
        self.responsibilities.setPlaceholderText(
            "For example: keep the release on track and review every pull request"
        )
        self.responsibilities.setTabChangesFocus(True)
        self.responsibilities.setFixedHeight(96)
        self.responsibilities.textChanged.connect(self.counted)
        self.responsibilities_text = label("", wrap=True)
        self.responsibilities_text.setAccessibleName("Responsibilities")
        self.responsibilities_text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        column.addWidget(self.responsibilities)
        column.addWidget(self.responsibilities_text)

        column = self.section("Working style")
        self.ask_consequential = QRadioButton(STYLES["ask_consequential"])
        self.ask_writes = QRadioButton(STYLES["ask_writes"])
        self.style_group = QButtonGroup(self)
        self.style_group.addButton(self.ask_consequential)
        self.style_group.addButton(self.ask_writes)
        self.ask_consequential.setChecked(True)
        self.consequential_note = label(CONSEQUENTIAL_NOTE, "muted", wrap=True)
        self.ask_consequential.setAccessibleDescription(CONSEQUENTIAL_NOTE)
        self.style_text = label("", wrap=True)
        self.style_text.setAccessibleName("Working style")
        column.addWidget(self.ask_consequential)
        column.addWidget(self.style_text)
        column.addWidget(self.consequential_note)
        column.addSpacing(4)
        column.addWidget(self.ask_writes)
        self.edit_note = label("Only workspace owners and admins can change this.", "muted")
        self.edit_note.hide()
        column.addSpacing(4)
        column.addWidget(self.edit_note)

        self.apps = self.section("Apps")

        column = self.section("Daily update")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.daily_line = label("", wrap=True)
        self.daily_line.setAccessibleName("Daily update status")
        self.daily_button = button("Daily update", self.name + "’s daily update", "outline")
        self.daily_button.clicked.connect(self.open_daily_update)
        row.addWidget(self.daily_line, 1)
        row.addWidget(self.daily_button, 0, Qt.AlignmentFlag.AlignVCenter)
        column.addLayout(row)

        self.work = self.section("Work in progress")
        self.activity = self.section("Recent activity")
        self.sections.addStretch()

        self.status = label("", "muted", wrap=True)
        self.status.setAccessibleName("Profile status")
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.retry = button("Retry", "Load the profile again", "outline")
        self.retry.clicked.connect(self.load)
        self.retry.hide()
        close = button("Close", role="outline")
        close.clicked.connect(self.reject)
        self.save = button("Save", "Save " + self.name + "’s profile", "primary")
        self.save.clicked.connect(self.save_changes)
        actions.addWidget(self.retry)
        actions.addStretch()
        actions.addWidget(close)
        actions.addWidget(self.save)
        layout.addLayout(actions)

        self.finished.connect(self.shutdown)
        self.show_apps()
        self.show_profile()
        self.load()

    def section(self, title):
        column = QVBoxLayout()
        column.setSpacing(8)
        column.addWidget(label(title, "section"))
        self.sections.addLayout(column)
        return column

    # Talking to the server, off the GUI thread.

    def perform(self, operation, done):
        """Run one request in the background. `done` gets {"value"}, or "failed" with the
        error and its HTTP "status". Nothing is delivered after closing."""

        def work():
            try:
                return {"value": operation()}
            except Exception as error:  # noqa: BLE001 - shown as a plain sentence
                return {"failed": True, "error": error, "status": getattr(error, "status", None)}

        call = Call(work)
        self.jobs.append(call)

        def finished(result):
            if call in self.jobs:
                self.jobs.remove(call)
            if not self.closed:
                done(result["value"])

        call.signals.result.connect(finished)
        from aedrova.desktop.jobs import start as start_job

        start_job(call)

    def load(self):
        """The profile, then each section on its own: one slow section never holds the rest."""
        if self.busy:
            return
        profiles, workspace, dot = self.profiles, self.workspace, self.bud["id"]
        self.busy = True
        self.retry.hide()
        self.set_status("")
        self.refresh()

        def loaded(result):
            self.busy = False
            if result.get("failed"):
                self.retry.show()
                self.set_status(self.refusal("load", result), error=True)
            else:
                self.loaded = True
                self.show_profile(result["value"])
            self.refresh()

        self.perform(lambda: profiles.get(workspace, dot), loaded)
        self.load_tasks()
        self.load_daily()
        self.load_activity()

    def load_section(self, name, operation, show):
        self.pending.add(name)

        def answered(result):
            self.pending.discard(name)
            if result.get("failed"):
                show(None)
            else:
                show(result["value"])

        self.perform(operation, answered)

    def load_tasks(self):
        tasks, workspace, dot = self.tasks, self.workspace, self.bud["id"]
        self.load_section("tasks", lambda: tasks.listing(workspace, dot), self.show_tasks)

    def load_daily(self, *_):
        if self.closed:
            return
        monitors, workspace, dot = self.monitors, self.workspace, self.bud["id"]
        self.load_section("daily", lambda: monitors.listing(workspace, dot), self.show_daily)

    def load_activity(self):
        profiles, workspace, dot = self.profiles, self.workspace, self.bud["id"]
        self.load_section("activity", lambda: profiles.activity(workspace, dot), self.show_activity)

    def refusal(self, kind, result):
        status = result.get("status")
        if status == 404:
            return UNAVAILABLE
        if status == 403:
            return NOT_ALLOWED
        return calm(result.get("error"), status) or FALLBACK[kind]

    # What the dialog shows.

    def show_profile(self, answer=None):
        if answer is not None:
            self.profile = dict((answer or {}).get("profile") or {})
            self.can_edit = (answer or {}).get("can_edit") is True
        profile = self.profile or {}
        text = str(profile.get("responsibilities") or "")
        style = profile.get("style") if profile.get("style") in STYLES else "ask_consequential"
        self.responsibilities.setPlainText(text)
        self.responsibilities.setReadOnly(not self.can_edit)
        self.responsibilities_text.setText(text.strip() or "No responsibilities written yet.")
        (self.ask_writes if style == "ask_writes" else self.ask_consequential).setChecked(True)
        self.style_text.setText(STYLES[style])
        self.refresh()

    def show_lines(self, column, lines, texts, role=""):
        for line in lines:
            column.removeWidget(line)
            line.deleteLater()
        lines.clear()
        for text, line_role in texts:
            line = label(text, line_role or role, wrap=True)
            if line_role == "muted":
                line.setContentsMargins(0, 0, 0, 4)
            column.addWidget(line)
            lines.append(line)

    def show_apps(self):
        texts = []
        for name, reason in app_rows(self.bud.get("connections")):
            texts.append((name, ""))
            if reason:
                texts.append((reason, "muted"))
        self.show_lines(self.apps, self.app_lines, texts or [("No apps connected yet.", "muted")])

    def show_daily(self, items):
        if items is None:
            text = SECTION_FAILED["daily"]
        else:
            mine = next((i for i in items if i.get("mine") is True), None)
            if mine is None:
                text = "No daily update yet."
            else:
                text = daily.next_text(mine, daily.local_now(), daily.system_timezone())
        self.daily_line.setText(text)

    def show_tasks(self, items):
        if items is None:
            texts = [(SECTION_FAILED["tasks"], "muted")]
        else:
            open_tasks = [t for t in items if t.get("state") not in TERMINAL][:TASKS_SHOWN]
            texts = [(task_line(t), "") for t in open_tasks] or [("Nothing in progress.", "muted")]
        self.show_lines(self.work, self.task_lines, texts)

    def show_activity(self, items):
        if items is None:
            texts = [(SECTION_FAILED["activity"], "muted")]
        else:
            now = local_now()
            texts = [(activity_line(i, now), "") for i in items[:ACTIVITY_SHOWN]]
            texts = texts or [("No activity yet.", "muted")]
        self.show_lines(self.activity, self.activity_lines, texts)

    def refresh(self):
        editable = self.loaded and self.can_edit
        self.responsibilities.setVisible(editable)
        self.responsibilities_text.setVisible(self.loaded and not self.can_edit)
        self.ask_consequential.setVisible(editable)
        self.ask_writes.setVisible(editable)
        self.style_text.setVisible(self.loaded and not self.can_edit)
        # Under a choice, the note lines up with the choice's words.
        self.consequential_note.setContentsMargins(27 if editable else 0, 0, 0, 0)
        self.consequential_note.setVisible(
            self.loaded and (editable or self.style_text.text() == STYLES["ask_consequential"])
        )
        self.edit_note.setVisible(self.loaded and not self.can_edit)
        self.save.setVisible(editable)
        self.save.setEnabled(not self.busy and len(self.typed()) <= LIMIT)
        for widget in (self.responsibilities, self.ask_consequential, self.ask_writes):
            widget.setEnabled(not self.busy)

    def typed(self):
        return self.responsibilities.toPlainText().strip()

    def set_status(self, text, *, error=False):
        self.status.setText(text)
        role = "error" if error else "muted"
        if self.status.property("role") != role:
            self.status.setProperty("role", role)
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)

    def counted(self):
        if len(self.typed()) > LIMIT:
            self.set_status(TOO_LONG, error=True)
        elif self.status.text() == TOO_LONG:
            self.set_status("")
        self.refresh()

    # Saving: one PUT with the text and the chosen style.

    def chosen_style(self):
        return "ask_writes" if self.ask_writes.isChecked() else "ask_consequential"

    def save_changes(self):
        if self.busy or not self.loaded or not self.can_edit:
            return
        text = self.typed()
        if len(text) > LIMIT:
            return
        profiles, workspace, dot = self.profiles, self.workspace, self.bud["id"]
        style = self.chosen_style()
        self.busy = True
        self.set_status("")
        self.refresh()

        def saved(result):
            self.busy = False
            if result.get("failed"):
                if result.get("status") == 403:
                    # Read-only from now on, keeping what the person typed so it isn't lost.
                    self.can_edit = False
                    self.responsibilities_text.setText(text or "No responsibilities written yet.")
                self.set_status(self.refusal("save", result), error=True)
            else:
                self.show_profile(result["value"])
                self.set_status("Saved.")
            self.refresh()

        self.perform(lambda: profiles.save(workspace, dot, text, style), saved)

    # The daily update has its own dialog; the profile only shows its status.

    def open_daily_update(self):
        from aedrova.desktop.bud_monitor_dialog import BudMonitorDialog

        existing = self.monitor_dialog
        if existing is not None and not existing.closed:
            existing.raise_()
            existing.activateWindow()
            return
        self.monitor_dialog = BudMonitorDialog(
            self, self.bud, self.workspace, self.monitors, self.tasks
        )
        self.monitor_dialog.finished.connect(self.load_daily)
        self.monitor_dialog.open()

    def shutdown(self, *_):
        if self.closed:
            return
        self.closed = True
        if self.monitor_dialog is not None and not self.monitor_dialog.closed:
            self.monitor_dialog.reject()
