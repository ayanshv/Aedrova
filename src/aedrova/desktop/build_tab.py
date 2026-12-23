"""The Build tab: hand work to a Bud or a teammate from one calm screen.

Collaborate keeps the existing channel pages. Build is a second place in the same window, so
chat stays chat and agent work stops crowding it. The composer is the same Composer the channel
uses, so Return, Shift+Return, growth, attachments, the .md card for long text, @mentions of
Buds, models and approval all behave the same here.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop.controls import ChoiceBox
from aedrova.desktop.conversation import Composer
from aedrova.desktop.dialogs import button, label

COLLABORATE, BUILD = "collaborate", "build"


class ModeSwitch(QFrame):
    """Collaborate | Build, a two-button segmented control that sits in the header."""

    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ModeSwitch")
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(1)
        self.buttons = {}
        for key, title in ((COLLABORATE, "Collaborate"), (BUILD, "Build")):
            tab = QPushButton(title)
            tab.setObjectName("ModeTab")
            tab.setCheckable(True)
            tab.setFixedHeight(30)
            tab.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            tab.setAccessibleName(f"{title} mode")
            tab.clicked.connect(lambda _=False, k=key: self.set_mode(k, notify=True))
            self.buttons[key] = tab
            row.addWidget(tab)
        self.mode = COLLABORATE
        self.set_mode(COLLABORATE)

    def set_mode(self, mode, *, notify=False):
        self.mode = mode
        for key, tab in self.buttons.items():
            tab.setChecked(key == mode)
        if notify:
            self.changed.emit(mode)


class BuildPage(QWidget):
    """What are we building: the composer, quick actions, and who is free to take the work."""

    def __init__(self, window):
        super().__init__()
        self.setObjectName("BuildPage")
        self.window_ref = window
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        column = QWidget()
        column.setMaximumWidth(1000)
        body = QVBoxLayout(column)
        body.setContentsMargins(24, 24, 24, 24)
        body.setSpacing(10)
        heading = label("What are we building?", "page-title")
        heading.setObjectName("BuildTitle")
        from PySide6.QtGui import QFont

        from aedrova.desktop.theme import title_font_family

        face = QFont(title_font_family())  # Plus Jakarta Sans, set light in the stylesheet
        face.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.2)
        heading.setFont(face)
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub = label(
            "Hand it to a Bud, or pull in a teammate. Everything lands here as a session.",
            "muted",
        )
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addStretch(1)  # equal stretch above and below keeps the prompt centred
        body.addWidget(heading)
        body.addWidget(sub)
        body.addSpacing(18)
        self.composer = Composer()
        self.composer.setAccessibleName("Build composer")
        self.composer.set_placeholder("Ask for a change…  @ a Bud or a teammate")
        self.composer.submitted.connect(self.submit)
        self.composer.emoji_button.hide()
        self.composer.mention.hide()
        self.composer.setMaximumWidth(760)
        centred = QHBoxLayout()
        centred.addStretch(1)
        centred.addWidget(self.composer, 100)
        centred.addStretch(1)
        body.addLayout(centred)
        hint = label(
            "↵ send   ⇧↵ new line   @ mention a Bud   long paste becomes a .md file", "muted"
        )
        hint.setObjectName("BuildHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(hint)
        chips = QHBoxLayout()
        chips.setSpacing(8)
        chips.addStretch(1)
        self.ask_teammate = button("Ask a teammate", "Ask a teammate in the channel", "outline")
        self.ask_teammate.clicked.connect(lambda: window.set_mode(COLLABORATE))
        self.meeting = button("Start a meeting", "Start a meeting", "outline")
        self.share = button("Share link", "Share the join link", "outline")
        self.share.clicked.connect(window.show_join_code)
        for chip in (self.ask_teammate, self.meeting, self.share):
            chips.addWidget(chip)
        chips.addStretch(1)
        body.addLayout(chips)
        body.addSpacing(18)
        self.sessions_heading = label("Sessions", "section")
        body.addWidget(self.sessions_heading)
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search = QLineEdit()
        self.search.setObjectName("HomeSearch")
        self.search.setPlaceholderText("Search sessions…")
        self.search.setAccessibleName("Search sessions")
        self.search.textChanged.connect(lambda _: self.refresh())
        filters.addWidget(self.search, 2)
        self.sort = ChoiceBox()
        self.sort.setAccessibleName("Sort sessions")
        for text in ("Last edited", "Name"):
            self.sort.addItem(text, text)
        self.sort.currentIndexChanged.connect(lambda _: self.refresh())
        filters.addWidget(self.sort, 1)
        self.creator = ChoiceBox()
        self.creator.setAccessibleName("Created by")
        for text in ("Created by", "You"):
            self.creator.addItem(text, text)
        self.creator.currentIndexChanged.connect(lambda _: self.refresh())
        filters.addWidget(self.creator, 1)
        self.grid_button = QPushButton("Grid")
        self.list_button = QPushButton("List")
        for toggle in (self.grid_button, self.list_button):
            toggle.setObjectName("ViewToggle")
            toggle.setCheckable(True)
            toggle.setFixedHeight(30)
            toggle.clicked.connect(lambda _=False: self.refresh())
            filters.addWidget(toggle)
        self.grid_button.setChecked(True)
        self.grid_button.clicked.connect(lambda: self.list_button.setChecked(False))
        self.list_button.clicked.connect(lambda: self.grid_button.setChecked(False))
        body.addLayout(filters)
        self.sessions = QGridLayout()
        self.sessions.setSpacing(12)
        body.addLayout(self.sessions)
        body.addSpacing(12)
        self.buds_heading = label("Buds", "section")
        body.addWidget(self.buds_heading)
        self.buds = QVBoxLayout()
        self.buds.setSpacing(6)
        body.addLayout(self.buds)
        body.addStretch(1)
        centre = QHBoxLayout()
        centre.addStretch(1)
        centre.addWidget(column, 100)
        centre.addStretch(1)
        outer.addLayout(centre)

    def session_card(self, session, title, channel):
        window = self.window_ref
        card = QPushButton()
        card.setObjectName("SessionCard")
        card.setMinimumHeight(150)
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setAccessibleName("Open session " + title)
        column = QVBoxLayout(card)
        column.setContentsMargins(14, 12, 14, 12)
        column.setSpacing(4)
        context = window.session_contexts.get(session)
        first = context.items[0].preview if context and context.items else ""
        thumb = label(first[:140], "muted", wrap=True)
        thumb.setObjectName("SessionThumb")
        thumb.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        thumb.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        column.addWidget(thumb, 1)
        name = label(title, "")
        name.setObjectName("SessionCardTitle")
        name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        column.addWidget(name)
        meta = label(f"Edited just now · from # {channel}", "muted")
        meta.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        column.addWidget(meta)
        card.clicked.connect(
            lambda _=False: window.session_pane.open(
                session, title, window.session_contexts[session], channel
            )
        )
        return card

    def refresh(self):
        """Lists this window's sessions and the Buds who can take the work."""
        while self.sessions.count():
            item = self.sessions.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        titles = dict(getattr(self.window_ref, "session_titles", {}))
        needle = self.search.text().strip().lower()
        shown = [
            (session, title, channel)
            for session, (title, channel) in titles.items()
            if needle in title.lower() or needle in channel.lower()
        ]
        if self.sort.currentData() == "Name":
            shown.sort(key=lambda row: row[1].lower())
        else:
            shown.reverse()  # newest first
        if self.creator.currentData() == "You":
            pass  # sessions in this window are all handed off by you
        if not shown:
            empty = (
                "No sessions match." if titles else "No sessions yet. Hand a message to the agent."
            )
            self.sessions.addWidget(label(empty, "muted"), 0, 0)
        columns = 1 if self.list_button.isChecked() else 3
        for position, (session, title, channel) in enumerate(shown):
            self.sessions.addWidget(
                self.session_card(session, title, channel), position // columns, position % columns
            )
        for column in range(columns):
            self.sessions.setColumnStretch(column, 1)
        while self.buds.count():
            item = self.buds.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        account = getattr(self.window_ref, "account_dialog", None)
        rows = (
            [
                r
                for r in account.snapshot.get("dots", [])
                if r["workspace_id"] == self.window_ref.workspace_id
            ]
            if account
            else []
        )
        if not rows:
            self.buds.addWidget(label("No Buds yet. Create one from Buds in the sidebar.", "muted"))
            return
        for row in rows:
            card = QFrame()
            card.setObjectName("BudCard")
            line = QHBoxLayout(card)
            line.setContentsMargins(14, 10, 14, 10)
            line.addWidget(label(row.get("name", "Bud"), ""))
            line.addStretch(1)
            line.addWidget(label(str(row.get("status", "idle")), "muted"))
            self.buds.addWidget(card)

    def submit(self, text):
        window = self.window_ref
        if window.connected and window.connected.active:
            if window.start_agent_request(text, composer=self.composer):
                return
        window.notify("Saved locally. Agent execution isn’t connected in demo mode.")
        self.composer.clear()


def install(window, header_layout):
    """Adds the mode switch and the Build page to the window, then wires them together."""
    switch = ModeSwitch()
    page = BuildPage(window)
    window.mode_switch = switch
    window.build_page = page
    window.build_composer = page.composer
    window.pages.addWidget(page)
    window.build_index = window.pages.indexOf(page)
    hidden_in_build = (window.top_tabs,)

    def set_mode(mode):
        switch.set_mode(mode)
        if mode == BUILD:
            page.refresh()
            window.pages.setCurrentIndex(window.build_index)
            window.primary_navigation.hide()
        else:
            window.select_tab(window.last_tab)
        for widget in hidden_in_build:
            widget.setVisible(mode != BUILD)
        for name in ("space_symbol", "channel_topic", "thread_picker", "share_button"):
            widget = getattr(window, name, None)
            if widget is not None:
                widget.setVisible(mode != BUILD)
        if mode == BUILD:
            window.channel_title.setText("Build")
        else:
            window.channel_title.setText(window.channel.name)

    original = window.select_tab
    window.last_tab = 0

    def select_tab(index):
        original(index)
        window.last_tab = index
        if switch.mode != COLLABORATE:
            switch.set_mode(COLLABORATE)
            for widget in hidden_in_build:
                widget.setVisible(True)
            for name in ("space_symbol", "channel_topic", "share_button"):
                widget = getattr(window, name, None)
                if widget is not None:
                    widget.setVisible(True)

    window.select_tab = select_tab
    window.set_mode = set_mode
    switch.changed.connect(set_mode)
    from aedrova.desktop.dialogs import row_button

    window.home_button = row_button("home", "Home")
    window.home_button.setAccessibleName("Home")
    window.home_button.clicked.connect(lambda: set_mode(BUILD))
    side = window.sidebar.layout()
    side.insertWidget(side.indexOf(window.nav_threads_button), window.home_button)
    window.home_button.hide()  # the Build side of the switch is Home
    window.brand_lockup.parentWidget().hide()  # the design opens the sidebar with the switch
    side.insertWidget(0, switch)
    window.session_rows = QWidget()
    window.session_rows_layout = QVBoxLayout(window.session_rows)
    window.session_rows_layout.setContentsMargins(0, 0, 0, 0)
    window.session_rows_layout.setSpacing(1)
    window.session_rows.setObjectName("SessionRows")
    side.insertWidget(side.indexOf(window.nav_meetings_button) + 1, window.session_rows)
    window.session_rows.hide()
