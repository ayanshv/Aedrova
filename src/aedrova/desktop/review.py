"""Concrete file review, local application and separately approved GitHub delivery."""

import threading
from uuid import uuid4

from PySide6.QtCore import Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from aedrova.agents.context import authorize
from aedrova.delivery.files import apply_review, make_review
from aedrova.delivery.github import GitHub, prepare_publication, publish
from aedrova.delivery.preview import StaticPreview
from aedrova.desktop.controls import AppDialog
from aedrova.desktop.dialog_frame import actions, frame, sheet
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.projects import Job, binding, open_editor, open_project

ADDED, REMOVED = QColor(52, 199, 89, 48), QColor(255, 69, 58, 44)


def plural(count, noun):
    return f"{count} {noun}{'' if count == 1 else 's'}"


def change_kind(change):
    return "New" if change.before is None else "Deleted" if change.after is None else "Edited"


def summary_line(changes):
    """'1 file added · 26 lines', in words a person checking their project would use."""
    kinds = [change_kind(change) for change in changes]
    words = (("New", "added"), ("Edited", "edited"), ("Deleted", "deleted"))
    parts = [f"{plural(kinds.count(k), 'file')} {w}" for k, w in words if k in kinds]
    counts = [change.line_counts() for change in changes]
    added = sum(a or 0 for a, _ in counts)
    removed = sum(r or 0 for _, r in counts)
    if added:
        parts.append(f"+{plural(added, 'line')}")
    if removed:
        parts.append(f"−{plural(removed, 'line')}")
    return " · ".join(parts) or "No changes"


def code_rows(change):
    """(text, colour) per line: a new file reads as code, an edit shows only what changed."""
    diff = change.diff()
    if not diff.startswith(("---", "Executable permission")):
        return [(line, None) for line in diff.splitlines()]  # binary, too large or empty
    rows = []
    for line in diff.splitlines():
        if line.startswith(("--- ", "+++ ")):
            continue
        if line.startswith("@@"):
            if rows:
                rows.append(("⋯", None))
        elif change.before is None:
            rows.append((f"{len(rows) + 1:>4}  {line[1:]}", None))
        elif line.startswith("+"):
            rows.append(("+ " + line[1:], ADDED))
        elif line.startswith("-"):
            rows.append(("− " + line[1:], REMOVED))
        else:
            rows.append(("  " + line[1:], None))
    return rows


class StatusLine(QLabel):
    """Takes no room until there is something to say."""

    def setText(self, text):  # noqa: N802
        super().setText(text)
        self.setVisible(bool(text))


class ConfirmDialog(AppDialog):
    """One clear yes or no, in place of the native question-mark box."""

    def __init__(self, parent, title, message, detail, action):
        super().__init__(parent)
        self.setObjectName("ReviewConfirmation")
        self.setWindowTitle("Aedrova · Please confirm")
        self.setModal(True)
        self.setMinimumWidth(360)
        self.resize(460, 240)
        layout = QVBoxLayout(self)
        frame(layout)
        layout.addWidget(label(title, "heading", wrap=True))
        self.message = label(message, wrap=True)
        layout.addWidget(self.message)
        self.detail = label(detail, "muted", wrap=True)
        layout.addWidget(self.detail)
        layout.addStretch()
        self.cancel = button("Cancel", role="outline")
        self.cancel.setAutoDefault(False)
        self.cancel.setDefault(True)
        self.cancel.clicked.connect(self.reject)
        self.confirm = button(action, role="primary")
        self.confirm.setAutoDefault(False)
        self.confirm.clicked.connect(self.accept)
        layout.addLayout(actions(self.cancel, self.confirm))
        sheet(self)
        self.cancel.setFocus(Qt.FocusReason.OtherFocusReason)


def confirm_action(parent, title, message, detail, action):
    asked = ConfirmDialog(parent, title, message, detail, action)
    return asked.exec() == QDialog.DialogCode.Accepted


class ReviewDialog(AppDialog):
    state = Signal(str, object)

    def __init__(self, studio):
        super().__init__(studio)
        self.studio, self.window = studio, studio.window
        self.review = self.publication = self.job = self.preview = None
        self.cancelled = threading.Event()
        self.callback = None
        self.setWindowTitle("Aedrova · Review & deliver")
        self.resize(900, 700)
        layout = QVBoxLayout(self)
        frame(layout)
        self.title = label("Review changes", "heading")
        layout.addWidget(self.title)
        self.summary = label("Nothing reaches your project until you apply it.", "muted", wrap=True)
        layout.addWidget(self.summary)
        self.status = StatusLine()
        self.status.setProperty("role", "muted")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setText("Reading changes…")
        layout.addWidget(self.status)
        content = QHBoxLayout()
        content.setSpacing(12)
        self.files = QListWidget()
        self.files.setProperty("accountList", True)
        self.files.setAccessibleName("Changed files")
        self.files.setFixedWidth(220)
        self.diff = QPlainTextEdit()
        self.diff.setReadOnly(True)
        self.diff.setAccessibleName("File changes")
        self.diff.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.diff.setStyleSheet("font-family: Menlo, Consolas, monospace; font-size: 12px;")
        content.addWidget(self.files)
        content.addWidget(self.diff, 1)
        layout.addLayout(content, 1)
        # What a GitHub publication will do. It must be on screen before that approval.
        self.scope = StatusLine()
        self.scope.setProperty("role", "muted")
        self.scope.setTextFormat(Qt.TextFormat.PlainText)
        self.scope.setWordWrap(True)
        self.scope.setVisible(False)
        layout.addWidget(self.scope)
        self.connect_repository = button("Connect a GitHub repository…", role="outline")
        self.connect_repository.clicked.connect(self.open_project_connection)
        self.connect_repository.hide()
        layout.addWidget(self.connect_repository, alignment=Qt.AlignmentFlag.AlignLeft)

        self.refresh_button = button("Refresh", role="outline")
        self.ide = button("Open in editor", role="outline")
        self.prepare_button = button("Prepare GitHub review", role="outline")
        self.publish_button = button("Publish branch & draft PR…", role="outline")
        self.publish_button.setEnabled(False)
        self.evidence_button = button("Requirements & evidence…", role="outline")
        self.evidence_button.clicked.connect(self.open_evidence)
        self.evidence_dialog = None
        self.more = QWidget()
        more = QVBoxLayout(self.more)
        more.setContentsMargins(0, 0, 0, 0)
        more.addLayout(
            actions(
                self.refresh_button,
                self.ide,
                self.evidence_button,
                self.prepare_button,
                self.publish_button,
            )
        )
        self.details = label("", "muted", wrap=True)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        more.addWidget(self.details)
        self.more.hide()
        layout.addWidget(self.more)

        bottom = QHBoxLayout()
        self.more_button = button("More options", role="outline")
        self.more_button.setCheckable(True)
        self.more_button.toggled.connect(self.show_more)
        bottom.addWidget(self.more_button)
        bottom.addStretch()
        self.open_folder_button = button("Open project folder", role="outline")
        self.open_folder_button.clicked.connect(self.open_destination)
        self.open_folder_button.hide()
        self.preview_button = button("Preview", role="outline")
        self.apply_button = button("Apply to project", role="primary")
        for control in (self.open_folder_button, self.preview_button, self.apply_button):
            bottom.addWidget(control)
        layout.addLayout(bottom)
        self.recovery = ""

        self.files.currentRowChanged.connect(self.selected)
        self.refresh_button.clicked.connect(self.refresh)
        self.ide.clicked.connect(self.open_ide)
        self.preview_button.clicked.connect(self.open_preview)
        self.apply_button.clicked.connect(self.apply)
        self.prepare_button.clicked.connect(self.prepare)
        self.publish_button.clicked.connect(self.publish)
        studio.account.session_closed.connect(self.revoke)
        self.refresh()

    def set_busy(self, value):
        for control in (
            self.refresh_button,
            self.ide,
            self.preview_button,
            self.apply_button,
            self.prepare_button,
        ):
            control.setEnabled(not value and not self.cancelled.is_set())
        self.publish_button.setEnabled(
            not value and self.publication is not None and not self.cancelled.is_set()
        )

    def run(self, operation, completed, *, publishing=False):
        if self.job or self.cancelled.is_set():
            return
        self.set_busy(True)
        self.callback = completed
        self.status.setText("Checking access and preparing the action…")

        self.job = True

        def connect():
            try:
                return {"service": self.studio.account.service.fork_for_context()}
            except Exception:
                return {"error": "Could not verify workspace access. Sign in and retry."}

        def connected(result):
            if "error" in result:
                self.job_finished(result)
                return
            service = result["service"]
            if self.cancelled.is_set():
                service.close_context()
                self.job = None
                return

            def guard():
                if self.cancelled.is_set() or self.studio.invalidated:
                    raise PermissionError("Access changed or the review was cancelled.")

            def authorized_operation():
                try:
                    guard()
                    snapshot = service.snapshot()
                    allowed = authorize(snapshot, self.studio.workspace, self.studio.user)
                    if self.studio.context and not self.studio.context.channel_ids <= allowed:
                        raise PermissionError("Source access changed. Create a new build.")
                    if str(service.user.id) != self.studio.user:
                        raise PermissionError("The signed-in account changed.")
                    if publishing and not any(
                        m["workspace_id"] == self.studio.workspace
                        and m["user_id"] == self.studio.user
                        and m["role"] in {"owner", "admin"}
                        for m in snapshot["members"]
                    ):
                        raise PermissionError(
                            "A workspace owner or admin must approve GitHub publication."
                        )
                    guard()
                    return operation(guard)
                finally:
                    service.close_context()

            self.job = Job(authorized_operation)
            self.job.signals.finished.connect(self.job_finished)
            from aedrova.desktop.jobs import start as start_job

            start_job(self.job)

        if not self.window.connected.enqueue(("review", id(self)), connect, connected):
            self.job = None
            self.set_busy(False)
            self.status.setText("Connection busy. Try again shortly.")
            self.state.emit("error", "Connection busy. Try again shortly.")

    @Slot(object)
    def job_finished(self, result):
        self.job = None
        if self.cancelled.is_set():
            value = result.get("value")
            if isinstance(value, StaticPreview):
                value.close()
            return
        self.set_busy(False)
        if "error" in result:
            self.publication = None
            self.publish_button.setEnabled(False)
            self.status.setText(result["error"])
            self.state.emit("error", result["error"])
        else:
            self.callback(result["value"])

    def refresh(self):
        self.publication = None
        self.scope.setText("")
        self.run(lambda guard: make_review(self.studio.project), self.loaded)

    def show_more(self, visible):
        self.more.setVisible(visible)
        self.more_button.setText("Fewer options" if visible else "More options")

    def show_details(self):
        if not self.review:
            return
        lines = [f"Saves to: {self.review.source}", f"Review fingerprint: {self.review.digest}"]
        if self.recovery:
            lines.append(f"Recovery copy: {self.recovery}")
        self.details.setText("\n".join(lines))

    def open_destination(self):
        if self.review:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.review.source)))

    def loaded(self, review):
        self.review = review
        self.title.setText(review.source.name)
        self.summary.setText(summary_line(review.changes))
        self.files.clear()
        for change in review.changes:
            self.files.addItem(f"{change.path}  ·  {change_kind(change)}")
            self.files.item(self.files.count() - 1).setToolTip(change.path)
        if review.changes:
            self.files.setCurrentRow(0)
        else:
            self.diff.setPlainText("This build made no changes to your project.")
        self.preview_button.setVisible(
            any(c.after and c.path.endswith((".html", ".htm")) for c in review.changes)
        )
        self.status.setText("")
        self.apply_button.setText("Apply to project")
        self.open_folder_button.hide()
        self.show_details()
        self.apply_button.setEnabled(bool(review.changes))
        self.prepare_button.setEnabled(bool(review.changes))
        self.state.emit("loaded", review)

    def open_evidence(self):
        if not self.review or self.job or self.cancelled.is_set():
            return
        from aedrova.desktop.build_evidence import SharedBuilds

        try:
            self.evidence_dialog = SharedBuilds(self.window, studio=self.studio, review=self.review)
            self.evidence_dialog.show()
        except (ValueError, OSError) as error:
            self.status.setText(str(error))

    def selected(self, row):
        if not (self.review and 0 <= row < len(self.review.changes)):
            return
        rows = code_rows(self.review.changes[row])
        self.diff.setPlainText("\n".join(text for text, _ in rows))
        marks = []
        for number, (_, colour) in enumerate(rows):
            if colour is None:
                continue
            mark = QTextEdit.ExtraSelection()
            mark.format = QTextCharFormat()
            mark.format.setBackground(colour)
            mark.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            mark.cursor = QTextCursor(self.diff.document().findBlockByNumber(number))
            marks.append(mark)
        self.diff.setExtraSelections(marks)

    def open_ide(self):
        try:
            open_editor(self.window, self.studio.project)
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))

    def open_preview(self):
        if self.preview:
            self.preview.close()
            self.preview = None
            self.preview_button.setText("Preview")
            return
        self.run(lambda guard: StaticPreview(self.studio.project), self.preview_ready)

    def preview_ready(self, preview):
        self.preview = preview
        self.preview_button.setText("Stop preview")
        self.status.setText(
            "Local static preview. Network fetches and form submissions are blocked."
        )
        QDesktopServices.openUrl(QUrl(preview.url))

    def apply(self, checked=False, *, confirmed=False):
        """`confirmed` means the caller already showed this exact scope and got a yes."""
        if not self.review or not self.review.changes:
            return
        count = len(self.review.changes)
        if not confirmed and not confirm_action(
            self,
            "Apply changes?",
            f"{plural(count, 'file')} will change in {self.review.source.name}.",
            "A recovery copy is kept, and nothing is committed or pushed. If you edited these "
            "files since the build, nothing is applied.",
            "Apply changes",
        ):
            return
        self.run(lambda guard: apply_review(self.review, guard=guard), self.applied)

    def applied(self, receipt):
        self.recovery = str(receipt)
        self.show_details()
        self.status.setText(f"Applied to {self.review.source.name}. A recovery copy was kept.")
        self.apply_button.setText("Applied")
        self.apply_button.setEnabled(False)
        self.open_folder_button.show()
        self.record_delivery("local_apply", "Reviewed changes applied locally")
        self.state.emit("applied", str(receipt))
        self.studio.repository.setText(str(self.review.source))

    def prepare(self):
        if not self.review:
            return
        repo = binding(self.window, self.studio.workspace).get("repository")
        if not repo:
            self.status.setText("Connect a repository to publish this review.")
            self.state.emit("needs_repository", None)
            self.connect_repository.show()
            self.connect_repository.setFocus()
            return
        self.connect_repository.hide()
        self.run(
            lambda guard: prepare_publication(
                GitHub(), repo, self.review, self.studio.request.toPlainText()
            ),
            self.prepared,
            publishing=True,
        )

    def open_project_connection(self):
        if self.window.workspace_id != self.studio.workspace:
            self.status.setText("Switch back to this review’s workspace to connect a repository.")
            return
        open_project(self.window)

    def prepared(self, publication):
        self.publication = publication
        visibility = "PRIVATE" if publication.private else "PUBLIC: anyone can see uploaded code"
        self.scope.setText(
            f"{visibility}\nPR title: {publication.title}\n"
            f"Repository: {publication.repository}\nNew branch: "
            f"{publication.branch}\nBase: {publication.base_branch} at "
            f"{publication.base_sha}\nReview: {publication.review_digest}\nOnly the "
            f"displayed changed files will be uploaded. No chat context is included."
        )
        self.status.setText("Ready for approval. This scope expires in ten minutes.")
        self.more_button.setChecked(True)
        self.publish_button.setEnabled(True)
        self.state.emit("prepared", publication)

    def publish(self, checked=False, *, confirmed=False):
        if not self.publication or not self.review:
            return
        if not confirmed and not confirm_action(
            self,
            "Publish this review to GitHub?",
            self.scope.text(),
            "This creates a new branch and a draft pull request.",
            "Create draft pull request",
        ):
            return
        publication, review = self.publication, self.review
        self.publication = None
        self.run(
            lambda guard: publish(GitHub(), publication, review, authorized=True, guard=guard),
            self.published,
            publishing=True,
        )

    def published(self, result):
        self.status.setText(result["message"] + "\n" + result["url"])
        self.scope.setText(result["url"])
        self.record_delivery("draft_pr" if "/pull/" in result["url"] else "branch", result["url"])
        self.publish_button.setEnabled(False)
        self.state.emit("published", result)

    def record_delivery(self, kind, reference):
        identifier = getattr(self.studio, "evidence_id", None)
        if not identifier:
            return
        parameters = {
            "p_id": str(uuid4()),
            "p_build": identifier,
            "p_digest": self.review.digest,
            "p_kind": kind,
            "p_reference": reference,
        }

        def write():
            try:
                self.studio.account.service.record_build_delivery(parameters)
                return True
            except Exception:
                return False

        def synced(ok):
            if not ok:
                self.window.notify(
                    "Delivery succeeded, but its shared receipt could not sync. "
                    "The actual result remains in this review."
                )

        if not self.window.connected.enqueue(("delivery-receipt", identifier, kind), write, synced):
            synced(False)

    def revoke(self):
        self.cancelled.set()
        self.state.emit("revoked", None)
        if self.evidence_dialog:
            self.evidence_dialog.reject()
        if self.preview:
            self.preview.close()
            self.preview = None
        self.review = self.publication = None
        self.files.clear()
        self.diff.clear()
        self.scope.setText("")
        self.details.clear()
        self.status.setText("")
        self.hide()

    def closeEvent(self, event):  # noqa: N802

        self.revoke()
        event.accept()

    def reject(self):
        self.close()
