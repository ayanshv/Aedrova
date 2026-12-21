"""The Project tab of a signed-in workspace: quiet grouped rows, like the rest of the app."""

from pathlib import Path

from aedrova.desktop.controls import choose_project
from aedrova.desktop.projects import binding, open_editor, open_project
from aedrova.desktop.tab_layout import note, row, section, tab_page

PATH_CHARS = 60


def connect_folder(window, folder):
    """Show the chosen folder in Project settings, where saving it states what is shared."""
    saved = binding(window).get("folder")
    dialog = open_project(window)
    if dialog:
        dialog.folder.setText(folder)
        if folder != saved:
            dialog.repository.clear()  # the old project's repository does not follow


def choose_folder(window):
    workspace = window.workspace_id
    folder = choose_project(window, binding(window).get("folder", ""))
    if folder and window.workspace_id == workspace:
        connect_folder(window, folder)


def new_project(window):
    from aedrova.desktop.new_project import NewProjectDialog

    workspace = window.workspace_id
    dialog = NewProjectDialog(window)
    if dialog.exec() and dialog.project_path and window.workspace_id == workspace:
        connect_folder(window, dialog.project_path)


def edit_project(window):
    try:
        open_editor(window, binding(window)["folder"])
    except (ValueError, OSError, KeyError) as exc:
        window.notify(str(exc))


def short_path(folder):
    """The folder on one line: the home folder as ~, and a long middle left out."""
    try:
        text = str(Path("~") / folder.relative_to(Path.home()))
    except ValueError:
        text = str(folder)
    if len(text) <= PATH_CHARS:
        return text
    return text[:20] + "…" + text[-(PATH_CHARS - 21) :]


def project_page(window):
    data = binding(window)
    folder = Path(data["folder"]) if data.get("folder") else None
    page, column = tab_page(
        "Project",
        "Aedrova builds from this folder when you ask in chat."
        if folder
        else "Pick the folder Aedrova builds in.",
    )
    choose = row(
        "folder",
        "Choose a folder",
        "Use a project already on this computer",
        lambda: choose_folder(window),
        primary=not folder,
    )
    start = row(
        "plus",
        "Start a new project",
        "Create an empty folder for your team",
        lambda: new_project(window),
    )
    repository = data.get("repository")
    settings = row(
        "settings",
        "Project settings",
        "GitHub · " + repository if repository else "Agent and GitHub (optional)",
        lambda: open_project(window),
    )
    if folder:
        editor = row(
            "terminal",
            "Open project in IDE",
            short_path(folder),
            lambda: edit_project(window),
            primary=True,
        )
        editor.setToolTip(str(folder))
        section(column, folder.name or str(folder), [editor, settings])
        section(column, "Switch project", [choose, start])
    else:
        section(column, "", [choose, start, settings])
    note(column, "Builds run on a copy of your project. You approve changes to your files.")
    column.addStretch(1)
    return page
