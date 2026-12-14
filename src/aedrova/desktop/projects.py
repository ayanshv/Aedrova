"""Per-account, per-workspace project bindings kept locally on this Mac."""

import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from aedrova.agents.runtime import readable_error
from aedrova.delivery.github import GitHub, repository_name
from aedrova.desktop.controls import AppDialog, CodingProviderChoice, choose_project
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.jobs import deliver, owns_signals

log = logging.getLogger(__name__)


def binding_key(user, workspace):
    return f"projects/{user}/{workspace}"


def binding(window, workspace=None):
    user = window.current_user()
    if not user:
        return {}
    value = window.settings.value(binding_key(str(user.id), workspace or window.workspace_id), "{}")
    try:
        data = json.loads(value)
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def save_binding(window, data, workspace=None, *, keep_access=False):
    user = window.current_user()
    if not user:
        raise PermissionError("Sign in before connecting a project.")
    scope = workspace or window.workspace_id
    if binding(window, scope).get("folder") != data.get("folder"):
        # A different folder starts careful again, unless Aedrova itself just made it empty:
        # then there is nothing in it to protect and the person's choice stands.
        if not keep_access:
            window.settings.remove(f"agent-permissions/{user.id}/{scope}")
        # What was remembered with Always allow belonged to the old project.
        window.settings.remove(f"agent-allow/{user.id}/{scope}")
        dialog = getattr(window, "build_dialog", None)
        if (
            dialog
            and dialog.workspace == scope
            and (dialog.pending or dialog.clarification or dialog.approved_plan)
        ):
            dialog.invalidate()
        if scope == window.workspace_id:
            from aedrova.desktop.agent_permissions import sync

            sync(window)
    window.settings.setValue(
        binding_key(str(user.id), workspace or window.workspace_id), json.dumps(data)
    )
    window.settings.sync()


def projects_root():
    documents = Path.home() / "Documents"
    return (documents if documents.is_dir() else Path.home()) / "Aedrova Projects"


def project_slug(task):
    words = [
        w
        for w in re.findall(r"[a-z0-9]+", str(task).lower())
        if w
        not in {
            "a",
            "an",
            "the",
            "me",
            "my",
            "please",
            "can",
            "could",
            "you",
            "build",
            "make",
            "create",
            "write",
            "i",
            "want",
            "need",
            "to",
            "locally",
            "only",
            "that",
            "for",
            "and",
            "with",
            "of",
            "in",
            "on",
            "start",
            "new",
            "project",
            "which",
        }
    ]
    return "-".join(words[:4])[:40].strip("-") or "new-project"


def ensure_project(window, task, root=None, *, fresh=False):
    """Give a first build somewhere to live: a fresh folder, connected for background builds.

    Without a project, "build me a calculator" had nowhere to put its files and fell back to
    pasting code. The folder is empty and new, so nothing existing is at risk, and the finished
    work still goes through the review step before it is applied.
    """
    saved = binding(window)
    if saved.get("folder") and not fresh:
        return None
    base = Path(root) if root else projects_root()
    base.mkdir(parents=True, exist_ok=True)
    name, folder, number = project_slug(task), None, 1
    while folder is None or folder.exists():
        folder = base / (name if number == 1 else f"{name}-{number}")
        number += 1
    folder.mkdir()
    data = {**saved, "folder": str(folder), "provider": saved.get("provider", "codex")}
    data.pop("repository", None)  # the old project's repository does not follow
    if "background_build" not in saved:  # an explicit choice, either way, is never overridden
        data["background_build"] = True
    save_binding(window, data, keep_access=True)
    return folder


def use_named_project(window, name, where="documents", home=None):
    """Create (or reuse) the folder the person asked for and make it this workspace's project."""
    base = Path(home) if home else Path.home()
    parent = {"desktop": base / "Desktop", "home": base}.get(where, base / "Documents")
    if not parent.is_dir():
        parent = base
    folder = parent / name
    if folder.exists() and not folder.is_dir():
        raise ValueError("A file with that name already exists there.")
    created = not folder.exists()
    folder.mkdir(exist_ok=True)
    saved = binding(window)
    data = {**saved, "folder": str(folder), "provider": saved.get("provider", "codex")}
    if "background_build" not in saved:
        data["background_build"] = True
    save_binding(window, data, keep_access=created)
    return folder


def windows_editor(name):
    """The editor's program file. Its `code` command is a script, which is not run directly."""
    folder, program = {
        "Visual Studio Code": ("Microsoft VS Code", "Code.exe"),
        "Cursor": ("cursor", "Cursor.exe"),
    }[name]
    roots = [os.getenv("LOCALAPPDATA", ""), os.getenv("PROGRAMFILES", "")]
    if roots[0]:
        roots[0] = str(Path(roots[0]) / "Programs")
    for root in filter(None, roots):
        candidate = Path(root) / folder / program
        if candidate.is_file():
            return str(candidate)
    return None


def open_editor(window, project):
    project = Path(project).resolve(strict=True)
    editor = window.settings.value("editor", "Visual Studio Code")
    if editor in {"Finder", "File Explorer"}:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(project)))
        return
    apps = {
        "Visual Studio Code": "com.microsoft.VSCode",
        "Cursor": "com.todesktop.230313mzl4w4u92",
        "Xcode": "com.apple.dt.Xcode",
    }
    if editor not in apps:
        raise ValueError("Choose an installed editor in Settings.")
    if sys.platform == "win32":
        program = windows_editor(editor) if editor != "Xcode" else None
        if not program:
            raise ValueError(f"Install {editor}, or choose another editor in Settings.")
        subprocess.Popen([program, str(project)])
        return
    try:
        result = subprocess.run(
            ["/usr/bin/open", "-b", apps[editor], str(project)], capture_output=True, timeout=10
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("The editor did not respond. Open it and retry.") from exc
    if result.returncode:
        raise ValueError(f"Install {editor}, or choose another editor in Settings.")


class JobSignals(QObject):
    finished = Signal(object)


@owns_signals()
class Job(QRunnable):
    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.signals = JobSignals()

    def run(self):
        try:
            result = {"value": self.operation()}
        except (ValueError, PermissionError) as exc:
            result = {"error": readable_error(exc, str(exc))}
        except Exception:
            # The person sees a calm sentence; the cause goes to the log for whoever debugs it.
            log.warning("A background action failed", exc_info=True)
            result = {
                "error": "The action did not finish. Check the connection and current "
                "state before retrying."
            }
        deliver(self.signals.finished, result)


class ProjectDialog(AppDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.workspace = window.workspace_id
        self.user = str(window.current_user().id)
        self.job = None
        self.connected_repo = ""
        data = binding(window)
        self.setWindowTitle("Aedrova · Project settings")
        self.setMinimumSize(760, 560)
        self.resize(940, 740)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        from aedrova.desktop.workspace_settings import WorkspaceSettingsView

        self.view = WorkspaceSettingsView(
            "Project settings",
            "Private to your account on this device, in " + window.workspace.name + ".",
        )
        outer.addWidget(self.view, 1)
        layout = self.view.add_section(
            "general", "Project connection", "Build copies protect your current files.", "folder"
        )
        self.folder = QLineEdit(data.get("folder", ""))
        self.folder.setAccessibleName("Project folder")
        self.folder.setFixedHeight(44)
        self.folder.setPlaceholderText("Paste a local folder path or choose a folder")
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.folder, 1)
        choose = button("Choose folder", "Choose project folder", "outline")
        choose.setMinimumHeight(44)
        choose.clicked.connect(self.choose)
        row.addWidget(choose)
        layout.addLayout(row)
        layout.addWidget(label("GitHub repository · optional", "title"))
        self.repository = QLineEdit(data.get("repository", ""))
        self.repository.setAccessibleName("GitHub repository")
        self.repository.setFixedHeight(44)
        self.repository.setPlaceholderText("owner/repository")
        self.repository.textChanged.connect(lambda: setattr(self, "connected_repo", ""))
        repo_row = QHBoxLayout()
        repo_row.setSpacing(12)
        repo_row.addWidget(self.repository, 1)
        layout.addLayout(repo_row)
        github = QHBoxLayout()
        github.setSpacing(8)
        self.check = button("Check connection", "Check GitHub connection", "outline")
        self.check.clicked.connect(self.check_github)
        github.addWidget(self.check)
        setup = button("Set up GitHub", "Set up GitHub · install or sign in", "outline")
        setup.clicked.connect(self.github_setup)
        github.addWidget(setup)
        github.addStretch()
        layout.addLayout(github)
        layout.addWidget(
            label(
                "GitHub uses your existing GitHub CLI login. Aedrova never asks for a "
                "token. Publishing requires a separate review and approval.",
                "muted",
                wrap=True,
            )
        )
        layout.addStretch(1)
        layout = self.view.add_section(
            "ai", "AI configuration", "Project execution follows workspace access rules.", "work"
        )
        layout.addWidget(label("Agent", "muted"))
        self.provider = CodingProviderChoice()
        self.provider.setAccessibleName("Agent")
        preferences = window.account_dialog.snapshot.get("agent_preferences", [])
        default = next(
            (p.get("provider", "auto") for p in preferences if p["workspace_id"] == self.workspace),
            "auto",
        )
        current = self.provider.findData(data.get("provider", default))
        self.provider.setCurrentIndex(current if current >= 0 else self.provider.findData("auto"))
        layout.addWidget(self.provider)
        self.auto_plan = QCheckBox("Plan and execute automatically")
        self.auto_plan.setToolTip("Let my agent plan and execute automatically")
        self.auto_plan.setChecked(data.get("background_build", data.get("auto_plan", True)))
        layout.addWidget(self.auto_plan)
        layout.addWidget(label("Always allowed in this project", "muted"))
        self.allowed_summary = label("", "muted", wrap=True)
        layout.addWidget(self.allowed_summary)
        self.revoke_allowed = button("Revoke all", "Revoke everything allowed", "outline")
        self.revoke_allowed.clicked.connect(self.revoke_always_allowed)
        layout.addWidget(self.revoke_allowed, 0, Qt.AlignmentFlag.AlignLeft)
        self.refresh_allowed()
        layout.addWidget(
            label(
                "Each explicit mention shares your accessible workspace chats with this provider "
                "and authorizes planning, edits and sandboxed test commands in a separate build "
                "copy, without further prompts. Project questions also share selected text "
                "files from this folder with your provider, excluding secrets and dependencies. "
                "Provider usage may be billed. Applying to your "
                "original folder and publishing still require approval. Turn this off anytime.",
                "muted",
                wrap=True,
            )
        )
        self.status = label(
            "Connect once, then start your next build from chat.", "muted", wrap=True
        )
        layout.addStretch(1)
        self.status.setContentsMargins(24, 0, 24, 0)
        outer.addWidget(self.status)
        footer = QWidget()
        footer.setObjectName("SettingsFooter")
        actions = QHBoxLayout(footer)
        actions.setContentsMargins(24, 16, 24, 20)
        actions.setSpacing(12)
        disconnect = button("Disconnect project", role="outline")
        disconnect.clicked.connect(self.disconnect)
        save = button("Save connection", role="primary")
        save.clicked.connect(self.save)
        actions.addWidget(disconnect)
        actions.addStretch()
        actions.addWidget(save)
        outer.addWidget(footer)
        window.account_dialog.session_closed.connect(self.revoke)

    def choose(self):
        path = choose_project(self, self.folder.text())
        if path:
            self.folder.setText(path)

    def github_setup(self):
        from aedrova.desktop.github_setup import open_github_setup

        open_github_setup(self.window)

    def check_github(self):
        if self.job:
            return
        try:
            repo = repository_name(self.repository.text())
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.check.setEnabled(False)
        self.status.setText("Checking repository access…")
        self.job = Job(lambda: GitHub().connection(repo))
        self.job.signals.finished.connect(self.checked)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object)
    def checked(self, result):
        self.job = None
        self.check.setEnabled(True)
        if not self.user:
            return
        if "error" in result:
            self.status.setText(result["error"])
        else:
            self.connected_repo = result["value"]["repository"]
            self.status.setText(
                "Connected to " + self.connected_repo + ". Each push is reviewed separately."
            )

    def save(self):
        if (
            not self.user
            or self.window.current_user() is None
            or str(self.window.current_user().id) != self.user
        ):
            return
        try:
            folder = self.folder.text().strip()
            if not folder:
                self.folder.setFocus()
                raise ValueError("Choose a project folder to save this connection.")
            try:
                root = Path(folder).expanduser().resolve(strict=True)
            except OSError as error:
                self.folder.setFocus()
                raise ValueError(
                    "That folder is unavailable. Choose an accessible project folder."
                ) from error
            if not root.is_dir() or root in {Path.home(), Path(root.anchor)}:
                self.folder.setFocus()
                raise ValueError("Choose a specific project folder.")
            repo = repository_name(self.repository.text()) if self.repository.text().strip() else ""
            data = binding(self.window, self.workspace)
            data.update(
                folder=str(root),
                repository=repo,
                auto_plan=self.auto_plan.isChecked(),
                background_build=self.auto_plan.isChecked(),
                provider=self.provider.currentData(),
            )
            save_binding(self.window, data, self.workspace)
            self.stop_revoked_build()
            self.window._render_pages()
            self.accept()
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))

    def stop_revoked_build(self):
        build = getattr(self.window, "build_dialog", None)
        if build and build.background_run and not build.background_authorized():
            build.cancel()

    def refresh_allowed(self):
        from aedrova.agents.allow_rules import describe_rules
        from aedrova.desktop.agent_permissions import allowed_rules

        lines = describe_rules(allowed_rules(self.window, self.workspace))
        self.allowed_summary.setText(
            "\n".join("• " + line for line in lines)
            if lines
            else "Nothing yet. Choose Always allow on an approval to save a kind of action here."
        )
        self.revoke_allowed.setVisible(bool(lines))

    def revoke_always_allowed(self):
        from aedrova.desktop.agent_permissions import revoke_rules

        revoke_rules(self.window, self.workspace)
        self.refresh_allowed()

    def disconnect(self):
        if self.user:
            data = binding(self.window, self.workspace)
            if data.get("ai_setup_version"):
                data.pop("folder", None)
                data.pop("repository", None)
                data.update(auto_plan=False, background_build=False)
                save_binding(self.window, data, self.workspace)
            else:
                self.window.settings.remove(binding_key(self.user, self.workspace))
            self.stop_revoked_build()
            self.window._render_pages()
        self.close()

    def revoke(self):
        self.user = ""
        self.folder.clear()
        self.repository.clear()
        self.close()


def open_project(window):
    if not window.current_user():
        window.show_account()
        return
    window.project_dialog = ProjectDialog(window)
    window.project_dialog.show()
    return window.project_dialog
