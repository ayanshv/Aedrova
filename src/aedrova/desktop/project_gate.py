"""The last step of making a workspace: give the agent a project to build in.

Without a project, the first "@Aedrova build …" had nowhere to put its files. This card comes
straight after the join code, cannot be dismissed, and ends with a connected folder: either an
empty one Aedrova makes, or one the person already has.
"""

import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from aedrova.desktop.controls import AppDialog, choose_project
from aedrova.desktop.dialog_frame import actions, frame, heading, sheet
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.projects import binding, projects_root, save_binding

TITLE = "Connect a project to this workspace"
WHY = (
    "Aedrova’s agent builds inside a project folder on this computer. Choose one now, so "
    "when anyone here asks @Aedrova to build something, it knows where the work goes."
)
STEPS = (
    "1. In chat, mention @Aedrova and say what to build.",
    "2. It works on a separate copy or branch and posts short updates as it goes.",
    "3. You review the changes. Nothing reaches your project until you choose Apply.",
)
LATER = "You can switch projects anytime in Project settings."
NEW_HINT = "Aedrova makes an empty folder for it. Best for a fresh idea."
CONNECT_HINT = "Pick the folder that holds your code. Best for work you have already started."
NAME = re.compile(r"[^\s/\\:.][^/\\:]{0,79}")


def friendly(path):
    """~/Documents/… reads better than the full path, and says the same thing."""
    try:
        return "~/" + Path(path).relative_to(Path.home()).as_posix()
    except ValueError:
        return str(path)


def require_project(window, workspace, *, root=None):
    """Open the card unless this workspace already has a project. Returns the card or None."""
    if not window.current_user() or binding(window, workspace).get("folder"):
        return None
    previous = getattr(window, "project_gate", None)
    if previous is not None and previous.isVisible():
        return previous
    dialog = ProjectGateDialog(window, workspace, root=root)
    window.project_gate = dialog
    dialog.open()
    return dialog


class ProjectGateDialog(AppDialog):
    def __init__(self, window, workspace, *, root=None):
        super().__init__(window)
        self.window = window
        self.workspace = workspace
        self.root = Path(root) if root else projects_root()
        self.chosen = ""
        self.setWindowTitle(TITLE)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        # No close button: the workspace is not ready until it has a project.
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.setMinimumWidth(500)

        layout = QVBoxLayout(self)
        frame(layout)
        heading(layout, TITLE, WHY)

        layout.addWidget(label("How it works", "title"))
        steps = label("\n".join(STEPS), "muted", wrap=True)
        steps.setAccessibleName("How building works")
        layout.addWidget(steps)

        modes = QHBoxLayout()
        modes.setSpacing(8)
        self.new_mode = button("Start a new project", "Start a new, empty project")
        self.connect_mode = button("Connect a folder I have", "Connect an existing folder")
        self.group = QButtonGroup(self)
        for mode in (self.new_mode, self.connect_mode):
            mode.setCheckable(True)
            mode.setProperty("chip", True)
            self.group.addButton(mode)
            modes.addWidget(mode)
        modes.addStretch()
        layout.addLayout(modes)

        self.new_panel = QWidget()
        new = QVBoxLayout(self.new_panel)
        new.setContentsMargins(0, 0, 0, 0)
        new.setSpacing(8)
        new.addWidget(label(NEW_HINT, "muted", wrap=True))
        self.name = QLineEdit()
        self.name.setAccessibleName("Project name")
        self.name.setPlaceholderText("Project name, for example Calculator")
        self.name.setFixedHeight(40)
        self.name.textChanged.connect(self.refresh)
        self.name.returnPressed.connect(lambda: self.primary.click())
        new.addWidget(self.name)
        where = QHBoxLayout()
        self.location = label("", "muted", wrap=True)
        where.addWidget(self.location, 1)
        move = button("Change location", "Change where the new project is saved", "outline")
        move.clicked.connect(self.change_location)
        where.addWidget(move)
        new.addLayout(where)
        layout.addWidget(self.new_panel)

        self.connect_panel = QWidget()
        existing = QVBoxLayout(self.connect_panel)
        existing.setContentsMargins(0, 0, 0, 0)
        existing.setSpacing(8)
        existing.addWidget(label(CONNECT_HINT, "muted", wrap=True))
        pick = QHBoxLayout()
        self.folder = label("No folder chosen yet", "muted", wrap=True)
        self.folder.setAccessibleName("Chosen folder")
        pick.addWidget(self.folder, 1)
        self.choose = button("Choose folder…", "Choose your project folder", "outline")
        self.choose.clicked.connect(self.pick_folder)
        pick.addWidget(self.choose)
        existing.addLayout(pick)
        layout.addWidget(self.connect_panel)

        self.status = label("", "muted", wrap=True)
        self.status.setAccessibleName("Project status")
        layout.addWidget(self.status)
        layout.addWidget(label(LATER, "muted", wrap=True))

        self.primary = button("Create project", role="primary")
        self.primary.clicked.connect(self.finish)
        layout.addLayout(actions(self.primary))

        self.new_mode.clicked.connect(self.refresh)
        self.connect_mode.clicked.connect(self.refresh)
        self.new_mode.setChecked(True)
        self.refresh()
        sheet(self)

    # -- what it says ----------------------------------------------------------
    def explanation(self):
        return "\n".join([TITLE, WHY, *STEPS, LATER])

    def creating(self):
        return self.new_mode.isChecked()

    def new_folder(self):
        name = self.name.text().strip()
        return self.root / name if NAME.fullmatch(name) and ".." not in name else None

    def refresh(self):
        creating = self.creating()
        self.new_panel.setVisible(creating)
        self.connect_panel.setVisible(not creating)
        self.location.setText("Saved in " + friendly(self.root))
        if creating:
            self.primary.setText("Create project")
            self.primary.setEnabled(self.new_folder() is not None)
            self.name.setFocus()
        else:
            self.primary.setText("Connect folder")
            self.primary.setEnabled(bool(self.chosen))
        self.say("")

    def say(self, text):
        self.status.setText(text)
        self.status.setVisible(bool(text))
        self.adjustSize()

    def change_location(self):
        path = choose_project(self, str(self.root))
        if path:
            self.root = Path(path)
            self.refresh()

    def pick_folder(self):
        path = choose_project(self, self.chosen)
        if path:
            self.chosen = path
            self.folder.setText(friendly(Path(path)))
            self.refresh()

    # -- finishing ---------------------------------------------------------------
    def finish(self):
        try:
            folder, made = self.create() if self.creating() else (self.connect_existing(), False)
        except (ValueError, OSError) as error:
            self.say(str(error))
            return
        saved = binding(self.window, self.workspace)
        data = {**saved, "folder": str(folder), "provider": saved.get("provider", "codex")}
        data.pop("repository", None)
        data.update(background_build=True, auto_plan=True)
        try:
            save_binding(self.window, data, self.workspace, keep_access=made)
        except PermissionError as error:
            self.say(str(error))
            return
        renders = getattr(self.window, "_render_pages", None)
        if renders:
            renders()
        if hasattr(self.window, "notify"):
            self.window.notify(f"Project connected: {folder.name}")
        super().accept()

    def create(self):
        folder = self.new_folder()
        if folder is None:
            raise ValueError("Give the project a name without slashes or a leading dot.")
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            raise ValueError(
                f"“{folder.name}” already has files there. Choose another name, or connect "
                "it as a folder you have."
            )
        made = not folder.exists()
        folder.mkdir(parents=True, exist_ok=True)
        return folder, made

    def connect_existing(self):
        if not self.chosen:
            raise ValueError("Choose the folder that holds your project.")
        try:
            root = Path(self.chosen).expanduser().resolve(strict=True)
        except OSError as error:
            raise ValueError("That folder is unavailable. Choose another one.") from error
        if not root.is_dir() or root in {Path.home().resolve(), Path(root.anchor)}:
            raise ValueError("Choose a specific project folder, not your whole home folder.")
        return root

    # -- it stays until there is a project ---------------------------------------
    def reject(self):
        self.say("Choose a project to finish setting up this workspace.")

    def closeEvent(self, event):  # noqa: N802
        if self.result() != AppDialog.DialogCode.Accepted:
            event.ignore()
            self.reject()
            return
        super().closeEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)
