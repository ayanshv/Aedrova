"""User-owned Bud conversations, outside shared channels and workspace search."""

from datetime import datetime
from uuid import uuid4

from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget
from shiboken6 import isValid

from aedrova.desktop.agent_activity import WorkNotes
from aedrova.desktop.agent_stream import ActivityRow
from aedrova.desktop.bud_task_view import POLL_INTERVAL, BudTaskView, Call
from aedrova.desktop.controls import AppDialog
from aedrova.desktop.conversation import Composer
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.dot_analysis import QueryJob
from aedrova.desktop.dots import shelf_rows
from aedrova.desktop.notification_events import bud_task_state
from aedrova.desktop.projects import binding
from aedrova.dots.tasks import REQUEST_LIMIT, TERMINAL


def task_client(service):
    """The server task client when Bud chat runs as tasks here, otherwise None."""
    from aedrova.dots.client import client
    from aedrova.dots.tasks import TaskClient

    try:
        tasks = TaskClient(client(service))
    except Exception:
        return None
    return tasks if tasks.enabled() else None


def monitor_client(tasks):
    """The daily update client for the same signed-in service as `tasks`."""
    from aedrova.dots.monitors import MonitorClient

    return MonitorClient(tasks.api)


def profile_client(tasks):
    """The Bud profile client for the same signed-in service as `tasks`."""
    from aedrova.dots.profiles import ProfileClient

    return ProfileClient(tasks.api)


class BudChat(AppDialog):
    def __init__(self, window, bud):
        super().__init__(window)
        self.host, self.bud = window, dict(bud)
        self.workspace, self.user = window.workspace_id, str(window.current_user().id)
        self.service = window.account_dialog.service
        self.history, self.job = [], None
        self.closed, self.busy = False, False
        self.loaded = False
        self.unsaved_reply = None
        # None until checked once; False when this chat answers on this computer.
        self.tasks = None
        self.task_view, self.task_question = None, None
        self.daily_tasks, self.daily_call, self.monitor_dialog = None, None, None
        self.profile_dialog = None
        self.setWindowTitle("Aedrova · " + bud["name"])
        self.resize(760, 760)
        self.setMinimumSize(520, 520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        header = QHBoxLayout()
        from aedrova.desktop.ai_teammates import Character

        avatar = Character(shelf_rows([bud])[0]["config"], reduced_motion=window.reduced_motion)
        avatar.setFixedSize(48, 44)
        header.addWidget(avatar)
        header.addWidget(label(bud["name"], "title"), 1)
        # Shown with "Daily update": the profile is read from the same task service.
        self.profile_action = button("Profile", bud["name"] + "’s profile", "outline")
        self.profile_action.clicked.connect(self.open_profile)
        self.profile_action.hide()
        header.addWidget(self.profile_action)
        # Shown once the server says Bud tasks are on; the daily update runs as tasks.
        self.daily_update = button("Daily update", bud["name"] + "’s daily update", "outline")
        self.daily_update.clicked.connect(self.open_daily_update)
        self.daily_update.hide()
        header.addWidget(self.daily_update)
        settings = button("Configure", "Configure " + bud["name"], "outline")
        settings.clicked.connect(self.configure)
        header.addWidget(settings)
        from aedrova.dots.roles import role_for

        if role_for(bud.get("role", "")) == "marketing":
            social = button("Social", "Social accounts, drafts and publishing", "outline")
            social.clicked.connect(self.open_social)
            header.addWidget(social)
        close = button("Close", role="outline")
        close.clicked.connect(self.reject)
        header.addWidget(close)
        layout.addLayout(header)
        layout.addWidget(
            label(
                "Only you · Saved to your account · Replies use your AI provider",
                "muted",
                wrap=True,
            )
        )
        self.workspace_context = QCheckBox("Include workspace context for this reply")
        self.workspace_context.setToolTip(
            "Off by default. When enabled, permitted chats, files, product memory and "
            "approved meeting transcripts may be sent to your AI provider."
        )
        layout.addWidget(self.workspace_context)
        layout.addWidget(
            label(
                "Uses this Bud’s authorized tools. Conversations aren’t shared with teammates. "
                "For code changes, use the Build studio in your workspace.",
                "muted",
                wrap=True,
            )
        )
        self.feed = QScrollArea()
        self.feed.setWidgetResizable(True)
        self.feed.setObjectName("AgentStream")
        self.feed.setAccessibleName("Private conversation with " + bud["name"])
        self.feed.setAccessibleDescription(
            "Shows the latest 100 saved messages. Replies use up to 40 recent messages."
        )
        self.feed.setToolTip(self.feed.accessibleDescription())
        content = QWidget()
        self.rows = QVBoxLayout(content)
        self.rows.setContentsMargins(0, 4, 8, 4)
        self.rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.rows.setSpacing(12)
        self.feed.setWidget(content)
        layout.addWidget(self.feed, 1)
        self.work_notes = WorkNotes()
        layout.addWidget(self.work_notes)
        self.status = label("", "muted", wrap=True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.retry = button("Retry", role="outline")
        self.retry.clicked.connect(self.retry_request)
        self.retry.hide()
        self.stop = button("Stop", "Stop Bud reply", "outline")
        self.stop.clicked.connect(self.cancel)
        self.stop.hide()
        actions.addWidget(self.retry)
        actions.addWidget(self.stop)
        actions.addStretch()
        layout.addLayout(actions)
        self.composer = Composer(self)
        self.composer.set_agent_name(bud["name"])
        self.composer.command_cue.setText("PRIVATE · " + bud["name"])
        self.composer.editor.setPlaceholderText("Ask " + bud["name"] + " anything…")
        self.composer.mention.hide()
        self.composer.submitted.connect(self.send)
        layout.addWidget(self.composer)
        self.finished.connect(self.shutdown)
        window.account_dialog.session_closed.connect(self.reject)
        self.guard = QTimer(self)
        self.guard.timeout.connect(lambda: None if self.current() else self.reject())
        self.guard.start(250)
        self.load()

    def current(self):
        # Late results from background work can arrive after the chat was destroyed.
        return (
            not self.closed
            and isValid(self)
            and self.host.current_user()
            and str(self.host.current_user().id) == self.user
            and self.host.workspace_id == self.workspace
            and self.host.account_dialog.service is self.service
            and self.host.connected.active
        )

    def configure(self):
        from aedrova.desktop.dots import open_dots

        self.reject()
        open_dots(self.host, self.bud["id"])

    def offer_daily_update(self):
        """Show "Daily update" when the server runs Bud tasks. Checked once, off the GUI thread."""
        if self.daily_call is not None:
            return
        service = self.service
        self.daily_call = Call(lambda: task_client(service))

        def checked(result):
            if self.closed or not self.current():
                return
            self.daily_tasks = result.get("value")
            self.daily_update.setVisible(bool(self.daily_tasks))
            self.profile_action.setVisible(bool(self.daily_tasks))

        self.daily_call.signals.result.connect(checked)
        QThreadPool.globalInstance().start(self.daily_call)

    def open_daily_update(self):
        from aedrova.desktop.bud_monitor_dialog import BudMonitorDialog

        if not self.daily_tasks or not self.current():
            return
        existing = self.monitor_dialog
        if existing is not None and not existing.closed:
            existing.raise_()
            existing.activateWindow()
            return
        self.monitor_dialog = BudMonitorDialog(
            self, self.bud, self.workspace, monitor_client(self.daily_tasks), self.daily_tasks
        )
        self.monitor_dialog.open()

    def open_profile(self):
        from aedrova.desktop.bud_profile_dialog import BudProfileDialog

        if not self.daily_tasks or not self.current():
            return
        existing = self.profile_dialog
        if existing is not None and not existing.closed:
            existing.raise_()
            existing.activateWindow()
            return
        tasks = self.daily_tasks
        self.profile_dialog = BudProfileDialog(
            self, self.bud, self.workspace, profile_client(tasks), tasks, monitor_client(tasks)
        )
        self.profile_dialog.open()

    def open_social(self):
        from aedrova.desktop.social import SocialDialog

        self.social_dialog = SocialDialog(self)
        self.social_dialog.show()

    def waiting(self, active):
        self.busy = active
        self.composer.setEnabled(
            not active
            and self.loaded
            and not self.job
            and not self.task_running()
            and not self.unsaved_reply
            and not getattr(self, "pending_message", None)
        )
        self.workspace_context.setEnabled(not active)

    def task_running(self):
        return bool(self.task_view and not self.task_view.settled)

    def request(self, operation, done):
        self.waiting(True)
        self.retry.hide()
        token = self.request_token = object()
        timer = QTimer(self)
        self.request_timer = timer
        timer.setSingleShot(True)

        def work():
            if self.closed:
                return {"error": True}
            try:
                value = operation()
                if self.closed and hasattr(value, "close_context"):
                    value.close_context()
                    return {"error": True}
                return {"value": value}
            except Exception:
                return {"error": True}

        def finished(result):
            if self.request_token is not token or not self.current():
                value = result.get("value")
                if hasattr(value, "close_context"):
                    value.close_context()
                return
            timer.stop()
            timer.deleteLater()
            if self.request_timer is timer:
                self.request_timer = None
            self.request_token = None
            self.waiting(False)
            if result.get("error"):
                self.set_loading(self.feed, False)
                self.status.setText(
                    "Couldn’t save or load this private conversation. Check your connection "
                    "and access, then retry. Contact support if this continues."
                )
                self.retry.show()
                return
            done(result["value"])

        timer.timeout.connect(lambda: finished({"error": True}))
        timer.start(30000)
        if not self.host.connected.enqueue("bud-chat-" + str(uuid4()), work, finished):
            finished({"error": True})

    def load(self):
        self.status.setText("")
        self.set_loading(self.feed, True, "feed")

        def loaded(rows):
            self.set_loading(self.feed, False)
            self.history = rows
            self.loaded = True
            from aedrova.desktop.bud_dms import remember

            remember(self.host, self.bud["id"])
            self.render()
            self.composer.setEnabled(True)
            self.composer.editor.setFocus()
            self.offer_daily_update()
            if self.history and self.history[-1]["role"] == "user":
                self.reattach(self.history[-1])
            elif self.history and not self.task_view:
                self.restore_handoff()

        self.request(
            lambda: self.service.rpc("bud_conversation", {"p_bud": self.bud["id"]}), loaded
        )

    def offer_retry(self):
        self.status.setText("Your last question is saved. Retry to get a reply.")
        self.retry.show()

    def reattach(self, question):
        """Follow the server task still working on an unanswered question, if there is one.

        Closing the chat only stops following a task, so on reopening its state and any
        pending approval come back instead of a Retry that would assign it a second time."""
        if self.tasks is None:

            def checked(tasks):
                self.tasks = tasks or False
                self.reattach(question)

            self.request(lambda: task_client(self.service), checked)
            return
        if not self.tasks:
            self.offer_retry()
            return
        tasks, workspace, bud = self.tasks, self.workspace, self.bud["id"]

        def find():
            try:
                for task in tasks.listing(workspace, bud):
                    if task.get("reply_to") == question["id"]:
                        if task.get("state") in TERMINAL:
                            return None
                        return tasks.get(task["id"])
            except Exception:  # noqa: BLE001 - Retry stays safe: the server reuses the task
                return None
            return None

        def found(detail):
            if not detail or not isinstance(detail.get("task"), dict):
                self.offer_retry()
                return
            self.follow(detail["task"], question)
            if self.task_view and not self.task_view.settled:
                self.task_view.apply(detail)
                self.stop.setVisible(self.task_view.cancellable())

        self.request(find, found)

    def restore_handoff(self):
        """On reopening, show the last answered task's hand-off again, already finished.

        Only a completed task with a hand-off or a note comes back; its reply is already in
        the history, so nothing reloads."""
        question = next((row for row in reversed(self.history) if row["role"] == "user"), None)
        if not question:
            return
        if self.tasks is None:

            def checked(tasks):
                self.tasks = tasks or False
                self.restore_handoff()

            self.request(lambda: task_client(self.service), checked)
            return
        if not self.tasks:
            return
        tasks, workspace, bud = self.tasks, self.workspace, self.bud["id"]

        def find():
            try:
                for task in tasks.listing(workspace, bud):
                    if task.get("reply_to") != question["id"]:
                        continue
                    if task.get("state") == "completed" and (
                        task.get("handoff") or task.get("handoff_note")
                    ):
                        return tasks.get(task["id"])
                    return None
            except Exception:  # noqa: BLE001 - the hand-off is optional; the chat still works
                return None
            return None

        def found(detail):
            task = detail.get("task") if isinstance(detail, dict) else None
            if (
                not isinstance(task, dict)
                or task.get("state") != "completed"
                or self.task_view
                or not self.history
                or self.history[-1]["role"] == "user"
            ):
                return
            self.follow(task, question, restored=True)
            self.task_view.apply(detail)

        self.request(find, found)

    def render(self):
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget() is not self.task_view:
                item.widget().deleteLater()
        pending = getattr(self, "pending_message", None)
        visible = self.history[-100:] + (
            [
                {
                    "role": "user",
                    "body": pending["p_body"],
                    "pending": True,
                }
            ]
            if pending
            else []
        )
        for row in visible:
            if row["role"] == "assistant":
                widget = ActivityRow(
                    row["body"],
                    author=self.bud["name"],
                    character_config=shelf_rows([self.bud])[0]["config"],
                )

                sent = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00")).astimezone()
                widget.timestamp.setText(sent.strftime("%I:%M %p · %b %d"))
                widget.timestamp.setToolTip(sent.isoformat())
            else:
                widget = QWidget()
                column = QVBoxLayout(widget)
                column.setContentsMargins(28, 6, 20, 6)
                column.addWidget(
                    label("You · Sending…" if row.get("pending") else "You", "section")
                )
                body = label(row["body"], wrap=True)
                body.setTextInteractionFlags(
                    Qt.TextInteractionFlag.TextSelectableByMouse
                    | Qt.TextInteractionFlag.TextSelectableByKeyboard
                )
                body.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                body.setMargin(2)
                column.addWidget(body)
            self.rows.addWidget(widget)
            if self.task_view and row.get("id") == self.task_question:
                self.rows.addWidget(self.task_view)
        if self.task_view and self.rows.indexOf(self.task_view) < 0:
            self.rows.addWidget(self.task_view)
        if not visible:
            self.rows.addWidget(
                label(
                    "A little space to think together. Ask a question or work through an idea.",
                    "muted",
                    wrap=True,
                )
            )
        self.scroll_to_end()

    def send(self, text):
        text = text.strip()
        if (
            not self.current()
            or not self.loaded
            or self.busy
            or self.job
            or self.task_running()
            or not text
            or self.unsaved_reply
            or getattr(self, "pending_message", None)
        ):
            return
        if len(text) > 20000:
            self.status.setText("Keep your message under 20,000 characters.")
            return
        from aedrova.security.credentials import credential_rules

        if credential_rules(text.encode()):
            self.status.setText("Remove credentials before sending this message.")
            return
        self.pending_message = {
            "p_id": str(uuid4()),
            "p_bud": self.bud["id"],
            "p_body": text,
        }
        self.composer.clear_submission(text)
        self.render()
        self.save_question()

    def save_question(self):
        message = self.pending_message
        self.status.setText("Sending…")

        def saved(row):
            self.history.append(row)
            self.pending_message = None
            self.render()
            self.answer(row)

        self.request(lambda: self.service.rpc("append_bud_message", message), saved)

    def retry_request(self):
        if self.busy or self.job or self.task_running():
            return
        if self.unsaved_reply:
            self.save_answer(self.unsaved_reply)
        elif getattr(self, "pending_message", None):
            self.save_question()
        elif self.history and self.history[-1]["role"] == "user":
            self.answer(self.history[-1])
        else:
            self.load()

    def answer(self, question):
        self.waiting(True)
        self.retry.hide()
        self.status.setText(self.bud["name"] + " is thinking…")
        include_workspace = self.workspace_context.isChecked()
        self.workspace_context.setChecked(False)
        if self.tasks is None:

            def checked(tasks):
                self.tasks = tasks or False
                self.answer_with(question, include_workspace)

            self.request(lambda: task_client(self.service), checked)
        else:
            self.answer_with(question, include_workspace)

    def answer_with(self, question, include_workspace):
        if self.tasks and len(question["body"]) <= REQUEST_LIMIT:
            self.answer_as_task(question)
        else:
            self.answer_locally(question, include_workspace)

    def answer_as_task(self, question):
        """Hand the question to the server; the reply arrives with the saved conversation."""
        tasks, bud = self.tasks, self.bud["id"]
        self.waiting(True)
        self.retry.hide()

        def create():
            try:
                task = tasks.create(self.workspace, bud, question["body"], question["id"])
                return {"task": task}
            except Exception as error:
                if getattr(error, "status", None) == 404 and not tasks.enabled():
                    return {"off": True}  # the server switched tasks off: answer here
                return {"error": str(error)}

        def created(result):
            if result.get("off"):
                self.tasks = False
                self.answer_locally(question, False)
                return
            if "error" in result:
                self.status.setText(
                    result["error"]
                    or "Couldn’t reach " + self.bud["name"] + ". Your question is saved. Retry."
                )
                self.retry.show()
                return
            self.follow(result["task"], question)

        self.request(create, created)

    def follow(self, task, question, *, restored=False):
        if self.task_view:
            self.task_view.stop()
            self.rows.removeWidget(self.task_view)
            self.task_view.deleteLater()
        view = BudTaskView(
            self.tasks, task, self.bud, interval=POLL_INTERVAL, workspace=self.workspace
        )
        self.task_view, self.task_question = view, question["id"]
        view.settled_signal.connect(lambda task, v=view: self.task_settled(v, task))
        view.changed.connect(lambda _state, v=view: self.task_changed(v))
        view.layout_changed.connect(lambda v=view: self.task_changed(v))
        view.changed.connect(
            lambda state, v=view: bud_task_state(self.host, self.bud, v.task, state)
        )
        view.build_requested.connect(lambda text: build_handoff(self.host, text))
        view.ask_requested.connect(self.ask_handoff)
        self.status.setText("")
        self.stop.setEnabled(True)
        self.stop.setVisible(view.cancellable())
        self.waiting(False)
        self.render()
        if view.settled and not restored:
            self.task_settled(view, view.task)

    def ask_handoff(self, bud_id, text):
        """Open the other Bud's chat with the request in its composer; the person sends it."""
        if not self.current():
            return
        open_bud_chat(self.host, bud_id)
        chat = getattr(self.host, "bud_chat", None)
        if chat is self or not chat or chat.closed or chat.bud["id"] != bud_id:
            return
        chat.composer.editor.setPlainText(text)
        chat.composer.editor.moveCursor(QTextCursor.MoveOperation.End)

    def task_changed(self, view):
        if view is not self.task_view or not self.current():
            return
        self.stop.setVisible(view.cancellable())
        self.scroll_to_end()

    def scroll_to_end(self):
        bar = self.feed.verticalScrollBar()
        # Tied to the scrollbar, so Qt drops it if the chat closes first.
        QTimer.singleShot(0, bar, lambda: bar.setValue(bar.maximum()))

    def task_settled(self, view, task):
        """Following ended. A blocked task can still be stopped; anything else is final."""
        if view is not self.task_view or not self.current():
            return
        self.stop.setVisible(view.cancellable())
        if task.get("state") == "completed" and not view.lost:
            self.load()
            return
        self.retry.show()
        self.waiting(False)

    def answer_locally(self, question, include_workspace):
        self.waiting(True)

        def ready(service):
            if not self.current():
                service.close_context()
                return
            job = QueryJob(
                service,
                self.workspace,
                "",
                question["body"],
                binding(self.host).get("provider", "codex"),
                bud=self.bud,
                private_history=list(self.history),
                include_workspace=include_workspace,
            )
            self.job = job
            self.reply_preview = None
            self.work_notes.clear()
            self.work_notes.record("Preparing response")
            self.waiting(True)
            self.stop.show()
            job.signals.reply.connect(lambda text: self.preview_reply(job, text))
            job.signals.progress.connect(lambda text: self.show_work(job, text))
            job.signals.finished.connect(lambda result: self.answered(question, result))
            QThreadPool.globalInstance().start(job)

        self.request(self.service.fork_for_context, ready)

    def show_work(self, job, text):
        if (
            self.current()
            and self.job is job
            and self.reply_preview is None
            and not job.runner.cancelled.is_set()
        ):
            self.work_notes.record(text)

    def preview_reply(self, job, text):
        if not self.current() or self.job is not job or job.runner.cancelled.is_set():
            return
        if self.reply_preview is None:
            self.work_notes.clear()
            self.reply_preview = ActivityRow(
                text,
                author=self.bud["name"],
                character_config=shelf_rows([self.bud])[0]["config"],
            )
            self.rows.addWidget(self.reply_preview)
        else:
            self.reply_preview.set_message(text)
        self.status.setText("Replying…")

    def answered(self, question, result):
        cancelled = self.job.runner.cancelled.is_set()
        self.job = None
        if not isValid(self):
            return
        self.stop.hide()
        self.work_notes.clear()
        if not self.current():
            return
        self.waiting(False)
        if cancelled or result.get("error"):
            self.render()
            self.status.setText("Reply stopped." if cancelled else result["text"])
            self.retry.show()
            return
        self.unsaved_reply = {
            "p_id": str(uuid4()),
            "p_bud": self.bud["id"],
            "p_body": result["text"],
            "p_reply_to": question["id"],
        }
        self.save_answer(self.unsaved_reply)

    def save_answer(self, message):
        def saved(row):
            self.unsaved_reply = None
            self.history.append(row)
            self.status.setText("")
            self.waiting(False)
            self.render()
            self.composer.editor.setFocus()

        self.request(lambda: self.service.rpc("append_bud_message", message), saved)

    def cancel(self):
        if self.job:
            self.job.runner.cancel()
        if self.task_view and self.task_view.cancellable():
            self.stop.setEnabled(False)
            self.task_view.cancel(lambda _result: self.stop.setEnabled(True))

    def shutdown(self, *_):
        if self.closed:
            return
        self.closed = True
        self.work_notes.clear()
        self.host.account_dialog.session_closed.disconnect(self.reject)
        timer = getattr(self, "request_timer", None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()
            self.request_timer = None
        self.set_loading(self.feed, False)
        self.guard.stop()
        if self.monitor_dialog is not None and not self.monitor_dialog.closed:
            self.monitor_dialog.reject()
        if self.profile_dialog is not None and not self.profile_dialog.closed:
            self.profile_dialog.reject()
        if self.task_view:
            # Closing the chat stops following the task; the task itself keeps running.
            self.task_view.stop()
            self.rows.removeWidget(self.task_view)
            self.task_view.deleteLater()
            self.task_view = None
        self.cancel()
        self.history.clear()
        self.composer.clear()
        self.unsaved_reply = None
        self.pending_message = None
        self.render()


def build_handoff(window, text):
    """Open the build dialog with a Bud's hand-off request. It never starts a build.

    With background builds on, a named request would start a run at once, so the dialog
    opens without one and the request is placed in it for the person to review."""
    from aedrova.desktop import builds

    text = text[:REQUEST_LIMIT]
    existing = getattr(window, "build_dialog", None)
    if existing and existing.clarification and existing.workspace == window.workspace_id:
        # The open build is asking a question; the request would be dropped, so say so.
        builds.open_build(window)
        window.notify("Finish the open build first, then try again.")
        return
    if not binding(window).get("background_build"):
        builds.open_build(window, task=text)
        return
    if not builds.open_build(window):
        return
    dialog = getattr(window, "build_dialog", None)
    if dialog and not dialog.pending and not dialog.clarification:
        dialog.request.setPlainText(text)
        dialog.request_toggle.setChecked(True)


def open_bud_chat(window, bud_id):
    if not window.current_user() or not window.connected or not window.connected.active:
        window.notify("Sign in to talk privately with a Bud.")
        return
    bud = next(
        (
            r
            for r in window.account_dialog.snapshot.get("dots", [])
            if r["id"] == bud_id and r["workspace_id"] == window.workspace_id
        ),
        None,
    )
    if not bud:
        window.notify("This Bud is no longer available in your workspace.")
        return
    from aedrova.desktop.bud_dms import remember

    remember(window, bud_id)
    existing = getattr(window, "bud_chat", None)
    if existing and not existing.closed:
        if existing.bud["id"] == bud_id and existing.current():
            existing.show()
            existing.raise_()
            existing.composer.editor.setFocus()
            return
        existing.reject()
    window.bud_chat = BudChat(window, bud)
    window.bud_chat.open()
