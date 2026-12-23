import re

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from aedrova.desktop.controls import AppDialog
from aedrova.desktop.dialog_frame import actions, frame, heading, sheet
from aedrova.desktop.dialogs import button, label

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def open_workspace_join_code(window, workspace, *, new_workspace=False):
    """Show the join code. For a workspace just made, the project card follows it."""
    connected = getattr(window, "connected", None)
    if not connected or not connected.active or str(window.workspace_id) != str(workspace):
        return False
    account = connected.account
    user = getattr(account.service, "user", None)
    if not user or not any(
        str(member.get("user_id")) == str(user.id)
        and str(member.get("workspace_id")) == str(workspace)
        and member.get("role") in {"owner", "admin"}
        for member in account.snapshot.get("members", [])
    ):
        return False
    previous = getattr(window, "onboarding_team_invite", None)
    if previous is not None and not previous.closed:
        return True
    invite = TeamInviteDialog(window, workspace, connected)
    window.onboarding_team_invite = invite
    invite.finished.connect(lambda _: window.composer.editor.setFocus())
    if new_workspace:
        from aedrova.desktop.project_gate import require_project

        invite.finished.connect(lambda _: require_project(window, workspace))
    invite.open()
    return True


class TeamInviteDialog(AppDialog):
    def __init__(self, window, workspace, connected):
        super().__init__(window)
        self.setWindowTitle("Invite your team")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumWidth(410)
        self.workspace = workspace
        self.connected = connected
        self.finished.connect(lambda _: setattr(self, "closed", True))
        self.closed = False

        layout = QVBoxLayout(self)
        frame(layout)
        heading(
            layout, "Invite your team", "Teammates can enter this code when joining a workspace."
        )
        email_row = QHBoxLayout()
        self.invite_email = QLineEdit()
        self.invite_email.setObjectName("InviteEmail")
        self.invite_email.setPlaceholderText("Invite by email")
        self.invite_email.setAccessibleName("Invite by email")
        email_row.addWidget(self.invite_email, 1)
        self.invite_button = button("Invite", "Create a single-use invitation", "outline")
        self.invite_button.setEnabled(False)
        self.invite_email.textChanged.connect(
            lambda text: self.invite_button.setEnabled(bool(EMAIL.match(text.strip())))
        )
        self.invite_button.clicked.connect(self.invite_by_email)
        email_row.addWidget(self.invite_button)
        layout.addLayout(email_row)
        self.invite_result = label("", "muted", wrap=True)
        self.invite_result.hide()
        layout.addWidget(self.invite_result)
        layout.addWidget(self.people_section(connected, workspace))
        public = QHBoxLayout()
        public.addWidget(label("Public link"))
        public.addStretch(1)
        self.public_switch = QPushButton("Off")
        self.public_switch.setObjectName("FollowSwitch")
        self.public_switch.setCheckable(True)
        self.public_switch.setEnabled(False)
        self.public_switch.setAccessibleName("Public link")
        public.addWidget(self.public_switch)
        layout.addLayout(public)
        self.public_note = label(
            "Only people you invite can join. Public links are not available yet.",
            "muted",
            wrap=True,
        )
        layout.addWidget(self.public_note)

        row = QHBoxLayout()
        self.code = label("")
        font = self.code.font()
        font.setPointSize(22)
        self.code.setFont(font)
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.code.setAccessibleName("Workspace join code")
        row.addWidget(self.code, 1)
        self.copy = button("Copy", "Copy join code", "outline")
        self.copy.setObjectName("CopyLink")
        self.copy.setEnabled(False)
        self.copy.clicked.connect(lambda: self.copy_code())
        row.addWidget(self.copy)
        self.copy_message = button("Copy invite", "Copy invitation message", "outline")
        self.copy_message.setEnabled(False)
        self.copy_message.clicked.connect(lambda: self.copy_code(invitation=True))
        row.addWidget(self.copy_message)
        layout.addLayout(row)

        self.status = label("", "muted", wrap=True)
        layout.addWidget(self.status)
        self.retry = button("Try again", role="outline")
        self.retry.clicked.connect(self.load_code)
        self.retry.hide()
        done = button("Open workspace", role="primary")
        done.clicked.connect(self.accept)
        layout.addLayout(actions(self.retry, done))
        sheet(self)
        QTimer.singleShot(0, self.load_code)

    def invite_by_email(self):
        """Makes a single-use code tied to the address. No email is sent: the person shares it."""
        address = self.invite_email.text().strip()
        service = self.connected.account.service
        self.invite_button.setEnabled(False)

        def request():
            try:
                return service.rpc(
                    "create_invitation",
                    {"p_workspace": self.workspace, "p_email": address, "p_role": "member"},
                )
            except Exception:
                return None

        def received(code):
            if self.closed:
                return
            self.invite_result.show()
            if not isinstance(code, str) or not code:
                self.invite_result.setText("Couldn’t create the invitation. Try again.")
                self.invite_button.setEnabled(True)
                return
            QApplication.clipboard().setText(code)
            self.invite_result.setText(
                f"Code for {address}: {code} (copied). Single use, no email is sent. "
                "Send it to them yourself."
            )

        if not self.connected.enqueue(
            ("workspace-invite", self.workspace, address), request, received
        ):
            received(None)

    def people_section(self, connected, workspace):
        """Who already has access, with the role each one holds."""
        box = QFrame()
        box.setObjectName("SharePeople")
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 4, 0, 4)
        column.setSpacing(6)
        snapshot = connected.account.snapshot
        names = {
            str(e.get("user_id")): e.get("display_name") or "Teammate"
            for e in snapshot.get("directory", [])
            if str(e.get("workspace_id")) == str(workspace)
        }
        for member in snapshot.get("members", []):
            if str(member.get("workspace_id")) != str(workspace):
                continue
            row = QHBoxLayout()
            row.addWidget(label(names.get(str(member.get("user_id")), "Teammate")))
            row.addStretch(1)
            row.addWidget(label(str(member.get("role", "member")).capitalize(), "muted"))
            column.addLayout(row)
        team = QHBoxLayout()
        team.addWidget(label("Anyone with the join code"))
        team.addStretch(1)
        team.addWidget(label("Joins as member", "muted"))
        column.addLayout(team)
        box.setAccessibleName("People with access")
        return box

    def load_code(self):
        self.status.setText("Creating a join code…")
        self.retry.hide()
        service = self.connected.account.service

        def request():
            try:
                return service.rpc("create_workspace_join_code", {"p_workspace": self.workspace})
            except Exception:
                return None

        def received(code):
            if self.closed or self.connected.account.service is not service:
                return
            if not isinstance(code, str) or not code:
                self.status.setText("Couldn’t create a join code. Try again or open the workspace.")
                self.retry.show()
                return
            self.code.setText(code)
            self.copy.setEnabled(True)
            self.copy_message.setEnabled(True)
            self.status.setText("Valid for 7 days or 20 joins. Share it only with your team.")

        if not self.connected.enqueue(("workspace-join-code", self.workspace), request, received):
            received(None)

    def copy_code(self, *, invitation=False):
        code = self.code.text()
        if invitation:
            QApplication.clipboard().setText(f"Join my Aedrova workspace with this code: {code}")
            self.copy_message.setText("Copied")
        else:
            QApplication.clipboard().setText(code)
            self.copy.setText("Copied")
