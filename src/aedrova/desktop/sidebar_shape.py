"""The sidebar as the design shows it: four quiet rows, channels, people, and a footer.

Everything the design leaves out of the sidebar (workspace switcher, build queue, workspace
tools, usage) stays built and reachable from the footer menu, so no feature is lost.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QPushButton

from aedrova.desktop.dialogs import button, row_button

HIDDEN = (
    "search_button",
    "workspace_title",
    "build_history",
    "workspace_quick_actions",
    "workspace_usage",
)


def apply(window, side, rail):
    identity = side.itemAt(0).widget()
    search = button("", "Search your workspace", "icon")
    from aedrova.desktop.icons import assign

    assign(search, "search")
    search.setFixedSize(30, 30)
    search.setObjectName("SidebarSearch")
    search.clicked.connect(window.open_switcher)
    window.search_icon = search
    layout = identity.layout()
    layout.insertWidget(layout.count() - 2, search)

    new_chat = row_button("plus", "New chat")
    new_chat.setObjectName("SidebarRow")
    new_chat.setToolTip("Message a teammate · Ctrl+Shift+M")
    new_chat.clicked.connect(window.start_direct_message)
    plugins = row_button("link", "Plugins")
    plugins.setToolTip("Connectors your Buds can use")
    plugins.clicked.connect(lambda: window.open_connectors())
    window.nav_new_chat_button = new_chat
    window.nav_plugins_button = plugins
    index = side.indexOf(window.nav_threads_button)
    side.insertWidget(index, new_chat)
    side.insertWidget(side.indexOf(window.nav_meetings_button) + 1, plugins)

    for row in (new_chat, plugins):
        row.hide()  # the design has Search, Threads and Meetings only; both stay reachable by menu

    from PySide6.QtGui import QIcon

    search_row = row_button("", "Search")
    search_row.clicked.connect(window.open_switcher)
    window.nav_search_row = search_row
    side.insertWidget(side.indexOf(window.nav_threads_button), search_row)
    for row in (window.nav_threads_button, window.nav_meetings_button, search_row):
        row.setFixedHeight(34)
        row.setIcon(QIcon())  # the design's sidebar rows are plain words
    window.dm_list.setIconSize(QSize(0, 0))  # people are names here; the app has no presence
    window.create_channel_button.hide()  # Workspace > New channel… keeps it reachable
    window.start_dm_button.hide()
    window.dm_empty.hide()
    window.dm_empty.setMaximumHeight(0)

    box = window.search_button
    shown_dismiss = box.dismiss

    def dismiss():
        shown_dismiss()
        if not box.text():
            box.hide()  # the bar is only there while you are searching

    box.dismiss = dismiss
    for name in HIDDEN:
        getattr(window, name).hide()
    rail.hide()
    # hidden rows must not keep their gap
    window.workspace_title.setMaximumHeight(0)
    window.footer = Footer(window)
    side.addWidget(window.footer)


class Footer(QPushButton):
    """Who you are, and the way to everything else: click for the account menu."""

    def __init__(self, window):
        super().__init__()
        self.window_ref = window
        self.setObjectName("SidebarFooter")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(40)
        self.setIconSize(QSize(22, 22))
        self.setAccessibleName("Account and workspaces")
        self.clicked.connect(window.open_profile_menu)
        self.refresh()

    def refresh(self):
        from aedrova.desktop.openai_look import person_icon

        window = self.window_ref
        person = window.display_name()
        workspace = getattr(window.workspace, "name", "") if person else ""
        self.setText(workspace or person or "Sign in")  # the design shows the workspace, plainly
        self.setIcon(QIcon())
        self.setToolTip("Account, workspaces and settings")
