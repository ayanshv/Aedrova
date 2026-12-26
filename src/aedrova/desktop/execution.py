"""Durable local scheduling and explicit recovery for autonomous builds."""

import json
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QObject, QSettings, QTimer, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QPlainTextEdit, QVBoxLayout

from aedrova.agents.context import authorize
from aedrova.agents.ledger import RunLedger
from aedrova.desktop.controls import AppDialog
from aedrova.desktop.dialog_frame import actions, frame
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.plain_errors import plain_error
from aedrova.desktop.projects import binding


def scope(saved):
    return {
        key: saved.get(key, default)
        for key, default in (("folder", ""), ("provider", "codex"), ("background_build", False))
    }


class ExecutionQueue(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        directory = Path.home() / "Library/Application Support/Aedrova/execution"
        if window.settings.format() == QSettings.Format.IniFormat:
            directory = Path(window.settings.fileName()).parent / "execution"
        self.ledger = RunLedger(directory)
        self.lease = self.ledger.lock()
        if self.lease:
            self.ledger.recover()
        self.active = None
        self.dialog = None
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.last_user = self.identity()
        self.recovery_notified = set()
        window.account_dialog.session_closed.connect(self.pause)

    def pause(self):
        if self.last_user:
            self.ledger.pause_user(self.last_user)
        if self.dialog:
            self.dialog.details.clear()
            self.dialog.list.clear()
            self.dialog.close()
        if getattr(self.window, "build_page", None) is not None:
            self.window.build_page.signed_out()

    def identity(self):
        user = self.window.current_user()
        return str(user.id) if user else ""

    def submit(self, task, *, teammate=None, bud=None, model=None):
        self.window.build_refusal = ""
        if not self.lease:
            # The copy that held the queue when this one opened may have quit since.
            self.lease = self.ledger.lock()
            if self.lease:
                self.ledger.recover()
        if not self.lease:
            self.window.build_refusal = (
                "another copy of Aedrova is open and running builds. "
                "Quit that copy, then send this again."
            )
            self.window.notify("Another copy of Aedrova is open. Quit it to build here.")
            return False
        user = self.identity()
        saved = scope(binding(self.window))
        if not user or not saved["folder"] or not saved["background_build"]:
            self.window.agent_setup_needed = True
            self.window.agent_activity(
                self.window.workspace_id, "Enable background builds in Project settings"
            )
            return False
        if teammate:
            self.window.notify("Use the central agent with Buds. Legacy specialists are retired.")
            return False
        if bud:
            saved["bud"] = dict(bud)
        from aedrova.desktop.builds import private_origin

        saved["origin_channel"] = self.window.channel_id
        if private_origin(self.window, self.window.workspace_id, self.window.channel_id):
            saved["private_origin"] = True
        if model:
            saved["model_choice"] = list(model)
        try:
            run_id, fresh = self.ledger.enqueue(user, self.window.workspace_id, task, saved)
        except ValueError as exc:
            self.window.notify(str(exc))
            return False
        self.window.notify(
            "Build queued." if fresh else "This request is already in your build queue."
        )
        self.tick()
        return True

    @Slot()
    def wake(self):
        QTimer.singleShot(0, self, self.tick)

    def tick(self):
        if getattr(self.window, "dot_query", None):
            return
        if not self.lease:
            return
        user = self.identity()
        if self.last_user and self.last_user != user:
            self.ledger.pause_user(self.last_user)
        self.last_user = user
        if self.active:
            dialog = self.active[1]
            if dialog.pending or dialog.background_transition or dialog.clarification:
                return
            run_id, _ = self.active
            state = (
                "completed"
                if dialog.review_available
                else ("cancelled" if dialog.collection_cancelled.is_set() else "failed")
            )
            if state == "completed" and getattr(dialog, "verification", None) not in (
                None,
                "passed",
            ):
                state = "needs_review"
            self.ledger.update(run_id, state, project=dialog.project, baseline=dialog.baseline)
            self.active = None
            stopped = getattr(dialog, "verification", None) == "stopped"
            if stopped or state not in ("completed", "needs_review"):
                self.ledger.pause_user(dialog.user)
                if user == dialog.user:
                    self.window.notify("Build stopped. Waiting requests are paused in Builds.")
        if not user or not self.window.connected or not self.window.connected.active:
            return
        current = getattr(self.window, "build_dialog", None)
        if current and (
            current.pending
            or current.clarification
            or current.background_transition
            or (current.review_dialog and current.review_dialog.job)
        ):
            return
        rows = self.ledger.rows(user, self.window.workspace_id)
        key = (user, self.window.workspace_id)
        if key not in self.recovery_notified:
            self.recovery_notified.add(key)
            if any(r["state"] in {"paused", "interrupted"} for r in rows):
                self.window.notify(
                    "Saved builds need your review. Open Builds to resume or inspect them."
                )
        queued = [row for row in reversed(rows) if row["state"] == "queued"]
        if not queued:
            return
        row = queued[0]
        try:
            allowed = authorize(self.window.account_dialog.snapshot, row["workspace"], user)
        except PermissionError:
            self.ledger.update(row["id"], "paused")
            return
        pinned = json.loads(row["settings"])
        private = pinned.pop("private_origin", False)
        origin_channel = pinned.pop("origin_channel", None)
        model = pinned.pop("model_choice", None)
        if origin_channel and origin_channel not in allowed:
            self.ledger.update(row["id"], "paused")
            self.window.notify("The original conversation is unavailable. Start a new build.")
            return
        bud = pinned.pop("bud", None)
        if bud and not live_bud(self.window, bud, row["workspace"]):
            self.ledger.update(row["id"], "paused")
            self.window.notify("Bud settings changed. Send a fresh request.")
            return
        teammate = pinned.pop("ai_teammate", None)
        if teammate:
            self.ledger.update(row["id"], "paused")
            self.window.notify(
                "Legacy teammate work is paused. "
                "Send a fresh request to your central agent using Buds."
            )
            return
        if pinned != scope(binding(self.window)):
            self.ledger.update(row["id"], "paused")
            self.window.notify(
                "A queued build paused because project permissions changed. Review it in Builds."
            )
            return

        self.ledger.update(row["id"], "running")
        from aedrova.desktop.builds import _start_background_build

        try:
            options = {"origin_channel": origin_channel} if origin_channel else {}
            if private:
                options["private"] = True
            if bud:
                options["bud"] = bud
            if model:
                options["model"] = tuple(model)
            if row.get("question"):
                if not set(json.loads(row["channels"])).issubset(allowed):
                    self.ledger.update(row["id"], "paused")
                    self.window.notify("Access changed. Send a new request to continue.")
                    return
                options["question"] = json.loads(row["question"])
            elif row.get("resume"):
                options["resume"] = json.loads(row["resume"])
            started = _start_background_build(self.window, row["task"], **options)
        except Exception:
            self.ledger.update(row["id"], "failed")
            self.window.notify("Could not start the queued build. Review it in Builds.")
            return
        if started:
            dialog = self.window.build_dialog
            dialog.run_id = row["id"]
            dialog.execution_queue = self
            self.active = (row["id"], dialog)
        else:
            self.ledger.update(row["id"], "failed")

    def show_history(self, *, selected_run=None):
        if not self.identity():
            self.window.notify("Sign in to view your builds.")
            return
        if self.dialog:
            self.dialog.close()
        self.dialog = RunHistory(self)
        if selected_run:
            for index, row in enumerate(self.dialog.rows):
                if row["id"] == selected_run:
                    self.dialog.list.setCurrentRow(index)
                    break
        self.dialog.show()


STATE_WORDS = {
    "completed": "Finished",
    "needs_review": "Ready for your review",
    "running": "Working",
    "queued": "Waiting to start",
    "paused": "Needs you",
    "interrupted": "Stopped partway",
    "failed": "Did not finish",
    "cancelled": "Cancelled",
}


def offers(queue, row):
    """What can be done with a build now: the retry wording, and which actions apply."""
    if not row:
        return {"retry": "", "cancel": False, "folder": False, "review": False}
    state = row["state"]
    retry = ""
    if state in {"paused", "failed", "interrupted", "cancelled", "needs_review"}:
        if row.get("question") and state in {"paused", "interrupted"}:
            retry = "Return to question"
        elif state == "paused":
            retry = "Resume queued build"
        elif state != "cancelled" and queue.ledger.session(row["id"]).get("thread"):
            retry = "Resume session"
        else:
            retry = "Start fresh attempt"
    return {
        "retry": retry,
        "cancel": state in {"queued", "paused"},
        "folder": bool(row["project"] and Path(row["project"]).is_dir()),
        "review": bool(state in ("completed", "needs_review") and row["project"]),
    }


class RunActions:
    """Acting on one saved build. Holders supply queue, user, workspace, valid(), selected()
    and refresh()."""

    def resume(self):
        if not self.valid():
            return
        row = self.selected()
        if not row or row["state"] not in {
            "paused",
            "failed",
            "interrupted",
            "cancelled",
            "needs_review",
        }:
            return
        saved = json.loads(row["settings"])
        saved.pop("origin_channel", None)
        saved.pop("private_origin", None)
        saved.pop("model_choice", None)
        bud = saved.pop("bud", None)
        if bud and not live_bud(self.queue.window, bud, self.workspace):
            self.queue.window.notify("Bud settings changed. Send a fresh request.")
            return
        teammate = saved.pop("ai_teammate", None)
        if teammate:
            live = next(
                (
                    r
                    for r in self.queue.window.account_dialog.snapshot.get("ai_teammates", [])
                    if r["id"] == teammate["id"] and r["workspace_id"] == self.workspace
                ),
                None,
            )
            if not live or live["paused"] or live["version"] != teammate["version"]:
                self.queue.window.notify("Teammate settings changed. Send a fresh assignment.")
                return
        if saved != scope(binding(self.queue.window)):
            self.queue.window.notify(
                "Project settings changed. Send a new mention using the current settings."
            )
            return
        if not self.queue.lease:
            return

        if row["state"] == "paused" or (row["state"] == "interrupted" and row.get("question")):
            self.queue.ledger.update(row["id"], "queued")
        else:
            # A stopped build with a saved session carries on where it was, not from scratch.
            session = self.queue.ledger.session(row["id"]) if row["state"] != "cancelled" else {}
            try:
                self.queue.ledger.enqueue(
                    self.user,
                    self.workspace,
                    row["task"],
                    json.loads(row["settings"]),
                    resume=session if session.get("thread") else None,
                )
            except ValueError as exc:
                self.queue.window.notify(str(exc))
                return
        self.queue.tick()
        self.refresh()

    def cancel_selected(self):
        if self.valid():
            row = self.selected()
            if row and row["state"] in {"queued", "paused"}:
                self.queue.ledger.update(row["id"], "cancelled")
                self.refresh()

    def review_result(self):
        if not self.valid():
            return
        row = self.selected()
        if not row or row["state"] not in ("completed", "needs_review"):
            return
        window = self.queue.window
        current = getattr(window, "build_dialog", None)
        if self.queue.active or (
            current and (current.pending or (current.review_dialog and current.review_dialog.job))
        ):
            window.notify(
                "Wait for the current build or delivery action before opening a saved review."
            )
            return
        saved = json.loads(row["settings"])
        saved.pop("origin_channel", None)
        saved.pop("private_origin", None)
        saved.pop("model_choice", None)
        bud = saved.pop("bud", None)
        if bud and not live_bud(self.queue.window, bud, self.workspace):
            self.queue.window.notify("Bud settings changed. Send a fresh request.")
            return
        teammate = saved.pop("ai_teammate", None)
        if teammate:
            live = next(
                (
                    r
                    for r in window.account_dialog.snapshot.get("ai_teammates", [])
                    if r["id"] == teammate["id"] and r["workspace_id"] == self.workspace
                ),
                None,
            )
            if not live or live["paused"] or live["version"] != teammate["version"]:
                window.notify("Teammate settings changed. Send a fresh assignment.")
                return
            if teammate["config"]["role"] != "engineering":
                window.notify(
                    "This teammate completed an analysis, with no code changes to review."
                )
                return
        if saved != scope(binding(window)):
            window.notify("Reconnect this build's original project settings before reviewing it.")
            return
        allowed = authorize(window.account_dialog.snapshot, self.workspace, self.user)
        channels = set(json.loads(row["channels"]))
        if not channels <= allowed:
            window.notify("Source access changed. Start a new build with your current access.")
            return
        self.queue.ledger.pause_user(self.user)
        if current:
            current.invalidate()
        from aedrova.desktop.builds import BuildDialog

        studio = BuildDialog(window, row["task"])
        studio.teammate = teammate
        studio.bud = None  # only the agent builds
        window.build_dialog = studio
        studio.project = Path(row["project"])
        studio.baseline = row["baseline"]
        studio.context = SimpleNamespace(channel_ids=channels)
        try:
            studio.command_results = json.loads(
                (studio.project.parent / "observed-checks.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            studio.command_results = []
        studio.review_available = True
        studio.verification = "unknown"
        self.show_review(studio)

    def show_review(self, studio):
        studio.open_review()

    def open_folder(self):
        if self.valid():
            row = self.selected()
            if row and row["project"] and Path(row["project"]).is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(row["project"]))


class RunHistory(RunActions, AppDialog):
    def __init__(self, queue):
        super().__init__(queue.window)
        self.queue = queue
        self.user, self.workspace = queue.identity(), queue.window.workspace_id
        self.setObjectName("BuildsWindow")
        self.setWindowTitle("Aedrova · Builds")
        self.resize(720, 600)
        layout = QVBoxLayout(self)
        frame(layout)
        layout.addWidget(label("Builds", "heading"))
        layout.addWidget(
            label(
                "One build runs at a time on this Mac. Pick one to see what it made.",
                "muted",
                wrap=True,
            )
        )
        shared = button("Shared build reviews…", role="outline")
        shared.clicked.connect(self.open_shared)
        self.list = QListWidget()
        self.list.setProperty("accountList", True)
        self.list.setAccessibleName("Your builds")
        layout.addWidget(self.list, 1)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setAccessibleName("Build details")
        self.details.setMinimumHeight(150)
        layout.addWidget(self.details, 1)
        self.usage = QPlainTextEdit()
        self.usage.setReadOnly(True)
        self.usage.setAccessibleName("Model usage for this build")
        self.usage.setMaximumHeight(100)
        self.usage.hide()
        self.usage_toggle = button("Show usage details", role="outline")
        self.usage_toggle.clicked.connect(self.toggle_usage)
        links = QHBoxLayout()
        links.addWidget(self.usage_toggle)
        links.addWidget(shared)
        links.addStretch()
        layout.addWidget(self.usage)
        layout.addLayout(links)
        self.retry = button("Retry", role="primary")
        self.cancel = button("Cancel queued", role="outline")
        self.folder = button("Open saved files", role="outline")
        self.review = button("Review result", role="outline")
        layout.addLayout(actions(self.cancel, self.folder, self.review, self.retry))
        self.list.currentRowChanged.connect(self.select)
        self.retry.clicked.connect(self.resume)
        self.cancel.clicked.connect(self.cancel_selected)
        self.folder.clicked.connect(self.open_folder)
        self.review.clicked.connect(self.review_result)
        self.rows = []
        self.refresh()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)

    def toggle_usage(self):
        show = self.usage.isHidden()
        self.usage.setVisible(show)
        self.usage_toggle.setText("Hide usage details" if show else "Show usage details")

    def lead(self, primary):
        """One filled action, for what this build most likely needs next."""
        for control in (self.review, self.retry, self.folder, self.cancel):
            role = "primary" if control is primary else "outline"
            if control.property("role") != role:
                control.setProperty("role", role)
                control.style().unpolish(control)
                control.style().polish(control)
            control.setVisible(control.isEnabled())

    def open_shared(self):
        if self.valid():
            from aedrova.desktop.build_evidence import SharedBuilds

            self.shared_dialog = SharedBuilds(self.queue.window)
            self.shared_dialog.show()

    def valid(self):
        try:
            if (
                self.user != self.queue.identity()
                or self.workspace != self.queue.window.workspace_id
            ):
                raise PermissionError()
            authorize(self.queue.window.account_dialog.snapshot, self.workspace, self.user)
            return True
        except (PermissionError, AttributeError):
            self.details.clear()
            self.usage.clear()
            self.list.clear()
            self.close()
            return False

    def refresh(self):
        if not self.valid():
            return
        index = self.list.currentRow()
        rows = self.queue.ledger.rows(self.user, self.workspace)
        if rows != self.rows:
            self.rows = rows
            self.list.clear()
            self.list.addItems(
                [f"{r['state'].replace('_', ' ').capitalize()} · {r['task'][:100]}" for r in rows]
            )
            self.list.setCurrentRow(max(0, min(index, len(rows) - 1)))
        self.select(self.list.currentRow())

    def selected(self):
        index = self.list.currentRow()
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def select(self, _index):
        row = self.selected()
        can = offers(self.queue, row)
        self.retry.setEnabled(bool(can["retry"]))
        self.retry.setText(can["retry"] or "Start fresh attempt")
        self.cancel.setEnabled(can["cancel"])
        self.folder.setEnabled(can["folder"])
        self.review.setEnabled(can["review"])
        if not row:
            self.details.clear()
            self.usage.clear()
            self.lead(None)
            return
        self.lead(self.review if self.review.isEnabled() else self.retry)
        usage = self.queue.ledger.usage(row["id"], self.user, self.workspace)
        lines = [row["task"], "", STATE_WORDS.get(row["state"], row["state"].capitalize())]
        if row.get("summary"):
            count, added, removed, files = json.loads(row["summary"])
            lines.append(f"{count} files changed · +{added} −{removed}")
            lines.extend("  " + str(name) for name in files[:12])
        lines.append("")
        from aedrova.agents.checks import STATUS

        for check in self.queue.ledger.checks_for(row["id"], self.user, self.workspace):
            prefix = (
                "Final checks" if check["attempt"] == 4 else f"Before repair {check['attempt'] + 1}"
            )
            lines.append(f"{prefix} · {STATUS.get(check['state'], 'Unverified')}")
        latest = getattr(self.queue.window, "build_dialog", None)
        if (
            latest
            and not latest.invalidated
            and latest.user == self.user
            and latest.workspace == self.workspace
            and getattr(latest, "run_id", None) == row["id"]
        ):
            lines.extend([latest.status.text(), latest.response.toPlainText(), ""])
            if latest.output.toPlainText().strip():
                lines.extend(["Build activity", latest.output.toPlainText(), ""])
        elif row["state"] in {"failed", "interrupted", "cancelled"}:
            if row.get("problem"):
                lines.extend(["Why it stopped", plain_error(row["problem"]), ""])
            lines.extend(
                [
                    "This run stopped. Inspect saved files before retrying. "
                    "Detailed provider output is kept only for the current session.",
                    "",
                ]
            )
        spent = ["Model usage for this build (not a bill; missing values are unknown):"]
        for entry in usage:
            spent.append(
                f"{entry['phase']} · {entry['seconds']:.1f}s · "
                f"input {entry['input_tokens']} · output {entry['output_tokens']}"
            )
        if row.get("problem") and plain_error(row["problem"]) != row["problem"]:
            spent.extend(["", "Technical detail", row["problem"]])
        for box, words in ((self.details, lines), (self.usage, spent)):
            text = "\n".join(words)
            if box.toPlainText() != text:  # a refresh each second must not reset scrolling
                box.setPlainText(text)


def execution_queue(window):
    queue = getattr(window, "execution_queue", None)
    if queue is None:
        queue = ExecutionQueue(window)
        window.execution_queue = queue
    return queue


def live_bud(window, bud, workspace):
    return any(
        r["id"] == bud["id"] and r["workspace_id"] == workspace and r["version"] == bud["version"]
        for r in window.account_dialog.snapshot.get("dots", [])
    )
