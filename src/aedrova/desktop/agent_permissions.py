"""Account/workspace-scoped composer permissions and immediate revocation."""

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

from aedrova.agents.permissions import MODES, normalize
from aedrova.desktop.controls import AppDialog
from aedrova.desktop.dialog_frame import actions, frame, sheet
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.icons import icon
from aedrova.desktop.projects import binding
from aedrova.desktop.theme import permission_warning


class FullAccessDialog(AppDialog):
    """One deliberate, project-scoped choice without the native question-mark box."""

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("FullAccessConfirmation")
        self.setWindowTitle("Aedrova · Project permissions")
        self.setModal(True)
        self.setMinimumWidth(360)
        self.resize(460, 340)
        layout = QVBoxLayout(self)
        frame(layout)
        mark = QLabel()
        mark.setFixedSize(32, 32)
        mark.setPixmap(icon("permission_full", permission_warning(window.theme)[0]).pixmap(28, 28))
        mark.setAccessibleName("Full project access")
        layout.addWidget(mark)
        layout.addWidget(label("Allow full project access?", "heading", wrap=True))
        layout.addWidget(
            label(
                "Aedrova can edit files and run commands in this project’s isolated build copy "
                "without asking each time.",
                wrap=True,
            )
        )
        folder = binding(window).get("folder", "")
        scope = label(Path(folder).name if folder else "Current workspace project", wrap=True)
        scope.setObjectName("FullAccessScope")
        scope.setToolTip(folder or "Applies only to this account and workspace’s project.")
        layout.addWidget(scope)
        layout.addWidget(
            label(
                "Applying or publishing still needs review. "
                "Network and secret protections stay on. "
                "You can change this anytime.",
                "muted",
                wrap=True,
            )
        )
        layout.addSpacing(4)
        self.cancel = button("Keep current access", role="outline")
        self.cancel.setAutoDefault(False)
        self.cancel.setDefault(True)
        self.cancel.clicked.connect(self.reject)
        self.confirm = button("Enable full access")
        self.confirm.setObjectName("ConfirmFullAccess")
        self.confirm.setAutoDefault(False)
        self.confirm.clicked.connect(self.accept)
        layout.addLayout(actions(self.cancel, self.confirm))
        sheet(self)
        self.cancel.setFocus(Qt.FocusReason.OtherFocusReason)


def key(window, workspace=None):
    user = window.current_user()
    return f"agent-permissions/{user.id}/{workspace or window.workspace_id}" if user else None


def mode(window, workspace=None):
    setting = key(window, workspace)
    return normalize(window.settings.value(setting, "ask")) if setting else "ask"


def allow_key(window, workspace=None):
    user = window.current_user()
    return f"agent-allow/{user.id}/{workspace or window.workspace_id}" if user else None


def allowed_rules(window, workspace=None):
    """The kinds of action the person chose Always allow for in this project."""
    setting = allow_key(window, workspace)
    if not setting:
        return []
    try:
        stored = json.loads(window.settings.value(setting, "[]"))
    except (ValueError, TypeError):
        return []
    return [rule for rule in stored if isinstance(rule, dict)] if isinstance(stored, list) else []


def remember(window, rule, workspace=None):
    setting = allow_key(window, workspace)
    if not setting or not isinstance(rule, dict):
        return
    stored = allowed_rules(window, workspace)
    if rule not in stored:
        window.settings.setValue(setting, json.dumps([*stored, rule]))
        window.settings.sync()


def forget_rule(window, rule, workspace=None):
    """Take back one remembered rule and leave the others."""
    setting = allow_key(window, workspace)
    if not setting:
        return
    remaining = [stored for stored in allowed_rules(window, workspace) if stored != rule]
    window.settings.setValue(setting, json.dumps(remaining))
    window.settings.sync()


def revoke_rules(window, workspace=None):
    setting = allow_key(window, workspace)
    if setting:
        window.settings.remove(setting)
        window.settings.sync()


def sync_choice(control, value, enabled):
    control.blockSignals(True)
    control.setCurrentIndex(control.findData(value))
    control.setToolTip(MODES[value][1])
    control.setProperty("permissionMode", value)
    control.style().unpolish(control)
    control.style().polish(control)
    control.update()
    control.setEnabled(enabled)
    control.blockSignals(False)


def sync(window):
    value, enabled = mode(window), bool(key(window))
    for composer in (window.composer, window.thread_composer):
        control = getattr(composer, "permissions", None)
        if control:
            sync_choice(control, value, enabled)
    build = getattr(window, "build_dialog", None)
    if build and hasattr(build, "sync_permissions"):
        build.sync_permissions()


def change(window, value):
    value = normalize(value)
    setting = key(window)
    if not setting or value == mode(window):
        sync(window)
        return
    previous = mode(window)
    workspace = window.workspace_id
    folder = binding(window, workspace).get("folder")
    if value == "full":
        if FullAccessDialog(window).exec() != QDialog.DialogCode.Accepted:
            sync(window)
            return
        if (
            key(window) != setting
            or mode(window) != previous
            or binding(window, workspace).get("folder") != folder
        ):
            sync(window)
            return

    window.settings.setValue(setting, value)
    window.settings.sync()
    sync(window)
    dialog = getattr(window, "build_dialog", None)
    if dialog and dialog.workspace == window.workspace_id and dialog.pending:
        # The work keeps going under the new access; it never starts over.
        dialog.access_changed(value)
