"""Milestone 2 desktop shell. Local fixtures only; service work starts in milestone 3."""

from PySide6.QtCore import QEvent, QPoint, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLayout,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop import motion
from aedrova.desktop.agent_activity import AgentActivity, AgentClock
from aedrova.desktop.agent_stream import AgentStream
from aedrova.desktop.brand import BrandLockup, app_icon
from aedrova.desktop.controls import AppDialog, AppMenu
from aedrova.desktop.conversation import Composer, MessageView
from aedrova.desktop.design_system import FlowActions
from aedrova.desktop.dialogs import (
    CreateDialog,
    button,
    label,
    row_button,
    trailing_chevron,
)
from aedrova.desktop.materials import (
    AdaptiveBento,
    DocumentTile,
    GlassFrame,
    SpringButton,
    system_font,
)
from aedrova.desktop.review_panel import EdgeShadow, ReviewPanel
from aedrova.desktop.state import DemoStore
from aedrova.desktop.theme import DARK, LIGHT, palette, stylesheet

ANSWER_PREFIX = "In answer to your question"


class ConversationColumn(QWidget):
    """Keep the prompt and transcript aligned when a side panel opens."""

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        gutter = max(0, (event.size().width() - AedrovaWindow.CHAT_WIDTH) // 2)
        self.layout().setContentsMargins(gutter, 0, gutter, 0)


class AedrovaWindow(QMainWindow):
    def __init__(self, *, settings=None, store=None):
        super().__init__()
        self.settings = settings if settings is not None else QSettings("Aedrova", "Desktop")
        self.store = store or DemoStore()
        self.connected = None
        self.workspace_id = "northstar"
        self.channel_id = "product"
        self.thread_id = ""
        self.last_channels = {"northstar": "product", "orbit": "orbit-general"}
        self.theme_mode = self.settings.value("appearance", "light")
        if self.theme_mode not in ("light", "dark", "system"):
            self.theme_mode = "system"
        self.theme = LIGHT
        self.user_reduced_motion = self.settings.value("reduceMotion", False, type=bool)
        self.reduced_motion = self.user_reduced_motion or motion.system_reduces_motion()
        motion.watch_input()
        self.reduced_transparency = self.settings.value("reduceTransparency", False, type=bool)
        from aedrova.desktop.popup_depth import set_reduced_transparency

        set_reduced_transparency(self.reduced_transparency)
        self.apply_message_preferences(layout=False)
        QApplication.instance().setProperty("reduceMotion", self.reduced_motion)
        self.setFont(system_font())
        icon = app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.setWindowTitle("Aedrova · Northstar Labs · Demo")
        self.resize(1440, 940)
        self.setMinimumSize(900, 650)
        from aedrova.desktop.tooltips import install_tooltips

        install_tooltips()
        self.dialog = None
        self.tour = None
        self.workspace_buttons = {}
        self.tab_buttons = []
        self._build_shell()
        self._menus()
        from aedrova.desktop.collaboration import Collaboration

        self.collaboration = Collaboration(self)
        QApplication.instance().styleHints().colorSchemeChanged.connect(self._system_theme_changed)
        self.set_theme(self.theme_mode, persist=False)
        self._populate_rail()
        self._populate_channels()
        self._load_channel()
        self._render_pages()
        from aedrova.desktop.localization import Localizer

        self.localizer = Localizer(self)
        from aedrova.desktop.meeting_detection import MeetingDetection

        self.meeting_detection = MeetingDetection(self)

    @property
    def workspace(self):
        return self.store.workspace(self.workspace_id)

    @property
    def channel(self):
        return self.store.channel(self.workspace_id, self.channel_id)

    def _build_shell(self):
        from aedrova.desktop.workspace_aura import AuraBackdrop, ClearFrame

        root = AuraBackdrop()
        self.backdrop = root
        root.setObjectName("Root")
        self.setCentralWidget(root)
        vertical = QVBoxLayout(root)
        vertical.setContentsMargins(0, 0, 0, 0)
        vertical.setSpacing(0)
        identity = QWidget()
        identity.setFixedHeight(40)
        identity_layout = QHBoxLayout(identity)
        identity_layout.setContentsMargins(12, 0, 0, 0)
        self.brand_lockup = BrandLockup(26, 14, steel=True)
        identity_layout.addWidget(self.brand_lockup)
        identity_layout.addStretch()
        self.sidebar_toggle = button("☷", "Toggle channel sidebar", "icon")
        self.sidebar_toggle.setFixedSize(34, 34)
        self.sidebar_toggle.setToolTip("Show or hide channels")
        self.sidebar_toggle.clicked.connect(self.toggle_sidebar)
        from aedrova.desktop.workspace_search import WorkspaceSearch

        self.search_button = WorkspaceSearch(self)
        self.search_button.setMaximumWidth(470)
        self.search_button.setMinimumHeight(36)
        self.search_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.connection_badge = label("Demo", "badge")
        self.theme_button = button("◐", "Toggle light and dark appearance", "icon")
        self.theme_button.setFixedSize(34, 34)
        self.theme_button.clicked.connect(self.toggle_theme)
        identity_layout.addWidget(self.theme_button)
        from aedrova.desktop.notification_center import install as install_notifications

        install_notifications(self, identity_layout)
        from aedrova.desktop.openai_look import floating_window

        body = floating_window(vertical)
        root.covered = True
        rail = QFrame()
        rail.setObjectName("Rail")
        rail.setFixedHeight(44)
        rail_outer = QHBoxLayout(rail)
        rail_outer.setContentsMargins(0, 0, 0, 0)
        self.rail_items = QVBoxLayout()
        self.rail_items.setSpacing(12)
        rail_scroll = QScrollArea()
        rail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        rail_scroll.setWidgetResizable(True)
        rail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rail_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rail_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        rail_content = QWidget()
        self.rail_items.setContentsMargins(0, 0, 0, 0)
        self.rail_items.setAlignment(Qt.AlignmentFlag.AlignTop)
        rail_content.setLayout(self.rail_items)
        rail_scroll.setWidget(rail_content)
        rail_scroll.setFixedSize(46, 44)
        rail_content.setAutoFillBackground(False)
        rail_scroll.viewport().setAutoFillBackground(False)
        rail_outer.addWidget(rail_scroll)
        self.workspace_picker = button("", "All workspaces", "icon")
        self.workspace_picker.setFixedSize(42, 36)
        from aedrova.desktop.icons import assign

        assign(self.workspace_picker, "spaces")
        self.workspace_picker.clicked.connect(self.workspace_menu)
        rail_outer.addWidget(self.workspace_picker)
        rail_outer.addStretch(1)
        self.create_workspace_button = button("+", "Create workspace", "workspace")
        self.create_workspace_button.setFixedSize(44, 44)
        self.create_workspace_button.setToolTip("Create a workspace")
        self.create_workspace_button.clicked.connect(self.create_workspace)
        rail_outer.addWidget(self.create_workspace_button)
        self.profile_button = button("○", "Account menu", "icon")
        self.profile_button.setFixedSize(42, 42)
        self.profile_button.setToolTip("Account and settings")
        self.profile_button.clicked.connect(self.open_profile_menu)
        rail_outer.addWidget(self.profile_button)
        self.sidebar = ClearFrame(layer="sidebar", veil=0.80)
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(264)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(12, 20, 12, 17)  # room where the window controls sit
        side.setSpacing(0)
        side.addWidget(identity)
        side.addSpacing(6)
        side.addWidget(self.search_button)
        side.addSpacing(6)
        self.nav_threads_button = row_button("permission_ask", "Threads")
        self.nav_threads_button.clicked.connect(self.browse_threads)
        self.nav_meetings_button = row_button("people", "Meetings")
        self.nav_meetings_button.clicked.connect(self.open_meeting_hub)
        self.workspace_title = trailing_chevron(button("Northstar Labs", "Select workspace"))
        self.workspace_title.setStyleSheet(
            "font-size: 14px; font-weight: 600; padding-left: 8px; text-align: left;"
        )
        self.workspace_title.clicked.connect(self.workspace_menu)
        side.addWidget(self.workspace_title)
        side.addSpacing(6)
        for nav in (self.nav_threads_button, self.nav_meetings_button):
            side.addWidget(nav)
        side.addSpacing(16)
        self.workspace_quick_actions = QWidget()
        self.workspace_quick_actions.setObjectName("WorkspaceQuickActions")
        self.workspace_quick_actions.setAccessibleName("Workspace actions")
        quick_actions = QVBoxLayout(self.workspace_quick_actions)
        quick_actions.setContentsMargins(0, 0, 0, 0)
        quick_actions.setSpacing(1)
        self.invite_teammates_button = row_button("invite", "Share join code")
        self.invite_teammates_button.clicked.connect(self.show_join_code)
        self.workspace_settings_button = row_button("settings", "Workspace settings")
        self.workspace_settings_button.clicked.connect(self.show_workspace_settings)
        self.workspace_connectors_button = row_button("link", "Connectors")
        self.workspace_connectors_button.clicked.connect(lambda: self.open_connectors())
        self.workspace_people_button = row_button("people", "People and status")
        self.workspace_people_button.clicked.connect(lambda: self.collaboration.panel("people"))
        for control in (self.invite_teammates_button, self.workspace_settings_button):
            quick_actions.addWidget(control)
        self.build_history = row_button("terminal", "Build queue")
        self.build_history.setToolTip("Build queue, recovery and usage")
        side.addWidget(self.build_history)
        from aedrova.desktop.agent_runs import AgentRuns

        self.agent_runs = AgentRuns(self)
        side.addWidget(self.agent_runs)
        side.addSpacing(14)
        from aedrova.desktop.dots import DotSection

        self.ai_team_section = DotSection(self)
        self.ai_team_section.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.workspace_tools_toggle = row_button("spaces", "Workspace tools")
        self.workspace_tools_toggle.setAccessibleName("Show workspace tools")
        self.workspace_tools_toggle.setCheckable(True)
        self.workspace_tools_toggle.setToolTip(
            "Product memory, build queue, activity and saved messages"
        )
        self.workspace_tools = QWidget()
        self.workspace_tools.setObjectName("WorkspaceTools")
        self.workspace_tools_layout = FlowActions(self.workspace_tools)
        for control in (self.workspace_connectors_button, self.workspace_people_button):
            self.workspace_tools_layout.addWidget(control)
        self.workspace_tools.hide()
        self.workspace_tools_toggle.toggled.connect(self.workspace_tools.setVisible)
        quick_actions.addWidget(self.workspace_tools_toggle)
        quick_actions.addWidget(self.workspace_tools)
        channels_header = QHBoxLayout()
        channels_header.setContentsMargins(10, 0, 0, 0)
        channels_header.addWidget(label("Channels", "section"))
        channels_header.addStretch()
        self.create_channel_button = button("+", "Create channel", "icon")
        self.create_channel_button.setFixedSize(28, 28)
        self.create_channel_button.clicked.connect(self.create_channel)
        channels_header.addWidget(self.create_channel_button)
        side.addLayout(channels_header)
        side.addSpacing(8)
        self.channel_list = QListWidget()
        self.channel_list.setObjectName("Navigation")
        self.channel_list.setAccessibleName("Workspace channels")
        self.channel_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.channel_list.currentItemChanged.connect(self._channel_selected)
        side.addWidget(self.channel_list, 3)
        from aedrova.desktop.slack_archive import SlackArchiveList

        self.slack_archive = SlackArchiveList(self)
        side.addWidget(self.slack_archive)
        side.addSpacing(28)
        dm_header = QHBoxLayout()
        dm_header.setContentsMargins(10, 0, 0, 0)
        dm_header.addWidget(label("People", "section"))
        dm_header.addStretch()
        self.start_dm_button = button("+", "New direct message", "icon")
        self.start_dm_button.setFixedSize(28, 28)
        self.start_dm_button.setToolTip("Message a teammate · Ctrl+Shift+M")
        self.start_dm_button.clicked.connect(self.start_direct_message)
        dm_header.addWidget(self.start_dm_button)
        side.addLayout(dm_header)
        side.addSpacing(6)
        self.dm_empty = label("No direct messages yet", "muted")
        self.dm_empty.setObjectName("SidebarEmpty")
        self.dm_empty.setContentsMargins(10, 4, 0, 4)
        side.addWidget(self.dm_empty)
        self.dm_list = QListWidget()
        self.dm_list.setObjectName("Navigation")
        self.dm_list.setProperty("people", True)
        self.dm_list.setAccessibleName("Direct conversations")
        self.dm_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.dm_list.currentItemChanged.connect(self._channel_selected)
        from aedrova.desktop.bud_dms import open_item as open_bud_dm

        self.dm_list.itemClicked.connect(lambda item: open_bud_dm(self, item))
        self.dm_list.itemActivated.connect(lambda item: open_bud_dm(self, item))
        side.addWidget(self.dm_list, 2)
        from aedrova.desktop.openai_look import UnreadBadgeDelegate

        for listing in (self.channel_list, self.dm_list):
            listing.setItemDelegate(UnreadBadgeDelegate(listing))
        side.addSpacing(18)
        side.addWidget(self.ai_team_section)  # Channels, then people, then Buds
        for signal in (
            self.dm_list.model().rowsInserted,
            self.dm_list.model().rowsRemoved,
            self.dm_list.model().modelReset,
        ):
            signal.connect(self._sync_dm_empty)
        self.dm_empty.setVisible(self.dm_list.count() == 0)
        side.addStretch(1)
        side.addWidget(self.workspace_quick_actions)
        # Share and settings live in the workspace menu (click the workspace name); their
        # buttons stay as the menu's targets so each action has one implementation. The tools
        # row stays: it carries the unseen-activity count.
        self.invite_teammates_button.hide()
        self.workspace_settings_button.hide()
        from aedrova.desktop.workspace_usage import WorkspaceUsage

        self.workspace_usage = WorkspaceUsage(self)
        side.addWidget(self.workspace_usage)
        side.addWidget(rail)
        from aedrova.desktop import sidebar_shape

        sidebar_shape.apply(self, side, rail)
        body.addWidget(self.sidebar)
        main = ClearFrame(layer="main", veil=1.0)
        self.main_surface = main
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        self.header = QFrame()
        self.header.setObjectName("ChannelHeader")
        self.header.setFixedHeight(56)
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(28, 4, 14, 4)
        header_layout.addWidget(self.sidebar_toggle)
        self.sidebar_toggle.hide()  # View > Toggle sidebar keeps it
        heading = QVBoxLayout()
        heading.setSpacing(2)
        self.channel_title = label("Product", "display")
        self.channel_title.setStyleSheet("font-size:14px;font-weight:600;")
        self.channel_topic = label("", "muted")
        space_identity = QHBoxLayout()
        space_identity.setSpacing(8)
        self.space_symbol = label("#", "title")
        self.space_symbol.setObjectName("SpaceSymbol")
        self.space_symbol.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        space_identity.addWidget(self.space_symbol)
        space_identity.addWidget(self.channel_title)
        heading.addLayout(space_identity)
        self.channel_title.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.channel_topic.setWordWrap(False)
        self.channel_topic.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        space_identity.addSpacing(6)
        space_identity.addWidget(self.channel_topic, 3)
        space_identity.addStretch(1)
        header_layout.addLayout(heading, 1)
        self.members_label = label("AM   MC   SR   + You", "muted")
        self.members_label.setParent(self.header)
        self.members_label.setToolTip("Sample conversation participants")
        self.members_label.hide()
        self.call_bar = QFrame()
        self.call_bar.setObjectName("CallBar")
        self.call_bar.setFixedHeight(40)
        call_layout = QHBoxLayout(self.call_bar)
        call_layout.setContentsMargins(5, 5, 5, 5)
        call_layout.setSpacing(3)
        self.call_count = label("", "muted")
        self.call_count.hide()
        call_layout.addWidget(self.call_count)
        self.call_buttons = {}
        for kind, title in (
            ("notes", "Take meeting notes"),
            ("settings", "Meeting options"),
        ):
            control = button("", title, "icon")
            control.setFixedSize(30, 30)
            control.setAccessibleName(title)
            if kind == "settings":
                control.clicked.connect(self.open_call_options)
            else:
                control.clicked.connect(self.take_meeting_notes)
            self.call_buttons[kind] = control
            call_layout.addWidget(control)
        self.call_bar.hide()  # meeting controls live under Meetings until a call starts
        self.share_button = button("Share", "Share a join code for this workspace", "outline")
        self.share_button.setObjectName("HeaderGhost")
        self.share_button.clicked.connect(self.show_join_code)
        self.share_button.hide()  # Workspace > Share join code… keeps it reachable
        header_layout.addWidget(self.share_button)
        self.thread_picker = button("Threads", "Browse conversation threads", "outline")
        self.thread_picker.setObjectName("HeaderGhost")
        self.thread_picker.clicked.connect(self.browse_threads)
        header_layout.addWidget(self.thread_picker)
        header_layout.addWidget(self.call_bar)
        header_layout.addWidget(self.connection_badge)
        main_layout.addWidget(self.header)
        tab_area = QWidget()
        tab_area.setFixedWidth(0)  # the page rail moved into the header; kept for its thread list
        tab_area.setObjectName("Segments")
        self.primary_navigation = tab_area
        self.tools_toggle = button("☷", "Toggle project panel", "icon")
        self.tools_toggle.setFixedSize(34, 34)
        self.tools_toggle.setCheckable(True)
        self.tools_toggle.setToolTip("Show or hide project tools")
        self.tools_toggle.clicked.connect(self._toggle_tools)
        header_layout.addWidget(self.tools_toggle)
        self.tools_toggle.hide()
        tools = QVBoxLayout(tab_area)
        tools.setContentsMargins(12, 15, 12, 12)
        tools.setSpacing(2)
        tools.addWidget(label("Workspace", "section"))
        tools.addSpacing(6)
        for index, (title, glyph) in enumerate(
            (
                ("Conversation", "permission_ask"),
                ("Project", "folder"),
                ("Work", "work"),
                ("Files", "file_changes"),
                ("People", "people"),
            )
        ):
            tab = row_button(glyph, title)
            tab.setAccessibleName(f"Open {title.lower()} tab")
            tab.setCheckable(True)
            tab.toggled.connect(lambda checked, i=index: self.select_tab(i) if checked else None)
            tab.clicked.connect(lambda checked=False, i=index: self.select_tab(i))
            self.tab_buttons.append(tab)
            tools.addWidget(tab)
        from aedrova.desktop.openai_look import install_top_tabs

        tools.itemAt(0).widget().hide()  # the "Workspace" label: the tabs now sit in the header
        self.top_tabs = install_top_tabs(header_layout, self.tab_buttons, 2)

        def chrome_routes():
            count = 0
            bell = getattr(self, "notification_bell", None)
            if bell is not None and hasattr(bell, "count"):
                count = bell.count() if callable(bell.count) else bell.count
            return [
                ("Home", lambda: self.set_mode("build")),
                ("Share join code…", self.show_join_code),
                (
                    "Notifications" + (f" ({count})" if count else ""),
                    self.notification_center_opener.open,
                ),
                ("Browser", self.toggle_browser),
                ("Show or hide sidebar", self.toggle_sidebar),
                ("Switch light or dark", self.toggle_theme),
                ("Take meeting notes", self.take_meeting_notes),
                ("Meeting options", self.open_call_options),
            ]

        self.top_tabs.extras = chrome_routes
        self.browser_button = row_button("globe", "")
        self.browser_button.setFixedSize(32, 30)
        self.browser_button.setToolTip("Browser")
        self.browser_button.setAccessibleName("Open the browser panel")
        self.browser_button.setCheckable(True)
        self.browser_button.clicked.connect(self.toggle_browser)
        header_layout.insertWidget(header_layout.count() - 1, self.browser_button)
        self.browser_button.setObjectName("HeaderBrowser")
        self.browser_button.hide()  # View > Browser (Ctrl+Shift+B) still opens it
        self.primary_tabs_layout = header_layout
        tools.addSpacing(18)
        self.thread_heading = label("Threads", "section")
        tools.addWidget(self.thread_heading)
        self.thread_index = QListWidget()
        self.thread_index.setObjectName("Navigation")
        self.thread_index.setAccessibleName("Channel threads")
        self.thread_index.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.thread_index.itemClicked.connect(self._open_indexed_thread)
        self.thread_index.itemActivated.connect(self._open_indexed_thread)
        tools.addWidget(self.thread_index, 1)
        self.memory_button = button("Team context", "Open product memory", "outline")
        self.memory_button.clicked.connect(self.open_product_memory)
        self.workspace_tools_layout.addWidget(self.memory_button)
        self.navigation_actions = self.workspace_tools_layout
        self.pages = QStackedWidget()
        main_layout.addWidget(self.pages, 1)
        body.addWidget(main, 1)
        body.addWidget(tab_area)
        self._build_chat()
        for _ in range(4):
            self.pages.addWidget(QWidget())
        self.select_tab(0)
        from aedrova.desktop import build_tab

        build_tab.install(self, header_layout)
        from aedrova.desktop import build_reference

        build_reference.install(self)
        self.notice = label(
            "Demo workspace · messages and new spaces reset when the app closes.", "muted"
        )
        self.notice.setObjectName("ShortcutFooter")
        self.notice.setContentsMargins(16, 5, 16, 5)
        self.notice.setMinimumHeight(30)  # always there, so a notice never moves the composer
        self.notice.setWordWrap(True)
        vertical.addWidget(self.notice)
        self.notice_timer = QTimer(self)
        self.notice_timer.setSingleShot(True)
        self.notice_timer.timeout.connect(self._reset_notice)

    def _build_chat(self):
        self.chat_page = QWidget()
        self.chat_page.setObjectName("Chat")
        row = QHBoxLayout(self.chat_page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.chat_column = ConversationColumn()
        chat = QVBoxLayout(self.chat_column)
        chat.setContentsMargins(0, 0, 0, 0)
        chat.setSpacing(0)
        self.pinned = button(
            "Pinned decision  ·  Three steps. Less friction.",
            "Open pinned onboarding decision",
        )
        from aedrova.desktop.icons import assign

        assign(self.pinned, "pin")
        self.pinned.setObjectName("Pinned")
        self.pinned.clicked.connect(self.open_pinned)
        pinned_area = self.pinned_layout = QHBoxLayout()
        pinned_area.setContentsMargins(44, 4, 44, 0)
        pinned_area.addWidget(self.pinned)
        chat.addLayout(pinned_area)
        self.conversation_date = label("Friday, September 25  ·  Sample conversation", "section")
        date = self.conversation_date
        date.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        conversation_header = QWidget()
        conversation_header.setObjectName("ConversationHeader")
        self.conversation_header_layout = QHBoxLayout(conversation_header)
        self.conversation_header_layout.setContentsMargins(44, 8, 44, 8)
        self.conversation_header_layout.addWidget(date)
        self.conversation_header_layout.addStretch()
        conversation_header.hide()  # the day labels in the list say when; no banner above it
        chat.addWidget(conversation_header)
        from aedrova.desktop.getting_started import GettingStarted

        self.getting_started = GettingStarted(self)
        guide_row = self.guide_row_layout = QHBoxLayout()
        guide_row.setContentsMargins(44, 0, 44, 8)
        guide_row.addWidget(self.getting_started)
        chat.addLayout(guide_row)
        self.meeting_announcements = QWidget()
        self.meeting_announcements_layout = QVBoxLayout(self.meeting_announcements)
        self.meeting_announcements_layout.setContentsMargins(44, 0, 44, 10)
        self.meeting_announcements.hide()
        chat.addWidget(self.meeting_announcements)
        self.message_stack = QStackedWidget()
        self.messages = MessageView()
        self.messages.thread_requested.connect(self.open_thread)
        self.message_stack.addWidget(self.messages)
        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.setContentsMargins(32, 32, 32, 32)
        empty_layout.addStretch()
        from aedrova.desktop.empty_state import EmptyMark

        self.empty_mark = EmptyMark("channel")
        empty_layout.addWidget(self.empty_mark)
        empty_layout.addSpacing(12)
        self.empty_heading = label("Every good idea starts\nwith a conversation.", "heading")
        empty_layout.addWidget(self.empty_heading)
        self.empty_line = label("Start the conversation. Send your first message.", "muted")
        empty_layout.addWidget(self.empty_line)
        self.empty_mark.pieces = (self.empty_heading, self.empty_line)
        empty_layout.addStretch()
        empty_scroll = QScrollArea()
        empty_scroll.setWidgetResizable(True)
        empty_scroll.setFrameShape(QFrame.Shape.NoFrame)
        empty_scroll.setWidget(empty)
        empty.setObjectName("Chat")
        self.message_stack.addWidget(empty_scroll)
        chat.addWidget(self.message_stack, 1)
        compose_area = QWidget()
        composition = QVBoxLayout(compose_area)
        self.composition = composition
        composition.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        composition.setContentsMargins(28, 12, 28, 18)
        composition.setSpacing(9)
        self.composer = Composer()
        self.composer.submitted.connect(self.send_message)
        self.composer.mention.hide()  # typing @ already mentions; the design keeps the row bare
        self.composer.emoji_button.hide()
        self.composer.permissions.hide()  # Build controls approvals.
        self.composer.models.hide()  # Build chooses the model; chat mentions use Auto.
        self.composer.models.chip.sync()
        self.build_activity = AgentActivity()
        self.build_activity.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.build_activity.hide()
        self.build_activity.clicked.connect(self.open_agent_activity)
        self.build_activity.changed.connect(
            lambda: self.messages.set_working(
                self.build_activity.active, self.build_activity.text()
            )
        )
        activity_row = QHBoxLayout()
        activity_row.setContentsMargins(0, 0, 0, 0)
        activity_row.addWidget(self.build_activity, 1)
        self.agent_clock = AgentClock()
        activity_row.addWidget(self.agent_clock)

        def show_builds():
            from aedrova.desktop.execution import execution_queue

            execution_queue(self).show_history()

        self.build_history.clicked.connect(show_builds)
        self.agent_feed = AgentStream()
        self.install_approval_shortcuts()
        status_controls = QWidget()
        status_controls.setLayout(activity_row)
        self.agent_feed.install_status_controls(status_controls)
        self.last_agent_event = ""
        self.messages.attach_agent_feed(self.agent_feed)
        self.agent_feed.choice_requested.connect(self.send_agent_choice)
        self.messages.agent_choice_submitted.connect(self.send_agent_choice)
        from aedrova.desktop.openai_look import ContextStrip

        self.context_strip = ContextStrip()
        self.context_strip.hide()  # The header shows the destination.
        composition.addWidget(self.context_strip)
        composition.addWidget(self.composer)
        self.composer_hint = label(
            "Return to send · Shift Return for a new line · @ to mention a Bud · "
            "empty field: tap to dictate",
            "muted",
        )
        self.composer_hint.setObjectName("ComposerHint")
        composition.addWidget(self.composer_hint)
        chat.addWidget(compose_area)
        row.addWidget(self.chat_column, 1)
        self.chat_row = row
        self.thread_panel = GlassFrame(layer="thread", radius=0)
        self.thread_panel.setObjectName("ThreadPanel")
        thread = QVBoxLayout(self.thread_panel)
        thread.setContentsMargins(0, 0, 0, 0)
        thread.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(20, 16, 14, 16)
        self.thread_title = label("Thread", "title")
        top.addWidget(self.thread_title)
        top.addSpacing(10)
        for name, section in (("Details", "people"), ("Pinned", "pinned"), ("Files", "files")):
            tab = button(name, f"Open {name.lower()} for this conversation", "icon")
            tab.setObjectName("ThreadTab")
            tab.setFixedHeight(28)
            tab.clicked.connect(
                lambda _=False, s=section: self.collaboration.panel(s, self.channel_id)
            )
            top.addWidget(tab)
        top.addStretch()
        self.thread_close = button("×", "Close thread", "icon")
        self.thread_close.setFixedSize(30, 30)
        self.thread_close.clicked.connect(self.close_thread)
        top.addWidget(self.thread_close)
        thread.addLayout(top)
        self.thread_messages = MessageView(allow_threads=False)
        self.messages.agent_choice_requested.connect(
            lambda author, option: self.draft_agent_choice(self.composer, author, option)
        )
        self.thread_messages.agent_choice_requested.connect(
            lambda author, option: self.draft_agent_choice(self.thread_composer, author, option)
        )
        self.thread_messages.setAccessibleName("Thread messages")
        for view in (self.messages, self.thread_messages):
            view.reaction_requested.connect(self.react_message)
            view.unsend_requested.connect(self.unsend_message)
        thread.addWidget(self.thread_messages, 1)
        thread_composition = QVBoxLayout()
        thread_composition.setContentsMargins(16, 8, 16, 18)
        self.thread_composer = Composer(thread=True)
        self.thread_composer.permissions.hide()
        self.thread_composer.models.hide()  # Build chooses the model; chat mentions use Auto.
        self.thread_composer.models.chip.sync()
        self.thread_composer.editor.setPlaceholderText("Reply to this thread…")
        self.thread_composer.submitted.connect(self.send_reply)
        thread_composition.addWidget(self.thread_composer)
        self.thread_composition = thread_composition
        thread.addLayout(thread_composition)
        row.addWidget(self.thread_panel)
        self.review_panel = ReviewPanel()
        self.review_panel.closed.connect(self.close_review_panel)
        self.review_panel.approve_requested.connect(self.approve_review)
        row.addWidget(self.review_panel)
        self.review_panel.hide()
        from aedrova.desktop import channel_rail

        channel_rail.install(self, row)
        self.review_shadow = EdgeShadow(self.chat_page)
        self.review_shadow.hide()
        self.review_flow = self.review_animation = None
        row.setSpacing(12)
        row.setContentsMargins(0, 0, 0, 0)
        self.thread_panel.hide()
        self.pages.addWidget(self.chat_page)

    def _menus(self):
        workspace_menu = self.menuBar().addMenu("Workspace")
        workspace_menu.addAction("New workspace…", self.create_workspace)
        workspace_menu.addAction("New channel…", self.create_channel)
        workspace_menu.addAction("Share join code…", self.show_join_code)
        view = self.menuBar().addMenu("View")
        jump = view.addAction("Jump to conversation…", self.open_switcher)
        jump.setShortcut(QKeySequence("Ctrl+K"))
        view.addAction("Toggle sidebar", self.toggle_sidebar)
        browser_action = view.addAction("Browser", self.toggle_browser)
        browser_action.setShortcut(QKeySequence("Ctrl+Shift+B"))
        from aedrova.desktop.localization import show_language_settings

        view.addAction("Language & translation…", lambda: show_language_settings(self))
        appearance = view.addMenu("Appearance")
        group = QActionGroup(self)
        self.appearance_actions = {}
        for mode in ("system", "light", "dark"):
            action = QAction(mode.title(), self)
            action.setCheckable(True)
            action.triggered.connect(lambda checked=False, m=mode: self.set_theme(m))
            group.addAction(action)
            appearance.addAction(action)
            self.appearance_actions[mode] = action
        view.addSeparator()
        self.reduce_motion_action = view.addAction("Reduce motion")
        self.reduce_motion_action.setCheckable(True)
        self.reduce_motion_action.setChecked(self.user_reduced_motion)
        self.reduce_motion_action.toggled.connect(self.set_reduced_motion)
        self.reduce_transparency_action = view.addAction("Reduce transparency")
        self.reduce_transparency_action.setCheckable(True)
        self.reduce_transparency_action.setChecked(self.reduced_transparency)
        self.reduce_transparency_action.toggled.connect(self.set_reduced_transparency)
        for i in range(4):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            shortcut.activated.connect(lambda index=i: self.select_tab(index))
        theme_shortcut = QShortcut(QKeySequence("Ctrl+Shift+L"), self)
        theme_shortcut.activated.connect(self.toggle_theme)
        escape = QShortcut(QKeySequence("Escape"), self)
        escape.activated.connect(self.handle_escape)
        account_menu = self.menuBar().addMenu("Account")
        account_menu.addAction("Account & workspaces…", self.show_account)
        settings = account_menu.addAction("Settings…", self.show_settings)
        settings.setShortcut(QKeySequence("Ctrl+,"))
        account_menu.addAction("Log out", self.log_out)
        help_menu = self.menuBar().addMenu("Help")
        help_menu.addAction("Workspace setup…", lambda: self.show_setup())
        help_menu.addAction("Getting started…", self.getting_started.open)
        help_menu.addAction("Workspace guide", self.replay_tour)
        help_menu.addAction("Aedrova for iPhone…", self.show_iphone_companion)
        help_menu.addAction("Check for updates…", self.show_updates)
        help_menu.addAction("About Aedrova", self.show_about)
        overflow = self.menuBar().findChild(QWidget, "qt_menubar_ext_button")
        if overflow:
            overflow.setAccessibleName("More menus")
            overflow.setToolTip("More menus")

    def _populate_rail(self):
        while self.rail_items.count():
            widget = self.rail_items.takeAt(0).widget()
            widget.deleteLater()
        self.workspace_buttons.clear()
        for workspace in self.store.workspaces:
            item = button(workspace.initials, f"Open {workspace.name} workspace", "workspace")
            item.setFixedSize(44, 44)
            item.setCheckable(True)
            item.setChecked(workspace.id == self.workspace_id)
            context = (
                next(
                    (
                        s
                        for s in self.connected.account.snapshot.get("workspaces", [])
                        if s["id"] == workspace.id
                    ),
                    {},
                )
                if self.connected and self.connected.active
                else {}
            )
            item.setToolTip(
                (
                    "Subspace · shares " + context.get("billing_name", "parent Space")
                    if context.get("parent_id")
                    else "Independent Space"
                )
                + " · "
                + workspace.name
            )
            item.clicked.connect(
                lambda checked=False, wid=workspace.id: (
                    self.workspace_menu()
                    if wid == self.workspace_id
                    else self.switch_workspace(wid)
                )
            )

            self.rail_items.addWidget(item)
            item.setVisible(workspace.id == self.workspace_id)
            self.workspace_buttons[workspace.id] = item

    def _populate_channels(self):
        self.workspace_title.setText(
            self.workspace_title.fontMetrics().elidedText(
                self.workspace.name,
                Qt.TextElideMode.ElideRight,
                160,
            )
        )
        self.workspace_title.setToolTip(self.workspace.name)
        if getattr(self, "footer", None) is not None:
            self.footer.refresh()
        for listing in (self.channel_list, self.dm_list):
            listing.blockSignals(True)
            listing.clear()
        for channel in self.workspace.channels:
            if channel.direct:
                from aedrova.desktop.openai_look import person_icon

                item = QListWidgetItem(channel.name)
                item.setIcon(person_icon(channel.name, len(channel.name), self.theme))
            else:
                item = QListWidgetItem(f"# {channel.name}")
            item.setData(Qt.ItemDataRole.UserRole, channel.id)
            item.setToolTip(channel.topic)
            listing = self.dm_list if channel.direct else self.channel_list
            listing.addItem(item)
            if channel.id == self.channel_id:
                listing.setCurrentItem(item)
        from aedrova.desktop.bud_dms import populate as populate_bud_dms

        populate_bud_dms(self)
        # Exactly the rows' own height, so the next heading sits right under the last row.
        self.channel_list.setMaximumHeight(min(320, self.channel_list.count() * 38 + 2))
        self.dm_list.setMaximumHeight(min(200, self.dm_list.count() * 38 + 2))
        self.dm_list.setVisible(self.dm_list.count() > 0)
        for listing in (self.channel_list, self.dm_list):
            listing.blockSignals(False)
        self.slack_archive.refresh()

    def _sync_dm_empty(self, *_):
        try:
            self.dm_empty.setVisible(self.dm_list.count() == 0)
        except RuntimeError:  # closing: the widgets are already gone
            pass

    def _channel_selected(self, item, previous):
        if item and item.data(Qt.ItemDataRole.UserRole + 1) != "bud":
            self.switch_channel(item.data(Qt.ItemDataRole.UserRole))

    def start_direct_message(self):
        if self.connected and self.connected.active:
            self.connected.start_dm()
        else:
            self.notify("Sign in to message a teammate in your workspace.")

    def _save_drafts(self):
        self.store.drafts[(self.workspace_id, self.channel_id, "")] = (
            self.composer.editor.toPlainText()
        )
        if self.thread_id:
            self.store.drafts[(self.workspace_id, self.channel_id, self.thread_id)] = (
                self.thread_composer.editor.toPlainText()
            )

    def switch_workspace(self, workspace_id):
        self.search_button.dismiss()
        if workspace_id == self.workspace_id:
            self.workspace_buttons[workspace_id].setChecked(True)
            return
        dot_dialog = getattr(self, "dots_dialog", None)
        if dot_dialog:
            dot_dialog.reject()
        query = getattr(self, "dot_query", None)
        if query and hasattr(query, "runner"):
            query.runner.cancel()
        teammate_dialog = getattr(self, "teammates_dialog", None)
        if teammate_dialog and not teammate_dialog.closed:
            teammate_dialog.reject()
        memory = getattr(self, "memory_dialog", None)
        if memory and not memory.closed:
            memory.reject()
        shared = getattr(self, "shared_build_dialog", None)
        if shared:
            shared.reject()
        self._save_drafts()
        self.last_channels[self.workspace_id] = self.channel_id
        self.workspace_id = workspace_id
        if self.connected and self.connected.active:
            from aedrova.desktop.bud_device import sync_device

            sync_device(self.connected)
        candidate = self.last_channels.get(workspace_id)
        self.channel_id = next(
            (c.id for c in self.workspace.channels if c.id == candidate),
            self.workspace.channels[0].id,
        )
        self.thread_id = ""
        self.thread_panel.hide()
        self.close_review_panel()
        self.chat_column.show()
        self._populate_rail()
        self._populate_channels()
        self._load_channel()
        self._render_pages()
        self.select_tab(0)
        if self.connected and self.connected.active:
            self.connected.account.remember_workspace(workspace_id)
            self.workspace_usage.sync_scope()
            if self.channel_id in self.connected.cache:
                self.connected.render_local_messages()
            self.connected.refresh()

    def switch_channel(self, channel_id):
        if channel_id == self.channel_id:
            self.select_tab(0)
            return
        self._save_drafts()
        self.channel_id = channel_id
        self.thread_id = ""
        self.thread_panel.hide()
        self._sync_tools()
        self.chat_column.show()
        self._populate_channels()
        self._load_channel()
        self.select_tab(0)
        if self.connected and self.connected.active:
            self.connected.channel_changed()

    def _load_channel(self):
        if hasattr(self, "collaboration"):
            self.collaboration.render_typing()
        account = getattr(self, "account_dialog", None)
        preferences = account.snapshot.get("agent_preferences", []) if account else []
        nickname = next(
            (p["nickname"] for p in preferences if p["workspace_id"] == self.workspace_id),
            "Aedrova",
        )
        if hasattr(self, "ai_team_section"):
            team = (
                [
                    r
                    for r in account.snapshot.get("dots", [])
                    if r["workspace_id"] == self.workspace_id
                ]
                if account
                else []
            )
            self.ai_team_section.sync(team, self.workspace_id)
        from aedrova.desktop.agent_permissions import sync as sync_permissions

        sync_permissions(self)
        for composer in self.all_composers():
            composer.dots = (
                [
                    r
                    for r in self.account_dialog.snapshot.get("dots", [])
                    if r["workspace_id"] == self.workspace_id
                ]
                if hasattr(self, "account_dialog")
                else []
            )
            composer.set_agent_name(nickname)
        from aedrova.desktop.model_picker import sync as sync_models

        sync_models(self)
        if self.connected and self.current_user():
            from aedrova.desktop.execution import execution_queue

            execution_queue(self)
        if hasattr(self, "agent_clock") and hasattr(self, "composer"):
            self.update_agent_cancel()
        if hasattr(self, "agent_feed"):
            self.messages.set_agent_visible(
                getattr(self, "activity_workspace", None) == self.workspace_id
                and getattr(self, "activity_channel", None) == self.channel_id
                and bool(self.agent_feed.toPlainText())
            )
        if hasattr(self, "build_activity"):
            self.build_activity.setVisible(
                getattr(self, "activity_workspace", None) == self.workspace_id
            )
        channel = self.channel
        self.setWindowTitle(f"Aedrova · {self.workspace.name} · Demo")
        self.connection_badge.setText("Demo")
        self.connection_badge.setVisible(True)
        building = getattr(getattr(self, "mode_switch", None), "mode", "") == "build"
        self.channel_title.setText("Build" if building else channel.name)
        self.context_strip.show_channel(channel)
        self.channel_topic.setText(channel.topic)
        self.channel_topic.setToolTip(channel.topic)
        self.conversation_date.setText(
            "Friday, September 25  ·  Sample conversation"
            if self.workspace_id == "northstar"
            else "Local conversation"
        )
        self.messages.show_messages(channel.messages)
        self.message_stack.setCurrentIndex(
            0 if self.messages.model().rowCount() or self.messages.agent_visible else 1
        )
        self.sync_pinned_banner()
        self.composer.set_placeholder(f"Message {' ' if channel.direct else '#'}{channel.name}…")
        draft = self.store.drafts.get((self.workspace_id, self.channel_id, ""), "")
        if self.composer.editor.toPlainText() != draft:
            self.composer.editor.setPlainText(draft)
        if self.connected and self.connected.active:
            self.setWindowTitle(f"Aedrova · {self.workspace.name}")
            self.connection_badge.setVisible(False)  # status shows only when something is wrong
            self.conversation_date.setText("Shared conversation")
            self.members_label.setText("Your team")
            self.connected.hold_conversation(self.connected.waiting_for_messages())
        self.getting_started.refresh()
        if hasattr(self, "account_dialog"):
            from aedrova.desktop.meeting_activity import update_meeting_ui

            update_meeting_ui(self)

    def _open_indexed_thread(self, item):
        identifier = item.data(Qt.ItemDataRole.UserRole)
        if not self.channel or not any(m.id == identifier for m in self.channel.messages):
            return
        self.select_tab(0)
        self.open_thread(identifier)

    def sync_pinned_banner(self):
        try:
            channel = self.channel  # signed out or switching: no channel to describe yet
        except StopIteration:
            return
        self.thread_index.clear()
        for message in reversed(channel.messages):
            if message.unsent or not message.replies:
                continue
            excerpt = " ".join(self.messages.display_body(message).split()) or message.attachment
            item = QListWidgetItem(excerpt or message.author)
            item.setToolTip(f"{message.author} · {len(message.replies)} replies")
            item.setData(Qt.ItemDataRole.UserRole, message.id)
            self.thread_index.addItem(item)
        self.thread_heading.setVisible(bool(self.thread_index.count()))
        messages = self.channel.messages
        count = sum(m.pinned and not m.unsent for root in messages for m in [root, *root.replies])
        rail = getattr(self, "channel_rail", None)
        on_rail = bool(rail is not None and rail.isVisible())  # the rail lists pins already
        self.pinned.setVisible((bool(count) or any(m.decision for m in messages)) and not on_rail)
        self.pinned.setText(
            f"{count} pinned " + ("message" if count == 1 else "messages")
            if count
            else "Pinned decision  ·  Three steps. Less friction."
        )

    def open_pinned(self):
        if (self.connected and self.connected.active) or any(
            m.pinned for root in self.channel.messages for m in [root, *root.replies]
        ):
            self.collaboration.panel("pinned", self.channel_id)
            return
        for message in self.channel.messages:
            if message.decision:
                self.open_thread(message.id)
                break

    def browse_threads(self):
        menu = AppMenu(self)
        origin = self.workspace_id, self.channel_id
        roots = {}
        for root in reversed(self.channel.messages):
            if root.unsent or not root.replies:
                continue
            excerpt = " ".join(self.messages.display_body(root).split()) or root.attachment
            title = f"{root.author} · {excerpt or 'Thread'}"
            title = menu.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, 340)
            action = menu.addAction(title.replace("&", "&&"))
            roots[action] = root.id
        if not roots:
            menu.addAction("No threads in the loaded messages").setEnabled(False)
        anchor = self.thread_picker
        choice = menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        menu.deleteLater()
        if choice in roots and origin == (self.workspace_id, self.channel_id):
            self.select_tab(0)
            self.open_thread(roots[choice])

    def open_thread(self, message_id):
        parent = next((m for m in self.channel.messages if m.id == message_id), None)
        if parent is None:
            return
        self.close_review_panel()
        self._save_drafts()
        self.thread_id = message_id
        self.thread_title.setText(f"Thread · {len(parent.replies)} replies")
        self.thread_messages.show_messages([parent, *parent.replies])
        self.thread_composer.editor.setPlainText(
            self.store.drafts.get((self.workspace_id, self.channel_id, message_id), "")
        )
        self.thread_panel.show()
        self._adapt_thread()
        self.thread_composer.editor.setFocus()

    def close_thread(self):
        if not self.thread_id:
            return
        self._save_drafts()
        self.thread_id = ""
        self.thread_panel.hide()
        self._sync_tools()
        self.chat_column.show()
        self.composer.editor.setFocus()

    def _adapt_thread(self):
        self._sync_tools()
        if self.thread_id:
            wide = self.chat_page.width() >= 940
            self.chat_column.setVisible(wide)
            self.thread_panel.setMinimumWidth(360 if wide else 0)
            self.thread_panel.setMaximumWidth(390 if wide else 16777215)
        beside_chat = hasattr(self, "review_panel") and self.chat_page.isAncestorOf(
            self.review_panel
        )
        if beside_chat and not self.review_panel.isHidden():
            page = self.chat_page.width()
            wide = page >= 940
            self.chat_column.setVisible(wide)
            if wide:
                self.review_panel.setFixedWidth(max(520, round(page * 0.55)))
            else:
                self.review_panel.setMinimumWidth(0)
                self.review_panel.setMaximumWidth(16777215)
            self.chat_page.layout().activate()
            self._place_review_shadow()

    def handle_escape(self):
        if self.tour:
            self.tour.finish("paused")
        elif not self.review_panel.isHidden():
            self.close_review_panel()
        else:
            self.close_thread()

    def open_review_panel(self, studio, *, app_entry=None):
        """Show a finished build's changes beside the chat; the guarded flow loads them."""
        flow = studio.delivery_review()
        same_review = flow is self.review_flow
        if not same_review:
            self._release_review_flow()
            flow.state.connect(self._review_state)
            self.review_flow = flow
        if self.thread_id:
            self.close_thread()
        browser = getattr(self, "browser_panel", None)
        if browser is not None and browser.isVisible():
            from aedrova.desktop.window_browser import set_browser_visible

            set_browser_visible(self, False)  # one side panel at a time
        page = getattr(self, "build_page", None)
        on_build = page is not None and page.shows(studio) and self.pages.currentWidget() is page
        if page is not None and not on_build:
            page.side.give_back()
        opening = self.review_panel.isHidden()
        self.review_panel.set_theme(self.theme)
        self.review_shadow.set_theme(self.theme)
        busy = bool(flow.job)
        if busy and flow.review is not None:
            # An action is running; show what it acts on and let its result finish here.
            self.review_panel.show_review(flow.review)
            self.review_panel.set_busy()
        else:
            self.review_panel.show_loading()
        if app_entry is not None:
            self.review_panel.show_app(studio.project, app_entry)
        elif same_review:
            self.review_panel.tabs.setCurrentWidget(self.review_panel.code_tab)
        else:
            self.review_panel.clear_app()
        if on_build:
            self.review_shadow.hide()
            page.side.take(app_entry)
            if not busy:
                flow.refresh()
            return
        self.review_panel.show()
        self._adapt_thread()
        if opening:
            self._slide_in_review()
        self.review_panel.setFocus()
        if not busy:
            flow.refresh()

    def close_review_panel(self):
        if not hasattr(self, "review_panel"):
            return
        if self.review_animation is not None:
            self.review_animation.stop()
            self._review_slide_done()
        self._release_review_flow()
        if getattr(self, "build_page", None) is not None:
            self.build_page.side.give_back()
        self.review_panel.clear()
        self.review_panel.hide()
        self.review_shadow.hide()
        self._sync_tools()
        if not self.thread_id:
            self.chat_column.show()

    def approve_review(self):
        flow = self.review_flow
        if flow is None:
            return
        if flow.cancelled.is_set():
            self.close_review_panel()
            return
        if flow.job:
            self.review_panel.set_error("Another action is still running. Try again shortly.")
            return
        self.review_panel.set_approving()
        flow.apply(confirmed=True)

    def _review_state(self, kind, value):
        panel = self.review_panel
        if kind == "loaded":
            panel.show_review(value)
        elif kind == "applied" and panel.review is not None:
            panel.set_approved(panel.review.source.name)
        elif kind == "error":
            panel.set_error(str(value))
        elif kind == "revoked":
            self.close_review_panel()
        else:
            panel.set_idle()

    def _release_review_flow(self):
        flow, self.review_flow = self.review_flow, None
        if flow is not None:
            try:
                flow.state.disconnect(self._review_state)
            except (RuntimeError, TypeError):
                pass

    def _place_review_shadow(self):
        panel, shadow = self.review_panel, self.review_shadow
        show = (
            not panel.isHidden() and self.chat_column.isVisible() and panel.graphicsEffect() is None
        )
        if show:
            edge = panel.mapTo(self.chat_page, QPoint(0, 0))
            shadow.setGeometry(edge.x() - shadow.width(), edge.y(), shadow.width(), panel.height())
            shadow.raise_()
        shadow.setVisible(show)

    def _slide_in_review(self):
        if self.reduced_motion:
            return
        from PySide6.QtCore import QEasingCurve, QParallelAnimationGroup, QPropertyAnimation
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        panel = self.review_panel
        end = panel.pos()
        effect = QGraphicsOpacityEffect(panel)
        panel.setGraphicsEffect(effect)
        group = QParallelAnimationGroup(self)
        for target, name, start, finish in (
            (panel, b"pos", end + QPoint(24, 0), end),
            (effect, b"opacity", 0.0, 1.0),
        ):
            animation = QPropertyAnimation(target, name, group)
            animation.setDuration(200)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            animation.setStartValue(start)
            animation.setEndValue(finish)
            group.addAnimation(animation)
        group.finished.connect(self._review_slide_done)
        self.review_animation = group
        self._place_review_shadow()
        group.start()

    def _review_slide_done(self):
        self.review_animation = None
        self.review_panel.setGraphicsEffect(None)
        self._place_review_shadow()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "thread_panel"):
            self._adapt_thread()
            QTimer.singleShot(0, self._adapt_thread)
            compact = self.height() < 760
            self.composer_hint.setVisible(not compact)  # short windows keep the room for messages
            QTimer.singleShot(0, self.agent_runs.refit)
            self._sync_tools()
            QTimer.singleShot(0, self.align_reading_column)
            self.conversation_date.setContentsMargins(
                0, 8 if compact else 12, 0, 6 if compact else 8
            )

    READING_WIDTH = 828  # the centre line the pages use
    CHAT_WIDTH = 4000  # no centred column: the design runs messages the full width of the pane

    def align_reading_column(self):
        """Pages sit on the conversation's own gutter: 44 when narrow, centred when wide."""
        from shiboken6 import isValid

        gutter = max(44, (self.pages.width() - self.READING_WIDTH) // 2 + 44)
        self.page_layouts = [page for page in getattr(self, "page_layouts", []) if isValid(page)]
        for page in self.page_layouts:
            page.setContentsMargins(gutter, 28, gutter, 28)

    def open_agent_activity(self):
        if getattr(self, "agent_setup_needed", False):
            from aedrova.desktop.projects import open_project

            open_project(self)
            return
        from aedrova.desktop.builds import open_build

        open_build(self)

    def update_agent_cancel(self):
        build = getattr(self, "build_dialog", None)
        build_active = bool(
            build
            and not build.invalidated
            and (
                build.pending
                or build.background_transition
                or getattr(build, "clarification", None)
            )
        )
        query = getattr(self, "dot_query", None)
        active = bool(build_active and build.workspace == self.workspace_id) or bool(
            query and query.workspace == self.workspace_id
        )
        for composer in self.all_composers():
            composer.set_running(active)
        self.agent_clock.set_active(active)
        if not (build_active or query) and hasattr(self, "agent_feed"):
            self.agent_feed.finish_pending()
        self.build_activity.configure(self.theme, self.reduced_motion, active)

    def agent_event(self, workspace, text, *, update_activity=True):
        if workspace != self.workspace_id:
            return
        if text == self.last_agent_event:
            return
        self.last_agent_event = text
        from aedrova.agents import narration

        update = narration.unmark(text)
        if text.startswith(("Assigned to ", "Bud · ")):
            self.agent_feed.add_narration(text)
            self.agent_activity(workspace, text)
            return
        if update is not None:
            line = narration.clip(update)
            if line:
                self.agent_activity(workspace, line)
                self.agent_feed.add_narration(line)
            return
        build = getattr(self, "build_dialog", None)
        query = getattr(self, "dot_query", None)
        building = bool(build and build.workspace == workspace and build.job)
        querying = bool(query and query.workspace == workspace)
        if (
            update_activity
            and (building or querying)
            and not text.startswith(("Running:", "$ ", "Files changed:", "Tool: "))
        ):
            self.agent_activity(workspace, text)
            return
        if text.startswith("$ "):
            summary = text.splitlines()[0][:200] + " · " + text.splitlines()[-1]
        elif text.startswith("Files changed:"):
            import json
            from pathlib import Path

            try:
                names = [Path(c["path"]).name for c in json.loads(text.split(":", 1)[1])]
                summary = "Edited " + ", ".join(names[:6])
            except (ValueError, TypeError, KeyError):
                summary = "Updated project files"
        else:
            summary = text[:1400]
        self.activity_workspace = workspace
        self.activity_channel = getattr(self, "activity_channel", self.channel_id)
        account = getattr(self, "account_dialog", None)
        preferences = account.snapshot.get("agent_preferences", []) if account else []
        self.agent_feed.author_name = next(
            (p["nickname"] for p in preferences if p["workspace_id"] == workspace), "Aedrova"
        )
        active = getattr(self, "build_dialog", None)
        if active and getattr(active, "teammate", None) and active.workspace == workspace:
            self.agent_feed.author_name = active.teammate["config"]["name"]
        query = getattr(self, "dot_query", None)
        bud = (
            getattr(query, "bud", None)
            if query
            else getattr(active, "bud", None)
            if active and active.workspace == workspace
            else None
        )
        if bud:
            self.agent_feed.author_name = bud["name"]
        self.agent_feed.add_event(text)
        if self.activity_channel == self.channel_id:
            self.messages.set_agent_visible(True)
            self.message_stack.setCurrentIndex(0)
        if update_activity and building:
            phase = "Working · latest update below"
            if text.startswith("Running:"):
                phase = "Running command · " + text.removeprefix("Running:").strip()[:100]
            elif text.startswith("Files changed:"):
                phase = summary
            self.agent_activity(workspace, phase)

    def present_agent_card(self, workspace):
        """Bring an approval or question card into view in the conversation."""
        if workspace == self.workspace_id:
            self.messages.refresh_agent()
            self.messages.set_agent_visible(True)
            self.message_stack.setCurrentIndex(0)

    def cancel_agent(self):
        query = getattr(self, "dot_query", None)
        if query and hasattr(query, "runner"):
            query.runner.cancel()
        build = getattr(self, "build_dialog", None)
        if build and build.workspace == self.workspace_id:
            build.cancel()

    def agent_activity(self, workspace, text):
        self.activity_workspace = workspace
        account = getattr(self, "account_dialog", None)
        preferences = account.snapshot.get("agent_preferences", []) if account else []
        nickname = next(
            (p["nickname"] for p in preferences if p["workspace_id"] == workspace), "Aedrova"
        )
        active = getattr(self, "build_dialog", None)
        if active and getattr(active, "teammate", None) and active.workspace == workspace:
            nickname = active.teammate["config"]["name"]
        bud = getattr(active, "bud", None)
        if bud and active.workspace == workspace and not getattr(self, "dot_query", None):
            nickname = bud["name"]
        query = getattr(self, "dot_query", None)
        bud = getattr(query, "bud", None)
        if bud and getattr(query, "workspace", None) == workspace:
            nickname = bud["name"]
        self.build_activity.setText(text[:105])
        if workspace == self.workspace_id:
            self.activity_channel = getattr(self, "activity_channel", self.channel_id)
            build = getattr(self, "build_dialog", None)
            if getattr(self, "dot_query", None) or (
                build
                and (
                    build.pending
                    or build.background_transition
                    or getattr(build, "clarification", None)
                )
            ):
                self.agent_feed.set_status(nickname, text)
                if self.activity_channel == self.channel_id:
                    self.messages.set_agent_visible(True)
                    self.message_stack.setCurrentIndex(0)
        self.build_activity.setToolTip(text + "\nPrivate build activity. Click for details.")
        self.build_activity.setVisible(workspace == self.workspace_id)
        self.update_agent_cancel()
        build = getattr(self, "build_dialog", None)
        self.build_activity.configure(
            self.theme,
            self.reduced_motion,
            bool(getattr(self, "dot_query", None))
            or bool(
                build
                and build.workspace == workspace
                and (build.pending or build.background_transition)
            ),
        )

    def finish_agent_response(
        self,
        workspace,
        text,
        *,
        source_channels=None,
        file_summary=None,
        open_changes=None,
        outcome="done",
    ):
        self.agent_feed.finish_with_result(text, file_summary=file_summary, outcome=outcome)
        if file_summary:
            self.messages.remember_build_summary(
                self.agent_feed.reply_row.response_id, workspace, file_summary, open_changes
            )
        from datetime import UTC, datetime

        self.completed_agent_response = (
            workspace,
            getattr(self, "activity_channel", self.channel_id),
            text,
            self.agent_feed.reply_row.author.text(),
            datetime.now(UTC).isoformat(),
            self.agent_feed.reply_row.response_id,
            self.agent_feed.reply_row.character_config,
            tuple(source_channels or ()),
        )
        visible = workspace == self.workspace_id and self.activity_channel == self.channel_id
        if visible:
            self.message_stack.setCurrentIndex(0)
        self.update_agent_cancel()
        self.build_activity.hide()
        self.messages.set_agent_visible(visible)
        self.archive_finished_agent(keep_live=True)

    def archive_finished_agent(self, *, keep_live=False):
        finished = getattr(self, "completed_agent_response", None)
        if not keep_live:
            self.completed_agent_response = None
        if not finished or not self.connected.active:
            return
        if not keep_live:
            self.connected.render_local_messages()
            return
        workspace, channel, text, author, sent_at, response_id, bud_avatar, sources = finished
        self.connected.complete_agent_reply(
            workspace,
            channel,
            text,
            author,
            sent_at=sent_at,
            response_id=response_id,
            bud_avatar=bud_avatar,
            source_channels=sources,
            share=False,
        )

    def send_agent_choice(self, author, text, free, question=""):
        """A choice button or typed answer continues the work right away."""
        if not self.current_user():
            return
        if question:  # "yes" alone would not say what it agrees to
            message = f'@{author} {ANSWER_PREFIX} "{question}": {text}'
        elif free:
            message = f"@{author} {text}"
        else:
            message = f"@{author} Please continue with this option: {text}"
        self.send_message(message)

    def draft_agent_choice(self, composer, author, option):
        if not self.current_user() or (composer.thread and not self.thread_id):
            return
        editor = composer.editor
        cursor = editor.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        separator = "\n\n" if editor.toPlainText().strip() else ""
        cursor.insertText(f"{separator}@{author} Please continue with this option: {option}")
        editor.setTextCursor(cursor)
        editor.setFocus()

    def _start_chat_agent(self, text, composer, launch):
        workspace, channel = self.workspace_id, self.channel_id
        parent = self.thread_id if composer is self.thread_composer else None
        if text.split(maxsplit=1)[0].casefold() == "/build":
            if launch():
                self.agent_request_origin = (workspace, channel, parent, None)
                (composer or self.composer).clear_submission(text)
                self._save_drafts()
            return

        identifier = self.connected.send(text, parent, composer=composer)
        if not identifier or not launch():
            return
        self.agent_request_origin = (workspace, channel, parent, identifier)
        if not parent:
            self.getting_started.prompt_sent(text, identifier)
            self.messages.agent_anchor = identifier
            self.messages.refresh_agent()

    def _answer_directly(self, text, composer, author, reply):
        """Post the person's message and answer it at once, without a model call."""
        workspace, channel = self.workspace_id, self.channel_id
        parent = self.thread_id if composer is self.thread_composer else None

        def deliver():
            origin = getattr(self, "agent_request_origin", None)
            prompt_id = origin[3] if origin and origin[:2] == (workspace, channel) else None
            self.finish_conversation_response(workspace, channel, parent, reply, author, prompt_id)

        def launch():
            QTimer.singleShot(0, deliver)
            return True

        self._start_chat_agent(text, composer, launch)

    def finish_conversation_response(
        self,
        workspace,
        channel,
        parent,
        text,
        author,
        prompt_id=None,
        *,
        source_channels=None,
        bud_avatar=None,
        successful=True,
        share=True,
    ):
        self.completed_agent_response = None
        self.connected.complete_agent_reply(
            workspace,
            channel,
            text,
            author,
            parent,
            prompt_id,
            source_channels=source_channels,
            bud_avatar=bud_avatar,
            share=share and successful,
        )
        self.agent_feed.clear()
        if workspace == self.workspace_id:
            self.build_page.show_result(text)
        self.build_activity.hide()
        self.update_agent_cancel()
        if successful and parent is None and not bud_avatar:
            self.getting_started.reply_received(workspace, channel, prompt_id, text)
        from aedrova.desktop.notification_events import agent_reply

        agent_reply(self, workspace, channel, parent, text, author, successful=successful)

    def start_agent_request(self, text, *, composer=None, pinned=()):
        from aedrova.agents.context import agent_mention, build_command, without_mention

        if len(text.strip()) > 10000:
            self.notify("Keep your message under 10,000 characters.")
            return True
        self.pending_pinned = tuple(pinned)  # each request starts with only its own reference
        if getattr(self, "completed_agent_response", None):
            self.archive_finished_agent()
            self.agent_feed.clear()
        preferences = self.account_dialog.snapshot.get("agent_preferences", [])
        nickname = next(
            (p["nickname"] for p in preferences if p["workspace_id"] == self.workspace_id),
            "Aedrova",
        )
        from aedrova.dots.client import mention, mention_match

        rows = [
            r
            for r in self.account_dialog.snapshot.get("dots", [])
            if r["workspace_id"] == self.workspace_id
        ]
        dot = mention(text, rows)
        task = build_command(text, nickname)
        bud_match = mention_match(text, dot) if dot else None
        main_match = agent_mention(text, nickname)
        addressed_bud = bud_match and (not main_match or bud_match.start() <= main_match.start())
        bud = dot if dot and (task is None or addressed_bud) else None
        if task is None and bud is None:
            return False
        recipient = bud_match if bud else main_match
        candidate = without_mention(text, recipient) if recipient else text.strip()
        request = candidate if bud else task
        picker = getattr(composer, "models", None)
        model = picker.selection() if picker and not bud else None
        explicit_build = text.split(maxsplit=1)[0].casefold() == "/build"
        from aedrova.agents.intent import (
            asks_for_standalone_build,
            only_makes_a_folder,
            requested_project,
        )
        from aedrova.desktop.open_result import open_result

        if not bud and not explicit_build:
            if open_result(self, text, composer, nickname, candidate):
                return True

        named = requested_project(candidate)
        if named and only_makes_a_folder(candidate):
            self._make_folder(text, composer, nickname, candidate, named)
            return True
        from aedrova.desktop.dot_analysis import start_analysis
        from aedrova.desktop.task_model import offer, suggestion

        def launch(override=None):
            selected = override or model
            options = {"model": selected} if selected else {}
            if explicit_build:
                return self._begin_build(candidate, request, bud, studio=True, **options)
            if not bud and asks_for_standalone_build(candidate):
                return self._begin_build(candidate, candidate, bud, new=True, **options)
            return start_analysis(
                self,
                candidate,
                bud=bud,
                on_build=lambda new=False: self._begin_build(
                    candidate, request, bud, new=new, **options
                ),
                **options,
            )

        def begin():
            build = getattr(self, "build_dialog", None)
            if (
                model
                and not getattr(self, "dot_query", None)
                and not (build and (build.pending or build.background_transition))
            ):
                alternative = suggestion(picker.rows, model, candidate)
                if alternative:
                    return offer(self, picker, model, alternative, launch)
            return launch()

        self._start_chat_agent(text, composer, begin)
        return True

    def _make_folder(self, text, composer, nickname, candidate, named):
        """Just a folder: the agent works inside a project copy, so the app makes it itself."""
        from aedrova.agents.intent import wants_folder_opened
        from aedrova.desktop.projects import use_named_project

        try:
            folder = use_named_project(self, *named)
        except (OSError, ValueError, PermissionError):
            self.notify("Could not create that project folder. Check the name and try again.")
            return
        opened = False
        if wants_folder_opened(candidate):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        self._answer_directly(
            text,
            composer,
            nickname,
            f"I created the folder **{folder.name}** at `{folder}`"
            + (" and opened it." if opened else ".")
            + " It is now this workspace’s project, so the next build starts there.",
        )

    def _begin_build(self, candidate, request, bud, *, studio=False, new=False, model=None):
        """Prepare the project folder and start the build. True when it started."""
        from aedrova.agents.intent import requested_project, without_folder_request
        from aedrova.desktop.builds import open_build, start_background_build
        from aedrova.desktop.projects import binding, ensure_project, use_named_project

        existing = getattr(self, "build_dialog", None)
        if new and (
            getattr(self, "dot_query", None)
            or (existing and (existing.pending or existing.background_transition))
        ):
            self.notify("The agent is already working. Wait or stop the current task.")
            return False

        options = {"bud": bud} if bud else {}
        if model:
            options["model"] = model
        named = requested_project(candidate)
        if named:
            try:
                folder = use_named_project(self, *named)
            except (OSError, ValueError, PermissionError):
                self.notify("Could not create that project folder. Check the name and try again.")
                return False
            request = (
                f'The project folder "{folder.name}" already exists at {folder} and is the '
                "working project. Aedrova created it and it is empty, so do not try to create "
                "it. Do this in the project: " + without_folder_request(candidate)
            )
            self.notify(f"Using the project folder {folder}")
        # Something new gets its own folder, never the files of the project already connected.
        # An answer to the agent's question continues that work where it is.
        fresh = new and not named and not candidate.startswith(ANSWER_PREFIX)
        if fresh or not binding(self).get("folder"):
            try:
                created = ensure_project(self, request, fresh=fresh)
            except (OSError, PermissionError):
                created = None
            if created:
                self.notify(f"Starting in a new project folder: {created}")
        if studio or binding(self).get("background_build") is False:
            return bool(open_build(self, request, **options))
        return bool(start_background_build(self, request, **options))

    def _local_message(self, identifier):
        return next(
            (
                m
                for root in self.channel.messages
                for m in [root, *root.replies]
                if m.id == identifier
            ),
            None,
        )

    def react_message(self, identifier, emoji, present):
        if self.connected and self.connected.active:
            self.connected.interact(identifier, emoji, present)
            return
        message = self._local_message(identifier)
        if not message or message.unsent:
            return
        existing = next((r for r in message.reactions if r["emoji"] == emoji), None)
        if present and not existing:
            message.reactions.append({"emoji": emoji, "count": 1, "mine": True})
        elif existing and bool(existing.get("mine")) != present:
            existing["count"] += 1 if present else -1
            existing["mine"] = present
            message.reactions = [r for r in message.reactions if r["count"] > 0]
        self._refresh_interactions()

    def unsend_message(self, identifier):
        if self.connected and self.connected.active:
            self.connected.interact(identifier)
            return
        message = self._local_message(identifier)
        if message and message.mine and not message.unsent:
            message.body, message.unsent = "Message unsent.", True
            message.attachment, message.attachment_id = "", ""
            message.reactions.clear()
            self._refresh_interactions()

    def _refresh_interactions(self):
        self.messages.show_messages(self.channel.messages, force=True)
        self.sync_pinned_banner()
        if self.thread_id:
            parent = self._local_message(self.thread_id)
            if parent:
                self.thread_messages.show_messages([parent, *parent.replies], force=True)

    def send_message(self, text):
        if self.connected and self.connected.active:
            if self.connected.waiting_for_messages():
                return
            if self.start_agent_request(text, composer=self.composer):
                return
            self.connected.send(text)
            return
        try:
            message = self.store.send(self.workspace_id, self.channel_id, text)
        except ValueError as exc:
            self.notify(str(exc))
            return
        self.messages.conversation_model.append(message)
        self.messages.animate_sent(message.id)
        self.message_stack.setCurrentIndex(0)
        self.composer.clear()
        self.store.drafts[(self.workspace_id, self.channel_id, "")] = ""
        QTimer.singleShot(0, self.messages.scrollToBottom)
        self.notify(
            "Saved locally. Agent execution isn’t connected in demo mode."
            if "@aedrova" in text.lower()
            else "Message added to this demo workspace."
        )

    def send_reply(self, text):
        if self.connected and self.connected.active:
            if self.start_agent_request(text, composer=self.thread_composer):
                return
            self.connected.send(text, self.thread_id or None)
            return
        if not self.thread_id:
            return
        try:
            message = self.store.send(self.workspace_id, self.channel_id, text, self.thread_id)
        except ValueError as exc:
            self.notify(str(exc))
            return
        parent = next(m for m in self.channel.messages if m.id == self.thread_id)
        self.thread_messages.show_messages([parent, *parent.replies])
        self.thread_messages.animate_sent(message.id)
        self.thread_title.setText(f"Thread · {len(parent.replies)} replies")
        self.messages.conversation_model.refresh(self.thread_id)
        self.messages.scheduleDelayedItemsLayout()
        self.thread_composer.clear()
        self.store.drafts[(self.workspace_id, self.channel_id, self.thread_id)] = ""
        QTimer.singleShot(0, self.thread_messages.scrollToBottom)
        self.notify("Reply added to this demo workspace.")

    def open_product_memory(self):
        from aedrova.desktop.product_memory import open_memory

        open_memory(self)

    def all_composers(self):
        extra = getattr(self, "build_composer", None)
        return [self.composer, self.thread_composer] + ([extra] if extra else [])

    def select_tab(self, index):
        if not 0 <= index < len(self.tab_buttons):
            return
        if index == 4:
            people = self.pages.widget(4)
            if hasattr(people, "channel") and people.channel != self.channel_id:
                people.generation += 1
                people.channel = self.channel_id
                people.results.clear()
                people.notice.clear()
        self.pages.setCurrentIndex(index)
        self.header.show()
        self._sync_tools()
        if hasattr(self, "space_symbol"):
            self.space_symbol.setText("↗" if self.channel.direct else "#")
        for i, tab in enumerate(self.tab_buttons):
            tab.blockSignals(True)
            tab.setChecked(i == index)
            tab.blockSignals(False)
        if hasattr(self, "top_tabs"):
            self.top_tabs.sync()
        if index == 0 and hasattr(self, "thread_panel"):
            self._adapt_thread()
        self._drop_automatic_focus()
        if index in (3, 4) and hasattr(self.pages.currentWidget(), "load"):
            QTimer.singleShot(0, self.pages.currentWidget().load)

    def _drop_automatic_focus(self):
        """Qt focuses a page's first row, which looks selected. Keyboard users keep it."""
        from aedrova.desktop import motion

        focused = self.focusWidget()  # this window's own, active or not
        page = self.pages.currentWidget()
        if (
            not motion.INPUT.keyboard
            and isinstance(focused, QPushButton)
            and page.isAncestorOf(focused)
        ):
            focused.clearFocus()

    def _toggle_tools(self, checked):
        self._tools_preference = checked
        self._sync_tools()

    def _sync_tools(self):
        shell = getattr(self, "bud_shell", None)
        if getattr(self, "mode_switch", None) and self.mode_switch.mode == "build":
            self.primary_navigation.hide()
            return
        if shell is not None and self.pages.currentWidget() is shell:
            self.primary_navigation.hide()  # the Bud shell has its own left rail
            return
        available = self.width() - (0 if self.sidebar.isHidden() else self.sidebar.width())
        browser = getattr(self, "browser_panel", None)
        # Conversation is the centre: the page rail opens by itself only on a wide window, or
        # while a page other than the conversation is showing, so it is never the only way back.
        wide = available >= 1170 or self.pages.currentIndex() != 0
        automatic = (
            available >= 950
            and wide
            and self.thread_panel.isHidden()
            and self.review_panel.isHidden()
            and (browser is None or browser.isHidden())
        )
        visible = getattr(self, "_tools_preference", automatic)
        self.channel_topic.setVisible(available > 730)
        self.thread_picker.setVisible(not visible)
        self.primary_navigation.setVisible(visible)
        self.tools_toggle.setChecked(visible)
        QTimer.singleShot(0, self.align_reading_column)

    def toggle_sidebar(self):
        self.sidebar.setVisible(not self.sidebar.isVisible())
        self._sync_tools()
        QTimer.singleShot(0, self._adapt_thread)

    def apply_message_preferences(self, *, layout=True):
        """Applies the saved message text size and send key to the whole window."""
        from aedrova.desktop import conversation

        conversation.set_text_scale(self.settings.value("textScale", 1.0, type=float))
        conversation.set_clock_format(self.settings.value("clockFormat", "system"))
        conversation.MessageEditor.send_requires_modifier = self.settings.value(
            "sendWithModifier", False, type=bool
        )
        if layout:
            for view in (self.messages, self.thread_messages):
                view.doItemsLayout()
                view.viewport().update()

    def set_theme(self, mode, *, persist=True):
        if mode not in ("system", "light", "dark"):
            raise ValueError("Unknown appearance mode")
        self.theme_mode = mode
        dark = mode == "dark" or (
            mode == "system"
            and QApplication.instance().styleHints().colorScheme() == Qt.ColorScheme.Dark
        )
        self.theme = DARK if dark else LIGHT
        QApplication.instance().setPalette(palette(self.theme))
        self.setPalette(palette(self.theme))
        setup_dialog = getattr(self, "setup_dialog", None)
        for dialog in self.findChildren(AppDialog):
            if dialog is not setup_dialog:
                dialog.setPalette(palette(self.theme))
        self.setStyleSheet(stylesheet(self.theme, reduced_transparency=self.reduced_transparency))
        self.build_activity.configure(self.theme, self.reduced_motion, self.build_activity.active)
        self.messages.set_theme(self.theme)
        self.thread_messages.set_theme(self.theme)
        self.review_panel.set_theme(self.theme)
        self.review_shadow.set_theme(self.theme)
        self._apply_materials()
        self.refresh_call_bar()
        self.theme_button.setToolTip(f"{self.theme.name.title()} appearance · click to switch")
        for name, action in self.appearance_actions.items():
            action.setChecked(name == mode)
        if persist:
            self.settings.setValue("appearance", mode)
            self.settings.sync()

    def _apply_materials(self):
        from aedrova.desktop.icons import refresh

        refresh(self, self.theme)
        self.build_activity.configure(self.theme, self.reduced_motion, self.build_activity.active)
        self.backdrop.theme = self.theme
        self.backdrop.reduced_transparency = self.reduced_transparency
        self.backdrop.invalidate()
        for panel in self.findChildren(GlassFrame):
            panel.theme = self.theme
            panel.reduced_transparency = self.reduced_transparency
            panel.update()
        for tile in self.findChildren(DocumentTile):
            tile.theme = self.theme
            tile.update()
        from aedrova.desktop.ai_teammates import Character

        for character in self.findChildren(Character):
            character.set_reduced_motion(self.reduced_motion)
        for control in self.findChildren(SpringButton):
            control.motion.set_enabled(not self.reduced_motion)

    def set_reduced_motion(self, reduced):
        self.user_reduced_motion = reduced
        self.settings.setValue("reduceMotion", reduced)
        self._use_motion(reduced or motion.system_reduces_motion())

    def changeEvent(self, event):  # noqa: N802
        if event.type() == QEvent.Type.ActivationChange and hasattr(self, "build_activity"):
            self.follow_system_motion()
        super().changeEvent(event)

    def follow_system_motion(self):
        """The computer's setting can change while the app is open."""
        wanted = self.user_reduced_motion or motion.system_reduces_motion()
        if wanted != self.reduced_motion:
            self._use_motion(wanted)

    def _use_motion(self, reduced):
        self.reduced_motion = reduced
        self.build_activity.configure(self.theme, reduced, self.build_activity.active)
        QApplication.instance().setProperty("reduceMotion", reduced)
        if hasattr(self, "collaboration"):
            self.collaboration.typing_label.sync_motion()
        self._apply_materials()

    def set_reduced_transparency(self, reduced):
        from aedrova.desktop.popup_depth import set_reduced_transparency

        set_reduced_transparency(reduced)
        self.reduced_transparency = reduced
        self.setStyleSheet(stylesheet(self.theme, reduced_transparency=reduced))
        self.settings.setValue("reduceTransparency", reduced)
        self._apply_materials()

    def toggle_theme(self):
        self.set_theme("light" if self.theme.name == "dark" else "dark")

    def _system_theme_changed(self, scheme):
        if self.theme_mode == "system":
            self.set_theme("system", persist=False)

    attention_reminder_ms = 60_000

    def install_approval_shortcuts(self):
        """Answer an approval from the keyboard without hunting for the card."""
        from PySide6.QtGui import QKeySequence, QShortcut

        from aedrova.desktop.agent_components import ALLOW_KEYS, DENY_KEYS

        self.allow_shortcut = QShortcut(QKeySequence(ALLOW_KEYS), self, self.allow_pending)
        self.deny_shortcut = QShortcut(QKeySequence(DENY_KEYS), self, self.deny_pending)

    def pending_approval(self):
        from aedrova.desktop.agent_components import ApprovalCard

        return next(
            (
                card
                for card in self.agent_feed.cards()
                if isinstance(card, ApprovalCard) and not card.resolved
            ),
            None,
        )

    def allow_pending(self):
        card = self.pending_approval()
        if card is not None:
            card.allow.click()

    def deny_pending(self):
        card = self.pending_approval()
        if card is not None:
            card.deny.click()

    def request_attention(self):
        """Call the dock icon when the agent needs the person and Aedrova is in the background.

        It repeats once a minute until someone answers, so a build is never left waiting
        silently behind another app.
        """
        from PySide6.QtWidgets import QApplication

        if QApplication.applicationState() == Qt.ApplicationState.ApplicationActive:
            return
        QApplication.alert(self, 0)
        if not self.agent_feed.waiting_on_person():
            return
        timer = getattr(self, "attention_timer", None)
        if timer is None:
            timer = self.attention_timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self.request_attention)
        timer.start(self.attention_reminder_ms)

    def notify(self, text):
        self.notice.setText(text)
        self.notice.show()
        self.notice_timer.start(6500)

    def _reset_notice(self):
        if getattr(self, "bud_shell", None) is not None:
            self.notice.hide()  # a Bud page has no footer row to keep steady
            return
        if self.connected and self.connected.active:
            self.notice.setText("")  # keep the row: hiding it would shift the composer
            return
        self.notice.setText("Demo workspace · messages and new spaces reset when the app closes.")
        self.notice.show()

    def workspace_menu(self):
        menu = AppMenu(self)
        for workspace in self.store.workspaces:
            menu.addAction(
                workspace.name, lambda checked=False, wid=workspace.id: self.switch_workspace(wid)
            )
        menu.addAction("Create workspace…", self.create_workspace)
        menu.addSeparator()
        actions = [self.invite_teammates_button, self.workspace_settings_button]
        actions += [self.workspace_connectors_button, getattr(self, "memory_button", None)]
        for control in actions:
            if control is not None and control.isEnabled():
                menu.addAction(control.text().strip(), lambda checked=False, c=control: c.click())
        menu.exec(self.workspace_title.mapToGlobal(self.workspace_title.rect().bottomLeft()))

    def open_switcher(self):
        self.sidebar.show()
        self._sync_tools()
        self.search_button.show()
        self.search_button.activate()

    def jump_to(self, workspace_id, channel_id):
        self.switch_workspace(workspace_id)
        self.switch_channel(channel_id)

    def create_workspace(self):
        self.show_account("create")

    def create_local_workspace(self):
        self.dialog = CreateDialog(
            self,
            workspace=True,
            create=lambda name, topic: self.store.add_workspace(name),
        )
        self.dialog.accepted.connect(lambda: self.switch_workspace(self.dialog.result_object.id))
        self.dialog.open()
        self.dialog.name.setFocus()

    def create_channel(self):
        if self.connected and self.connected.active:
            from aedrova.desktop.channel_create import CreateChannelDialog

            existing = getattr(self, "channel_create_dialog", None)
            if existing is not None and existing.isVisible():
                existing.raise_()
                return
            self.channel_create_dialog = CreateChannelDialog(self)
            self.channel_create_dialog.show()
            self.channel_create_dialog.name.setFocus()
            return
        self.dialog = CreateDialog(
            self,
            workspace=False,
            create=lambda name, topic: self.store.add_channel(self.workspace_id, name, topic),
        )
        self.dialog.accepted.connect(lambda: self.switch_channel(self.dialog.result_object.id))
        self.dialog.open()
        self.dialog.name.setFocus()

    def _render_pages(self):

        selected = self.pages.currentIndex()
        files_search = getattr(self.pages.widget(3), "search", None)
        files_search = files_search.text() if files_search is not None else ""
        builders = (self._project_page, self._builds_page, self._files_page)
        for index, builder in enumerate(builders, 1):
            old = self.pages.widget(index)
            self.pages.removeWidget(old)
            old.deleteLater()
            if self.connected and self.connected.active and index == 1:
                from aedrova.desktop.project_page import project_page

                self.pages.insertWidget(index, project_page(self))
            elif self.connected and self.connected.active and index == 2:
                from aedrova.desktop.work_pages import work_page

                self.pages.insertWidget(index, work_page(self))
            elif self.connected and self.connected.active:
                from aedrova.desktop.work_pages import files_page

                self.pages.insertWidget(index, files_page(self, files_search))
            else:
                self.pages.insertWidget(index, builder())
        old = self.pages.widget(4)
        self.pages.removeWidget(old)
        old.deleteLater()
        from aedrova.desktop.collaboration import ChatPanel

        people = ChatPanel(self.collaboration, "people", self.channel_id)
        people.setWindowFlags(Qt.WindowType.Widget)
        people.setObjectName("ConversationPeople")
        people.setWindowTitle("People in this conversation")
        people.search.setPlaceholderText("Find someone in this conversation…")
        from aedrova.desktop.work_pages import dress_people

        dress_people(people)
        self.pages.insertWidget(4, people)
        self.pages.setCurrentIndex(max(0, selected))
        self._apply_materials()

    def _page(self, title, description):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("Chat")
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(44, 28, 44, 28)
        layout.setSpacing(12)
        self.page_layouts = getattr(self, "page_layouts", []) + [layout]
        layout.addWidget(label(title, "heading", wrap=True))
        layout.addWidget(label(description, "muted", wrap=True))
        layout.addSpacing(8)
        return scroll, layout

    def _card(self, title, description, action_text="", action=None):
        card = GlassFrame()
        card.theme = self.theme
        card.reduced_transparency = self.reduced_transparency
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)
        layout.addWidget(label(title, "title"))
        layout.addWidget(label(description, "muted", wrap=True))
        if action_text:
            control = button(action_text, role="outline")
            control.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            control.clicked.connect(action)
            layout.addWidget(control)
        return card

    def _project_page(self):
        page, layout = self._page(
            "Projects",
            "The context, the decisions, and the next thing you're making.",
        )
        hero = GlassFrame(layer="hero")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(30, 30, 30, 30)
        hero_layout.setSpacing(16)
        hero_layout.addWidget(label("Sample project", "display", wrap=True))
        hero_layout.addWidget(
            label(
                "A simpler first five minutes. Three thoughtful steps from an idea to a workspace.",
                "muted",
                wrap=True,
            )
        )
        hero_layout.addSpacing(16)
        steps = QHBoxLayout()
        for number, title in (("01", "Workspace"), ("02", "Your team"), ("03", "A project")):
            column = QVBoxLayout()
            column.addWidget(label(number, "section"))
            column.addWidget(label(title))
            steps.addLayout(column)
        hero_layout.addLayout(steps)
        hero_layout.addStretch()
        action = button("Explore the brief", role="primary")
        action.clicked.connect(lambda: self.show_document("Product brief.md"))
        hero_layout.addWidget(action, alignment=Qt.AlignmentFlag.AlignLeft)
        tile = DocumentTile("Design principles", "A quieter way to work.", "02")
        tile.clicked.connect(lambda: self.show_document("Design principles.md"))
        connection = self._card(
            "Connect your project",
            "Repository access is not connected in demo mode.",
        )
        layout.addWidget(AdaptiveBento([hero, tile, connection], asymmetric=True))
        layout.addStretch()
        return page

    def _builds_page(self):
        page, layout = self._page(
            "Builds",
            "Plans, progress and reviews in a connected workspace.",
        )
        layout.addWidget(
            self._card(
                "Ready when your team is.",
                "No builds have run. In a connected workspace, mention @Aedrova in a conversation "
                "to propose a plan. You stay in control of what gets pushed.",
                "Go to the conversation",
                lambda: self.select_tab(0),
            )
        )
        layout.addWidget(label("Agent execution isn’t connected in demo mode.", "muted"))
        layout.addStretch()
        return page

    def _files_page(self):
        page, layout = self._page(
            "Files",
            "The references behind the work. Open a sample document to take a closer look.",
        )
        tiles = []
        for number, name, title, description in (
            ("01", "Product brief.md", "Product brief", "Purpose, scope, and the next step."),
            (
                "02",
                "Design principles.md",
                "Design principles",
                "Simple. Considered. Quietly useful.",
            ),
        ):
            tile = DocumentTile(title, description, number)
            tile.clicked.connect(lambda checked=False, file=name: self.show_document(file))
            tiles.append(tile)
        layout.addWidget(AdaptiveBento(tiles))
        layout.addStretch()
        return page

    def take_meeting_notes(self):
        from aedrova.desktop.local_meeting_notes import open_local_meeting_notes

        open_local_meeting_notes(self)

    def start_channel_call(self, mode):
        from aedrova.desktop.meeting_call import open_channel_call

        open_channel_call(self, mode=mode)

    def refresh_call_bar(self, meeting=None):
        from PySide6.QtGui import QColor

        from aedrova.desktop.meeting_icons import meeting_icon

        if not hasattr(self, "call_buttons"):
            return
        if meeting is None:
            from aedrova.desktop.meeting_activity import current_meetings

            meeting = next(
                (m for m in current_meetings(self) if m["channel_id"] == self.channel_id), None
            )
        for kind, control in self.call_buttons.items():
            if kind == "notes":
                from aedrova.desktop.icons import icon

                control.setIcon(icon("meeting_notes", self.theme.text))
                control.setIconSize(QSize(20, 20))
                control.setToolTip("Take notes from Zoom, Meet or Teams")
                control.setAccessibleName("Take meeting notes")
                continue
            control.setIcon(meeting_icon(kind, QColor(self.theme.text)))
            control.setIconSize(QSize(20, 20))
            if kind != "settings":
                title = ("Join" if meeting else "Start") + (
                    " audio call" if kind == "phone" else " video call"
                )
                control.setToolTip(title)
                control.setAccessibleName(title)
        count = len((meeting or {}).get("participants", []))
        self.call_count.setVisible(bool(meeting))
        self.call_count.setText(str(count))
        self.call_count.setToolTip(f"{count} participants in this channel’s call")
        self.call_count.setAccessibleName(f"{count} call participants")

    def open_call_options(self):
        from aedrova.desktop.local_meeting_notes import open_local_meeting_notes
        from aedrova.desktop.meeting_setup import open_meeting_setup

        menu = AppMenu(self)
        menu.addAction("Take meeting notes…", lambda: open_local_meeting_notes(self))
        suggestion = menu.addAction("Suggest meeting notes")
        suggestion.setCheckable(True)
        suggestion.setChecked(self.meeting_detection.enabled())
        suggestion.toggled.connect(self.meeting_detection.set_enabled)
        menu.addAction("Check meeting devices…", lambda: open_meeting_setup(self))
        menu.addAction("Meeting settings & transcripts…", self.open_meeting_hub)
        from aedrova.desktop.hosted_calls import hosted_calls_enabled

        if hosted_calls_enabled():
            menu.addAction("Hosted audio call…", lambda: self.start_channel_call("audio"))
            menu.addAction("Hosted video call…", lambda: self.start_channel_call("video"))
        self.call_options = menu
        menu.popup(
            self.call_buttons["settings"].mapToGlobal(
                self.call_buttons["settings"].rect().bottomRight()
            )
        )

    def open_meeting_hub(self):
        existing = getattr(self, "meeting_hub", None)
        if existing:
            existing.reject()
            existing.deleteLater()
        dialog = AppDialog(self)
        dialog.setWindowTitle("Meeting settings")
        dialog.resize(760, 680)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._meetings_page())
        done = button("Done", role="outline")
        done.clicked.connect(dialog.accept)
        layout.addWidget(done, alignment=Qt.AlignmentFlag.AlignRight)
        self.meeting_hub = dialog
        self.meeting_hub_scope = (self.workspace_id, self.channel_id)
        account = getattr(self, "account_dialog", None)
        if account:
            account.session_closed.connect(dialog.reject)
        dialog.show()

    def _meetings_page(self):
        self.meeting_destination = None
        from aedrova.desktop.local_meeting_notes import open_local_meeting_notes
        from aedrova.desktop.meeting_setup import open_meeting_setup

        page, layout = self._page(
            "Meetings",
            "Meet in this channel. Device checks are local; calls require the meeting service.",
        )
        notes_action = button("Take notes in Zoom, Meet or Teams", role="outline")
        notes_action.clicked.connect(lambda: open_local_meeting_notes(self))
        layout.addWidget(notes_action)
        layout.addWidget(
            self._card(
                "Together, in the same room.",
                "Start a call from a channel, share your screen, and keep the decisions close "
                "to the work. Transcription and AI access will always be explicit choices.",
                "Check meeting devices",
                lambda: open_meeting_setup(self),
            )
        )
        from aedrova.desktop.meeting_activity import MeetingAction, current_meetings
        from aedrova.desktop.meeting_call import open_channel_call

        active = next(
            (m for m in current_meetings(self) if m["channel_id"] == self.channel_id), None
        )
        self.meeting_action_layout = QVBoxLayout()
        self.meeting_action_layout.addWidget(
            MeetingAction(self.theme, active, lambda: open_channel_call(self))
        )
        layout.addLayout(self.meeting_action_layout)
        if self.connected and self.connected.active:
            from aedrova.desktop.controls import ChoiceBox

            layout.addWidget(label("Meeting announcements", "section"))
            destinations = ChoiceBox()
            self.meeting_destination = destinations
            destinations.setAccessibleName("Meeting announcement channel")
            public = [
                c
                for c in self.account_dialog.snapshot.get("channels", [])
                if c["workspace_id"] == self.workspace_id
                and not c.get("private")
                and c.get("kind", "channel") == "channel"
            ]
            for channel in public:
                destinations.addItem("#" + channel["name"], channel["id"])
            preferences = self.account_dialog.snapshot.get("meeting_activity", {}).get(
                "preferences", []
            )
            selected = next(
                (
                    p["announcement_channel"]
                    for p in preferences
                    if p["workspace_id"] == self.workspace_id
                ),
                None,
            )
            selected = selected or next((c["id"] for c in public if c["name"] == "general"), None)
            destinations.setCurrentIndex(max(0, destinations.findData(selected)))
            admin = any(
                m["workspace_id"] == self.workspace_id
                and m["user_id"] == str(self.current_user().id)
                and m["role"] in ("owner", "admin")
                for m in self.account_dialog.snapshot.get("members", [])
            )
            destinations.setEnabled(
                admin
                and not self.account_dialog.snapshot.get("meeting_activity", {}).get(
                    "setup_required"
                )
            )
            workspace = self.workspace_id

            def save_destination(_):
                channel = destinations.currentData()
                self.connected.enqueue(
                    ("meeting-channel", workspace),
                    lambda: self.account_dialog.service.rpc(
                        "set_meeting_announcement_channel",
                        {"p_workspace": workspace, "p_channel": channel},
                    ),
                    lambda _: self.connected.refresh(),
                )

            destinations.activated.connect(save_destination)
            layout.addWidget(destinations)
            layout.addWidget(
                label(
                    "Public meetings appear here and in their own channel. "
                    "Private meetings stay in their private channel.",
                    "muted",
                    wrap=True,
                )
            )
        service = getattr(getattr(self, "account_dialog", None), "service", None)
        if getattr(service, "meeting_context_enabled", False):
            from aedrova.desktop.meeting_transcript import open_transcript_history

            history = button("Review meeting transcripts", role="outline")
            history.clicked.connect(lambda: open_transcript_history(self))
            layout.addWidget(history)

        layout.addWidget(
            label(
                "Your devices stay off until you enable a check. No checks are recorded.",
                "muted",
                wrap=True,
            )
        )
        layout.addStretch()
        return page

    def show_document(self, name):
        content = {
            "Product brief.md": (
                "PRODUCT BRIEF · SAMPLE DOCUMENT\n\nOnboarding refresh\n\n"
                "Purpose\nHelp a new team reach its workspace before asking for optional setup.\n\n"
                "Three steps\n1. Create a workspace\n2. Invite teammates (optional)\n"
                "3. Connect a project\n\nAcceptance criteria\n"
                "• Existing Google sign-in continues to work.\n• Invitations can be skipped.\n"
                "• Each screen has one primary action.\n• Existing sessions remain valid.\n\n"
                "Source\nSample discussion in #product. This document is a UI fixture."
            ),
            "Design principles.md": (
                "DESIGN PRINCIPLES · SAMPLE DOCUMENT\n\nQuiet by design\n\n"
                "Keep conversation at the center. Use space, typography and restrained color "
                "to establish hierarchy.\n\nFamiliar, with less friction\n\n"
                "Channels hold discussions. Tabs offer views. Threads keep details close "
                "without interrupting the conversation.\n\nHuman control\n\n"
                "Aedrova waits to be invited. Important external actions require approval."
            ),
        }
        self.dialog = AppDialog(self)
        self.dialog.setWindowTitle(name)
        self.dialog.resize(620, 560)
        layout = QVBoxLayout(self.dialog)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addWidget(label(name, "title"))
        editor = QPlainTextEdit(content[name])
        editor.setReadOnly(True)
        editor.setAccessibleName(f"Sample document: {name}")
        layout.addWidget(editor)
        close = button("Done", role="primary")
        close.clicked.connect(self.dialog.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        self.dialog.open()

    def show_about(self):
        self.dialog = AppDialog(self)
        self.dialog.setWindowTitle("About Aedrova")
        self.dialog.resize(480, 430)
        layout = QVBoxLayout(self.dialog)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addWidget(BrandLockup(52, 26), 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(label("Where teams and AI build together.", "muted"))
        from aedrova import __version__

        layout.addWidget(label("Version " + __version__, "muted"))
        layout.addWidget(
            label(
                "Your team’s conversations, shared context and coding agent in one workspace. "
                "Your appearance and accessibility preferences are saved on this Mac.",
                wrap=True,
            )
        )
        done = button("Got it", role="primary")
        done.clicked.connect(self.dialog.accept)
        layout.addWidget(done)
        self.dialog.open()

    def current_user(self):
        account = getattr(self, "account_dialog", None)
        return account.service.user if account and account.service else None

    def display_name(self):
        user = self.current_user()
        metadata = getattr(user, "user_metadata", None) or {}
        profile = getattr(getattr(self, "account_dialog", None), "snapshot", {}).get(
            "user_profile", {}
        )
        return (
            profile.get("display_name")
            or metadata.get("full_name")
            or getattr(user, "email", "")
            or ""
        )

    def update_profile_button(self):
        footer = getattr(self, "footer", None)
        if footer is not None:
            footer.refresh()
        user = self.current_user()
        metadata = getattr(user, "user_metadata", None) or {}
        profile = getattr(getattr(self, "account_dialog", None), "snapshot", {}).get(
            "user_profile", {}
        )
        name = (
            profile.get("display_name")
            or metadata.get("full_name")
            or getattr(user, "email", "")
            or ""
        )
        initials = "".join(part[0] for part in name.split()[:2]).upper() if name else "○"
        self.profile_button.setText(
            initials + (" " + profile["status_emoji"] if profile.get("status_emoji") else "")
        )
        self.profile_button.setStyleSheet("border-radius: 8px;")
        self.profile_button.setIcon(QIcon())
        path = profile.get("avatar_path")
        collaboration = getattr(self, "collaboration", None)
        if path and collaboration:

            def photo_loaded(photo):
                current = getattr(self.account_dialog, "snapshot", {}).get("user_profile", {})
                if self.current_user() and current.get("avatar_path") == path:
                    from aedrova.desktop.profile import rounded_profile_photo

                    self.profile_button.setText("")
                    self.profile_button.setIcon(QIcon(rounded_profile_photo(photo)))
                    self.profile_button.setIconSize(QSize(34, 34))

            collaboration.load_avatar(path, photo_loaded)
        self.profile_button.setToolTip(name or "Sign in or open settings")

    def open_profile_menu(self):
        self.update_profile_button()
        menu = AppMenu(self)
        user = self.current_user()
        if user:
            identity = menu.addAction(getattr(user, "email", None) or "Signed in")
            identity.setEnabled(False)
            menu.addSeparator()
        if user:
            from aedrova.desktop.profile import open_profile_editor

            menu.addAction("Edit profile…", lambda: open_profile_editor(self))
        for workspace in self.store.workspaces:
            menu.addAction(
                workspace.name,
                lambda checked=False, wid=workspace.id: self.switch_workspace(wid),
            )
        menu.addAction("Create workspace…", self.create_workspace)
        menu.addSeparator()
        menu.addAction("Build queue", self.build_history.click)
        for control in (
            self.workspace_settings_button,
            self.invite_teammates_button,
            self.workspace_connectors_button,
            getattr(self, "memory_button", None),
        ):
            if control is not None and control.isEnabled():
                menu.addAction(control.text().strip(), lambda checked=False, c=control: c.click())
        menu.addSeparator()
        menu.addAction("Settings…", self.show_settings)
        menu.addAction("Workspace guide", self.replay_tour)
        if user:
            menu.addSeparator()
            menu.addAction("Log out", self.log_out)
        else:
            menu.addAction("Sign in with Google…", self.show_account)
        self.profile_menu = menu
        anchor = getattr(self, "footer", None) or self.profile_button
        menu.popup(anchor.mapToGlobal(anchor.rect().topRight()))

    def open_connectors(self):
        from aedrova.desktop.bud_connectors import open_connectors

        open_connectors(self)

    def show_settings(self, *, scope="personal"):
        from aedrova.desktop.preferences import SettingsDialog

        self.preferences_dialog = SettingsDialog(self, scope=scope)
        self.preferences_dialog.show()

    def show_workspace_settings(self):
        if self.current_user() and self.connected and self.connected.active:
            self.show_settings(scope="workspace")
        else:
            self.show_account("manage")

    def log_out(self):
        account = getattr(self, "account_dialog", None)
        if not self.current_user():
            self.show_account()
            return
        build = getattr(self, "build_dialog", None)
        drafts = self.composer.editor.toPlainText() or self.thread_composer.editor.toPlainText()
        if (build and build.pending) or drafts or any(self.store.drafts.values()):
            choice = QMessageBox.question(
                self,
                "Log out of Aedrova?",
                "Active builds will stop and unsent drafts will be cleared. Local build "
                "files remain.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if choice != QMessageBox.StandardButton.Yes:
                return
        account.show()
        if self.tour:
            self.tour.finish("paused")
        if getattr(self, "setup_dialog", None):
            self.setup_dialog.close()
        account.sign_out()
        self.close_review_panel()
        self.update_profile_button()

    def toggle_browser(self, *_):
        from aedrova.desktop.window_browser import toggle_browser

        toggle_browser(self)

    def ensure_account_dialog(self):
        """The account machinery, created but not shown, for flows that draw their own screens."""
        from aedrova.desktop.account import AccountDialog

        if not hasattr(self, "account_dialog"):
            self.account_dialog = AccountDialog(self, settings=self.settings)
            if hasattr(self, "localizer"):
                self.localizer.bind(self.account_dialog)
            self.account_dialog.dashboard_requested.connect(self.open_dashboard)
        return self.account_dialog

    def show_join_code(self):
        """Open the workspace join code; the email form stays the fallback for non-admins."""
        from aedrova.desktop.team_invite import open_workspace_join_code

        if not open_workspace_join_code(self, self.workspace_id):
            self.show_account("invite")

    def show_account(self, intent=None):
        self.ensure_account_dialog()
        self.account_dialog.pending_intent = intent
        if self.connected and self.connected.active:
            self.account_dialog.pending_workspace = self.workspace_id
        if self.account_dialog.service and self.account_dialog.service.user:
            if not self.account_dialog.busy or getattr(
                self.account_dialog, "background_job", False
            ):
                if self.account_dialog.snapshot.get("workspaces"):
                    if self.connected and self.connected.active and not self.connected.failures:
                        self.account_dialog.status.setText("Connected")
                    self.account_dialog.show_workspace_intent(
                        intent, self.account_dialog.pending_workspace
                    )

                    if (
                        intent != "create"
                        and not self.account_dialog.busy
                        and not (self.connected and self.connected.active)
                    ):
                        self.account_dialog.refresh()
                elif not self.account_dialog.busy:
                    self.account_dialog.refresh()
        self.account_dialog.show()
        self.account_dialog.raise_()
        self.account_dialog.activateWindow()

    def open_dashboard(self):
        account = self.account_dialog
        self.update_profile_button()
        if account.service and account.service.user:
            if self.connected is None:
                from aedrova.desktop.connected import ConnectedDashboard

                self.connected = ConnectedDashboard(self, account)
            self.connected.activate()
            self.select_tab(0)
            self.composer.editor.setFocus()
            return

        self.select_tab(0)
        self.show()
        self.raise_()
        self.activateWindow()

    def offer_github_setup(self):
        if self.current_user() and self.connected and self.connected.active:
            from aedrova.desktop.github_setup import open_github_setup

            open_github_setup(self)

    def showEvent(self, event):  # noqa: N802
        first = not getattr(self, "appeared", False)
        self.appeared = True
        super().showEvent(event)
        if first:
            motion.appear_window(self, 250)

    def show_setup(self, *, stage=None):
        from aedrova.desktop.onboarding import SetupDialog

        if self.tour:
            self.tour.finish("paused")
        existing = getattr(self, "setup_dialog", None)
        if existing and not existing.closed:
            if existing.isVisible():
                existing.raise_()
                existing.activateWindow()
            return
        self.setup_dialog = SetupDialog(self)
        if not (self.connected and self.connected.active):
            self.hide()  # no sample workspace behind setup; it appears when setup is done
        if stage is not None:
            self.setup_dialog.show_stage(stage)
        self.setup_dialog.cover_screen()
        self.setup_dialog.show()
        self.setup_dialog.raise_()

    def start_first_tour(self, waited=0):
        """Offer the short tour once, right after first-run setup. Never twice, never over work."""
        from PySide6.QtWidgets import QDialog

        from aedrova.desktop.onboarding import account_key

        status = self.settings.value(account_key(self) + "/status")
        if self.tour or status in {"completed", "skipped", "paused"}:
            return
        if waited < 600 and any(d.isVisible() for d in self.findChildren(QDialog)):
            # An invite or getting-started window is open; the tour comes when it is closed.
            QTimer.singleShot(700, self, lambda: self.start_first_tour(waited + 1))
            return
        self.show_tour()

    def show_tour(self):
        from aedrova.desktop.onboarding import SpotlightTour

        if self.tour:
            self.tour.raise_()
            return
        self.tour = SpotlightTour(self)

    def replay_tour(self):
        """The workspace guide from its first step, for anyone who skipped past it."""
        from aedrova.desktop.onboarding import account_key

        if not self.tour:
            self.settings.setValue(account_key(self) + "/step", 0)
        self.raise_()
        self.activateWindow()
        self.show_tour()

    def show_iphone_companion(self):
        from aedrova.desktop.iphone_companion import show_iphone_companion

        show_iphone_companion(self)

    def show_updates(self):
        from aedrova.desktop.release_check import ReleaseDialog

        self.release_dialog = ReleaseDialog(self)
        self.release_dialog.show()
