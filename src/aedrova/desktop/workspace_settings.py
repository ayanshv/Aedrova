"""Scoped settings with a stable navigation rail and one focused task per page."""

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop.dialogs import button, label
from aedrova.desktop.icons import icon

# The mock's four groups; a section the map does not name keeps the group it was given.
GROUP_OF = {
    **dict.fromkeys(
        (
            "profile",
            "appearance",
            "accessibility",
            "messages",
            "notifications",
            "language",
            "privacy",
            "support",
            "about",
        ),
        "Account",
    ),
    **dict.fromkeys(("overview", "members", "history", "billing"), "Workspace"),
    **dict.fromkeys(("workflow", "agent"), "Codebase"),
    "integrations": "Integrations",
}


GROUP_ORDER = ("Account", "Workspace", "Codebase", "Integrations")


class WorkspaceSettingsView(QWidget):
    def __init__(self, title="Workspace settings", detail="Changes here affect your team."):
        super().__init__()
        self.setObjectName("SettingsView")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(14)
        outer.addWidget(label(title, "heading"))
        outer.addWidget(label(detail, "muted", wrap=True))
        self.workspace_slot = QVBoxLayout()
        self.workspace_slot.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(self.workspace_slot)
        body = QHBoxLayout()
        body.setSpacing(18)
        outer.addLayout(body, 1)
        nav_scroll = self.nav_scroll = QScrollArea()
        nav_scroll.setObjectName("SettingsNavigation")
        nav_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        nav_scroll.setWidgetResizable(True)
        nav_scroll.viewport().setAutoFillBackground(False)
        nav_scroll.setStyleSheet("QScrollArea {background:transparent;border:none;}")
        nav_scroll.setFixedWidth(188)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav = QWidget()
        nav.setObjectName("SettingsSidebar")
        nav.setStyleSheet("QWidget#SettingsSidebar {background:transparent;}")
        self.navigation = QVBoxLayout(nav)
        self.navigation.setContentsMargins(0, 0, 8, 0)
        self.navigation.setSpacing(4)
        self.navigation.addStretch()
        nav_scroll.setWidget(nav)
        body.addWidget(nav_scroll)
        self.sections = QStackedWidget()
        self.sections.setObjectName("SettingsCard")
        body.addWidget(self.sections, 1)
        self.group = QButtonGroup(self)
        self.pages, self.buttons, self.symbols = {}, {}, []
        self.groups = set()
        self.group_last = {}
        self.group_head = {}

    def set_account(self, name, email):
        """The signed-in person at the top of the navigation, as in the reference."""
        card = QWidget()
        card.setObjectName("SettingsAccount")
        column = QVBoxLayout(card)
        column.setContentsMargins(10, 0, 0, 10)
        column.setSpacing(0)
        who = label(name or "Your account", "")
        who.setObjectName("SettingsAccountName")
        column.addWidget(who)
        if email:
            mail = label(email, "muted")
            column.addWidget(mail)
        self.navigation.insertWidget(0, card)
        self.account_card = card

    def add_section(self, key, title, detail, symbol, *, group=None):
        group = GROUP_OF.get(key, group)
        if group and group not in self.groups:
            heading = label(group, "section")
            heading.setContentsMargins(10, 10, 0, 4)

            def rank(name):
                return GROUP_ORDER.index(name) if name in GROUP_ORDER else len(GROUP_ORDER)

            later = [g for g in self.groups if rank(g) > rank(group)]
            place = (
                min(self.navigation.indexOf(self.group_head[g]) for g in later)
                if later
                else self.navigation.count() - 1
            )
            self.navigation.insertWidget(place, heading)
            self.groups.add(group)
            self.group_head[group] = heading
            self.group_last[group] = heading
        scroll = QScrollArea()
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.viewport().setAutoFillBackground(False)
        scroll.setStyleSheet("QScrollArea {background:transparent;border:none;}")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget()
        page.setObjectName("SettingsPage")
        page.setStyleSheet("QWidget#SettingsPage {background:transparent;}")
        column = QVBoxLayout(page)
        column.setContentsMargins(28, 22, 28, 22)
        column.setSpacing(12)
        column.addWidget(label(title, "title"))
        if detail:
            column.addWidget(label(detail, "muted", wrap=True))
        scroll.setWidget(page)
        self.pages[key] = self.sections.addWidget(scroll)
        control = button(title, accessible="People" if key == "people" else title)
        control.setObjectName("SettingsNavButton")
        control.setToolTip(title)
        control.setMinimumHeight(40)
        control.setCheckable(True)
        control.setStyleSheet(
            "QPushButton {text-align:left;padding:8px 10px;border:none;border-radius:8px;"
            "background:transparent;font-size:12px;}"
            "QPushButton:checked {background:rgba(128,128,140,0.16);"
            "color:palette(text);font-weight:600;}"
        )
        control.setIconSize(QSize(18, 18))
        self.symbols.append((control, symbol))
        control.toggled.connect(lambda checked: self.show_section(key) if checked else None)
        self.group.addButton(control)
        self.buttons[key] = control
        anchor = self.group_last.get(group)
        position = self.navigation.indexOf(anchor) + 1 if anchor else self.navigation.count() - 1
        self.navigation.insertWidget(position, control)
        if group:
            self.group_last[group] = control
        self.refresh_icons()
        if len(self.pages) == 1:
            self.show_section(key)
        return column

    def refresh_icons(self):
        for widget, symbol in self.symbols:
            role = QPalette.ColorRole.Text  # the selected row is a neutral tint, not a blue fill
            widget.setIcon(icon(symbol, self.palette().color(role).name()))

    def changeEvent(self, event):  # noqa: N802
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "symbols"):
            self.refresh_icons()
        super().changeEvent(event)

    def show_section(self, key):
        self.sections.setCurrentIndex(self.pages[key])
        self.buttons[key].setChecked(True)
        self.refresh_icons()
        self.keep_in_view()

    def keep_in_view(self):
        """A long sidebar scrolls to the section being shown."""
        chosen = self.group.checkedButton()
        if chosen is not None:
            self.nav_scroll.ensureWidgetVisible(chosen, 0, 40)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self, self.keep_in_view)  # once the sidebar has its size
