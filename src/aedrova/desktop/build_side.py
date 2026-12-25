"""The right side of a build: your app as it stands, and what changed to get there.

It frames the same review panel the chat uses, so Approve and the guarded preview behave
exactly as they do there.
"""

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLineEdit, QVBoxLayout

from aedrova.desktop.dialogs import button
from aedrova.desktop.icons import assign
from aedrova.desktop.wash import Wash

PHONE_WIDTH = 390
UNLIMITED = 16777215


class BuildSide(QFrame):
    def __init__(self, window):
        super().__init__()
        self.window_ref = window
        self.panel = None  # the review panel, while it is here
        self.entry = None
        self.setObjectName("BuildSide")
        self.setAutoFillBackground(True)  # or the page's shadow shows through the bar
        self.setAccessibleName("App preview and changes")
        column = QVBoxLayout(self)
        column.setContentsMargins(1, 1, 1, 1)
        column.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(10, 8, 10, 8)
        bar.setSpacing(6)
        self.preview_tab = button("Preview", "Show the app", "ghost")
        self.changes_tab = button("Changes", "Show the changed files", "ghost")
        group = QButtonGroup(self)
        for tab in (self.preview_tab, self.changes_tab):
            tab.setObjectName("SideTab")
            tab.setCheckable(True)
            group.addButton(tab)
            bar.addWidget(tab)
        self.preview_tab.clicked.connect(lambda: self.show_tab(True))
        self.changes_tab.clicked.connect(lambda: self.show_tab(False))
        bar.addStretch(1)
        self.reload = button("", "Reload the preview", "icon")
        assign(self.reload, "refresh")
        self.address = QLineEdit()
        self.address.setObjectName("SideAddress")
        self.address.setReadOnly(True)
        self.address.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.address.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.address.setFixedWidth(200)
        self.address.setAccessibleName("Page being previewed")
        self.phone = button("Phone", "Preview at phone width", "ghost")
        self.phone.setObjectName("SideTab")
        self.phone.setCheckable(True)
        for control in (self.reload, self.address, self.phone):
            bar.addWidget(control)
        bar.addStretch(1)
        self.external = button("Open", "Open this page in your browser", "outline")
        bar.addWidget(self.external)
        column.addLayout(bar)
        rule = QFrame()
        rule.setObjectName("SideRule")
        rule.setFixedHeight(1)
        column.addWidget(rule)

        self.holder = QVBoxLayout()
        column.addLayout(self.holder, 1)
        self.empty = Wash(
            "Your app and its changes appear here when the build finishes.",
            self.working,
            lambda: window.theme,
        )
        self.holder.addWidget(self.empty, 1)

        self.reload.clicked.connect(self._reload)
        self.phone.toggled.connect(lambda _: self.fit_device())
        self.external.clicked.connect(
            lambda: self.entry and QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.entry)))
        )
        self.sync()

    def working(self):
        window = self.window_ref
        build = getattr(window, "build_dialog", None)
        return bool(getattr(window, "dot_query", None) or (build and build.pending))

    def take(self, entry):
        """Hold the review panel; `entry` is the page to preview, or None for changes only."""
        panel = self.window_ref.review_panel
        if self.panel is None:
            self.panel = panel
            panel.setMinimumWidth(0)
            panel.setMaximumWidth(UNLIMITED)
            self.holder.addWidget(panel, 1)
        self.entry = entry
        self.empty.hide()
        panel.close_button.hide()  # the panel is part of this page, not something over it
        panel.tabs.tabBar().hide()
        if entry is not None:
            panel.preview.layout().itemAt(0).widget().hide()  # its own close button
            panel.preview.layout().setContentsMargins(0, 0, 0, 0)
        self.preview_tab.setChecked(entry is not None)
        self.changes_tab.setChecked(entry is None)
        panel.show()
        self.sync()
        self.fit_device()

    def give_back(self):
        """Return the review panel to its place beside the chat."""
        panel, self.panel = self.panel, None
        if panel is None:
            return
        self.holder.removeWidget(panel)
        panel.hide()
        panel.close_button.show()
        if panel.preview is not None:
            panel.preview.setMaximumWidth(UNLIMITED)
        self.window_ref.chat_row.addWidget(panel)
        self.entry = None
        self.empty.show()
        self.sync()

    def show_tab(self, preview):
        if self.panel is None:
            return
        app = self.panel.preview
        self.panel.tabs.setCurrentWidget(app if preview and app else self.panel.code_tab)
        self.sync()

    def sync(self):
        has_app = self.entry is not None
        self.preview_tab.setEnabled(has_app)
        self.changes_tab.setEnabled(self.panel is not None)
        on_app = has_app and self.preview_tab.isChecked()
        for control in (self.reload, self.address, self.phone, self.external):
            control.setVisible(on_app)
        self.address.setText(self.entry.name if has_app else "")

    def fit_device(self):
        if self.panel is None or self.panel.preview is None:
            return
        app = self.panel.preview
        app.setMaximumWidth(PHONE_WIDTH if self.phone.isChecked() else UNLIMITED)
        app.parentWidget().updateGeometry()

    def _reload(self):
        if self.panel is not None and self.panel.preview is not None:
            self.panel.preview_view.reload()
