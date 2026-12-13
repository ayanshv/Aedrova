"""The Work step of Bud setup: what the Bud takes care of, how it asks, and what it watches.

One screen with two independent parts. The profile (responsibilities and working style) is
saved with one PUT, and only owners and admins see it. The daily update is created with one
POST when the person says Yes. A failure in one part never undoes the other: the person is
told which part failed and Finish becomes Try again for that part alone. Nothing is sent
until Finish, and Skip for now sends nothing.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop import clock_picker
from aedrova.desktop.bud_profile_dialog import CONSEQUENTIAL_NOTE, LIMIT, STYLES, calm, one_line
from aedrova.desktop.bud_task_view import Call
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.monitor_form import MonitorForm

PARTS = ("profile", "monitor")
COUNT_FROM = 500  # the responsibilities counter shows from here
# A daily update starts on, so it starts with something to watch; the person can change it.
DEFAULT_GOALS = "What changed, what needs attention and what comes next"
EXISTING = {"existing": True}  # a daily update the server already had (409)


def system_timezone():
    return clock_picker.system_timezone()


class BudWorkStep(QWidget):
    """`finished(result)` carries {"bud", "profile", "monitor"}: what the server saved, or None
    for a part that was not asked for or not saved; {"existing": True} as the monitor means the
    server already had this person's daily update. `skipped()` means nothing was sent."""

    finished = Signal(dict)
    skipped = Signal()
    changed = Signal()  # what Finish says or allows may have changed

    def __init__(
        self, bud, workspace, profiles, monitors, *, admin=False, embedded=False, parent=None
    ):
        super().__init__(parent)
        # Embedded in the Bud intro, the intro scrolls, titles and supplies Finish and Skip.
        self.embedded = embedded
        self.bud, self.workspace = dict(bud), workspace
        self.profiles, self.monitors = profiles, monitors
        self.admin = admin is True
        self.name = one_line(self.bud.get("name")) or "This Bud"
        self.busy = self.closed = self.done = False
        self.saved = {"profile": None, "monitor": None}
        self.state = {"profile": None, "monitor": None}  # None, "saved", "failed", "refused"
        self.errors = {}
        self.existing = False
        self.jobs = []
        # Background answers check this, not the widget: it may already be deleted.
        self.alive = alive = {"on": True}
        self.destroyed.connect(lambda *_: alive.update(on=False))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)
        scroll = QScrollArea()
        scroll.setObjectName("BudWork")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        body = QWidget()
        body.setObjectName("BudWorkBody")
        body.setAutoFillBackground(False)
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 16, 0)
        column.setSpacing(0)
        if embedded:
            column.setContentsMargins(0, 0, 0, 0)
            root.addWidget(body)
        else:
            scroll.setWidget(body)
            root.addWidget(scroll, 1)

        # What the Bud takes care of, and how it asks. Owners and admins only.
        self.heading = label("What should " + self.name + " take care of?", "title")
        self.responsibilities = QLineEdit()
        self.responsibilities.setAccessibleName("What " + self.name + " takes care of")
        self.responsibilities.setPlaceholderText(
            "For example: keep the release on track and review pull requests"
        )
        self.responsibilities.textChanged.connect(self.counted)
        self.responsibilities_counter = label("", "muted")
        self.responsibilities_counter.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.responsibilities_counter.hide()
        self.style_heading = label("Working style", "section")
        self.ask_consequential = QRadioButton(STYLES["ask_consequential"])
        self.ask_writes = QRadioButton(STYLES["ask_writes"])
        self.style_group = QButtonGroup(self)
        self.style_group.addButton(self.ask_consequential)
        self.style_group.addButton(self.ask_writes)
        self.ask_consequential.setChecked(True)
        self.ask_consequential.setAccessibleDescription(CONSEQUENTIAL_NOTE)
        self.consequential_note = label(CONSEQUENTIAL_NOTE, "muted", wrap=True)
        self.consequential_note.setContentsMargins(27, 0, 0, 0)
        self.profile_widgets = (
            self.heading,
            self.responsibilities,
            self.style_heading,
            self.ask_consequential,
            self.consequential_note,
            self.ask_writes,
        )
        self.profile_part = QWidget()
        part = QVBoxLayout(self.profile_part)
        part.setContentsMargins(0, 0, 0, 20)
        part.setSpacing(0)
        part.addWidget(self.heading)
        part.addSpacing(12)
        part.addWidget(self.responsibilities)
        part.addWidget(self.responsibilities_counter)
        part.addSpacing(16)
        part.addWidget(self.style_heading)
        part.addSpacing(8)
        part.addWidget(self.ask_consequential)
        part.addWidget(self.consequential_note)
        part.addSpacing(4)
        part.addWidget(self.ask_writes)
        column.addWidget(self.profile_part)

        # Anything to keep an eye on: Yes opens the same form as the Daily update dialog.
        self.watch_question = label(
            "Anything to keep an eye on?", "section" if self.admin else "title"
        )
        self.watch_note = label(
            self.name + " can post a short update in #general each day.", "muted", wrap=True
        )
        self.watch_yes = QRadioButton("Yes")
        self.watch_yes.setAccessibleName("Yes, post a daily update")
        self.watch_no = QRadioButton("No")
        self.watch_no.setAccessibleName("No daily update")
        self.watch_group = QButtonGroup(self)
        self.watch_group.addButton(self.watch_yes)
        self.watch_group.addButton(self.watch_no)
        self.watch_yes.setChecked(True)  # the daily update is on unless the person says No
        self.watch_yes.toggled.connect(self.watch_changed)
        choices = QHBoxLayout()
        choices.setSpacing(24)
        choices.addWidget(self.watch_yes)
        choices.addWidget(self.watch_no)
        choices.addStretch()
        column.addWidget(self.watch_question)
        column.addSpacing(4)
        column.addWidget(self.watch_note)
        column.addSpacing(8)
        column.addLayout(choices)
        self.form = MonitorForm(self.name, stacked=True)
        self.form.fill(None, self.bud.get("connections"), system_timezone())
        self.form.goals.setPlainText(DEFAULT_GOALS)
        self.form.edited.connect(self.refresh)
        self.form_gap = QWidget()
        self.form_gap.setFixedHeight(16)
        column.addWidget(self.form_gap)
        column.addWidget(self.form)
        column.addStretch()

        self.status = label("", "muted", wrap=True)
        self.status.setAccessibleName("Work step status")
        # The same right inset as the scrolling fields, so everything ends on one line.
        self.status.setContentsMargins(0, 0, 16, 0)
        root.addWidget(self.status)
        self.actions = actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 16, 0)
        actions.setSpacing(8)
        self.skip = button("Skip for now", "Skip this step for now", "outline")
        self.skip.clicked.connect(self.skip_step)
        self.finish = button("Finish", "Finish setting up " + self.name, "primary")
        self.finish.clicked.connect(self.finish_step)
        actions.addStretch()
        actions.addWidget(self.skip)
        actions.addWidget(self.finish)
        root.addLayout(actions)
        if embedded:
            self.status.setContentsMargins(0, 0, 0, 0)
            self.status.hide()  # shown only while it has something to say
            root.setSpacing(8)
            self.skip.hide()
            self.finish.hide()
        self.refresh()

    # What shows.

    def profile_shown(self):
        return self.admin and self.state["profile"] != "refused"

    def watching(self):
        return self.watch_yes.isChecked()

    def refresh(self):
        shown = self.profile_shown()
        self.profile_part.setVisible(shown)
        for widget in self.profile_widgets:
            widget.setVisible(shown)
        if self.embedded:
            # The intro's heading asks the question this part would title.
            self.heading.hide()
            self.watch_question.setVisible(shown)
        profile_open = not self.busy and self.state["profile"] != "saved"
        for widget in (self.responsibilities, self.ask_consequential, self.ask_writes):
            widget.setEnabled(profile_open)
        monitor_open = not self.busy and self.state["monitor"] != "saved"
        self.watch_yes.setEnabled(monitor_open)
        self.watch_no.setEnabled(monitor_open)
        self.form.setVisible(self.watching())
        self.form_gap.setVisible(self.watching())
        self.form.setEnabled(monitor_open)
        retry = any(state == "failed" for state in self.state.values())
        text = "Try again" if retry else "Finish"
        self.finish.setText(text)
        self.finish.setAccessibleName(text)
        too_long = (self.watching() and self.form.too_long()) or (
            self.profile_shown() and len(self.responsibilities.text().strip()) > LIMIT
        )
        self.finish.setEnabled(not self.busy and not self.done and not too_long)
        self.skip.setEnabled(not self.busy and not self.done)
        self.changed.emit()

    def counted(self):
        count = len(self.responsibilities.text().strip())  # as Finish counts it
        counter = self.responsibilities_counter
        counter.setVisible(count >= COUNT_FROM)
        counter.setText(f"{count} / {LIMIT}")
        role = "error" if count > LIMIT else "muted"
        if counter.property("role") != role:
            counter.setProperty("role", role)
            counter.style().unpolish(counter)
            counter.style().polish(counter)
        self.refresh()

    def watch_changed(self, on):
        self.refresh()
        if on:
            self.form.goals.setFocus()

    def set_status(self, text, *, error=False):
        self.status.setText(text)
        if self.embedded:
            self.status.setVisible(bool(text))
            self.changed.emit()
        role = "error" if error else "muted"
        if self.status.property("role") != role:
            self.status.setProperty("role", role)
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)

    def result(self):
        return {"bud": self.bud.get("id"), **self.saved}

    # Finish and Skip.

    def wanted(self):
        """The parts still to send: each one asked for and not yet saved or refused."""
        parts = []
        if self.profile_shown() and self.state["profile"] != "saved":
            parts.append("profile")
        if self.watching() and self.state["monitor"] != "saved":
            parts.append("monitor")
        return parts

    def finish_step(self):
        if self.busy or self.done:
            return
        parts = self.wanted()
        if "monitor" in parts:
            if not self.form.time_finished():
                self.set_status("Finish the time first.", error=True)
                return
            fields = self.form.fields()
            if not fields["goals"]:
                self.set_status("Tell " + self.name + " what to watch.", error=True)
                self.form.goals.setFocus()
                return
        if not parts:
            self.end(self.finished, self.result())
            return
        self.busy = True
        self.set_status("Saving…")
        self.errors = {}
        self.outstanding = set(parts)
        self.refresh()
        workspace, dot = self.workspace, self.bud["id"]
        if "profile" in parts:
            profiles = self.profiles
            text = self.responsibilities.text().strip()
            style = "ask_writes" if self.ask_writes.isChecked() else "ask_consequential"
            self.send(
                "profile",
                lambda: profiles.save(workspace, dot, text, style),
                lambda value: dict((value or {}).get("profile") or {"style": style}),
            )
        if "monitor" in parts:
            monitors = self.monitors

            def create():
                return monitors.create(
                    workspace, dot, fields["goals"], fields["sources"], fields["local_time"],
                    fields["tz"], fields["days"],
                )  # fmt: skip

            self.send("monitor", create, lambda value: dict(value or {}))

    def skip_step(self):
        if self.busy or self.done:
            return
        if any(self.saved.values()):
            # Part of the work is already saved: report it, never pretend nothing happened.
            self.end(self.finished, self.result())
        else:
            self.end(self.skipped)

    def end(self, signal, *values):
        self.done = True
        self.refresh()
        signal.emit(*values)

    # Talking to the server, off the GUI thread.

    def send(self, part, operation, keep):
        def work():
            try:
                return {"value": operation()}
            except Exception as error:  # noqa: BLE001 - shown as a plain sentence
                return {"failed": True, "error": error, "status": getattr(error, "status", None)}

        call = Call(work)
        self.jobs.append(call)
        alive = self.alive

        def answered(result):
            if not alive["on"] or self.closed:
                return
            if call in self.jobs:
                self.jobs.remove(call)
            result = result["value"]
            if result.get("failed") and part == "monitor" and result.get("status") == 409:
                # One daily update per Bud and person: most likely an earlier Finish saved
                # it and its answer was lost. It is set up; sending again would only repeat.
                self.state[part], self.existing = "saved", True
                self.saved[part] = dict(EXISTING)
            elif result.get("failed"):
                refused = part == "profile" and result.get("status") == 403
                self.state[part] = "refused" if refused else "failed"
                self.errors[part] = calm(result.get("error"), result.get("status"))
            else:
                self.state[part] = "saved"
                self.saved[part] = keep(result["value"])
            self.outstanding.discard(part)
            if not self.outstanding:
                self.settled()

        call.signals.result.connect(answered)
        from aedrova.desktop.jobs import start as start_job

        start_job(call)

    def settled(self):
        self.busy = False
        if any(state in ("failed", "refused") for state in self.state.values()):
            self.set_status(self.outcome(), error=True)
            self.refresh()
            return
        self.set_status("")
        self.end(self.finished, self.result())

    def outcome(self):
        """Which part is saved and which is not, in one or two plain sentences."""
        name, state = self.name, self.state
        profile_failed, monitor_failed = state["profile"] == "failed", state["monitor"] == "failed"
        if profile_failed and monitor_failed:
            return "Couldn’t save " + name + "’s profile or set up the daily update. Try again."
        sentences = []
        if state["profile"] == "saved":
            sentences.append(name + "’s profile is saved.")
        if state["monitor"] == "saved":
            sentences.append(
                "The daily update is already set up." if self.existing
                else "The daily update is set up."
            )  # fmt: skip
        if state["profile"] == "refused":
            sentences.append("Only workspace owners and admins can change " + name + "’s profile.")
        if profile_failed:
            sentences.append("Couldn’t save " + name + "’s profile.")
            sentences.append(self.errors.get("profile") or "Try again.")
        if monitor_failed:
            sentences.append("Couldn’t set up the daily update.")
            sentences.append(self.errors.get("monitor") or "Try again.")
        return " ".join(sentences)

    def closeEvent(self, event):  # noqa: N802
        self.closed = True
        super().closeEvent(event)


def build_work_step(parent, bud, clients, on_done, *, embedded=False):
    """The one hook onboarding calls. `clients` holds "workspace", "profiles" (ProfileClient),
    "monitors" (MonitorClient) and "admin" (True for workspace owners and admins). `on_done`
    gets the finished result, or None when the person skipped."""
    step = BudWorkStep(
        bud,
        clients["workspace"],
        clients["profiles"],
        clients["monitors"],
        admin=clients.get("admin") is True,
        embedded=embedded,
        parent=parent,
    )
    step.finished.connect(on_done)
    step.skipped.connect(lambda: on_done(None))
    return step
