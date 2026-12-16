"""Native connector gallery with real verification and per-account access management."""

import re
import time
from urllib.parse import urlencode, urlparse

from PySide6.QtCore import Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFontMetrics
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLayout,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from aedrova.agents.managed import ServiceRefused, connector_origin
from aedrova.connectors.service import (
    GUEST,
    bud_tools_off,
    connect_browser_tool,
    disconnect_workspace_connection,
    switch_bud_tool,
    workspace_connections,
)
from aedrova.desktop.ai_teammates import Character
from aedrova.desktop.connector_icons import BROWSER_TOOLS, connector_pixmap
from aedrova.desktop.controls import AppDialog, ChoiceBox
from aedrova.desktop.dialogs import button, icon_button, label
from aedrova.desktop.dots import DotDialog
from aedrova.dots.client import client
from aedrova.dots.roles import ROLES, role_for, role_groups
from aedrova.dots.tasks import POLL_TIMEOUT, TaskClient

HELP = {
    "buffer": "Sign in to Buffer. Personal API keys are not accepted.",
    "github": (
        "Use a fine-grained GitHub token for this repository only. Read: Metadata, "
        "Contents, Issues, Pull requests and Deployments."
    ),
    "supabase": (
        "Use a Supabase Management API personal access token. Only project metadata is "
        "retrieved; no database rows or API keys."
    ),
    "figma": (
        "Use a Figma personal access token with file_content:read for an accessible "
        "file. Enter its file key, not its URL."
    ),
    "notion": (
        "Use an internal Notion integration token with Read content, and share only "
        "this page with the integration."
    ),
    "stripe": (
        "Use a restricted Stripe key (rk_test_ or rk_live_) with read access to Account "
        "and Balance. Enter the matching acct_ account ID."
    ),
    "search": (
        "Use your configured web-search API token. Enter a research topic. Searches "
        "use your provider allowance; up to five snippets are retrieved."
    ),
    "vercel": (
        "Use a Vercel access token scoped to the appropriate team. Enter its prj_ "
        "project ID. Only project metadata and deployments are retrieved."
    ),
}
RESOURCE_HELP = {
    "buffer": "Choose your Buffer organization after signing in, then select channels in Social.",
    "github": (
        "Open your repository on GitHub. From github.com/owner/repository, copy owner/repository."
    ),
    "supabase": "Open your project in Supabase → Project Settings → General → Reference ID. "
    "You can also copy the value after /project/ in the dashboard URL. "
    "Paste only the project reference, not a password or API key.",
    "figma": (
        "Open your Figma file. Copy the key after /design/ or /file/ in its URL, "
        "before the file name."
    ),
    "notion": "Open the shared Notion page → Share → Copy link. Copy the 32-character page ID "
    "at the end of the path, with or without hyphens; leave out the query string.",
    "stripe": (
        "Open Stripe → Settings → Business → Account details. Copy your account ID beginning acct_."
    ),
    "search": (
        "Enter the topic your Bud should research, such as competitor pricing. "
        "No project ID is needed."
    ),
    "vercel": (
        "Open your Vercel project → Settings → General → Project ID. Copy the value beginning prj_."
    ),
}

# Signing in to the vendor or opening the tool in the browser picks everything: no resource ID.
NO_RESOURCE_HELP = frozenset({"linear", *BROWSER_TOOLS})
BROWSER_COPY = "Your Bud uses {name} in your browser while Aedrova is open. You sign in yourself."
CONNECTED = "Connected for the workspace"
ACCESS_NOTE = (
    "You choose what to share on the provider’s consent screen. "
    "Access lasts up to 30 days; provider limits may end it sooner."
)

GLYPHS = {
    "buffer": "▱",
    "github": "GH",
    "supabase": "↯",
    "figma": "F",
    "notion": "N",
    "stripe": "S",
    "search": "⌕",
    "vercel": "▲",
}


CONNECTION_HOURS = 30 * 24  # 30 days; the owner chose this on 2026-12-14


def is_browser(provider):
    return bool(provider) and provider.get("kind") == "browser"


def connector_description(provider):
    if is_browser(provider):
        return BROWSER_COPY.format(name=provider["name"])
    if provider["id"] == "search":
        return "Live web research with clickable sources · Uses your team's AI allowance"
    return provider["description"]


def normalize_resource(provider, value):
    """Accept ordinary provider links without widening the authorized resource scope."""
    value = value.strip()
    if "://" not in value:
        return value
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.username or parsed.password:
        raise ValueError("Paste a secure provider link without credentials.")
    host, parts = (parsed.hostname or "").lower(), parsed.path.strip("/").split("/")
    if provider == "github" and host == "github.com" and len(parts) >= 2:
        return "/".join(parts[:2]).removesuffix(".git")
    if (
        provider == "figma"
        and host in {"figma.com", "www.figma.com"}
        and len(parts) >= 2
        and parts[0] in {"file", "design", "board"}
    ):
        return parts[1]
    if provider == "supabase" and host == "supabase.com" and "project" in parts:
        index = parts.index("project") + 1
        if index < len(parts):
            return parts[index]
    if provider == "notion" and (
        host == "notion.so" or host.endswith(".notion.so") or host.endswith(".notion.site")
    ):
        match = re.search(
            r"([a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})$", parts[-1]
        )
        if match:
            return match.group(1)
    raise ValueError("Use a link to the selected provider’s resource, or its resource ID.")


def google_state(api, workspace):
    """What the Google row may offer: the website's status plus both picker links.

    None while the website has Google switched off or Google is not connected."""
    features = api.request("/api/buds/features", timeout=POLL_TIMEOUT)
    if not isinstance(features, dict) or features.get("google_docs") is not True:
        return None
    tasks = TaskClient(api)
    status = tasks.google_status(workspace)
    if not status or status.get("connected") is not True:
        return None
    return {
        **status,
        "files_url": tasks.google_picker_url(workspace, "files"),
        "folder_url": tasks.google_picker_url(workspace, "folder"),
    }


class ConnectorsDialog(AppDialog):
    run = DotDialog.run

    def __init__(
        self, window, selected=None, *, on_change=None, embedded_owner=None, initial_provider=None
    ):
        super().__init__(embedded_owner or window)
        self.embedded_owner = embedded_owner
        self.initial_provider = initial_provider
        if embedded_owner is not None:
            self.setWindowFlags(Qt.WindowType.Widget)
        self.window, self.workspace = window, window.workspace_id
        self.user = str(window.current_user().id)
        self.job, self.pending = None, False
        self.rows, self.providers = [], []
        self.selected, self.selected_provider, self.on_change = selected, None, on_change
        self.role_target = None
        self.cards, self.card_frames, self.grid_layouts = [], [], []
        self.card_states, self.switches, self.sections = {}, {}, []
        # None until the service lists workspace connections (older services never do).
        self.workspace_items, self.guest, self.pending_switch = None, False, None
        self.oauth_state, self.oauth_deadline = "", 0
        self.oauth_attempt = None
        # Google's add-files actions: read off the GUI thread, never shown on a failure.
        self.google, self.google_box, self.google_calls = None, None, []
        self.google_latest = None
        self.oauth_timer = QTimer(self)
        self.oauth_timer.setInterval(3000)
        self.oauth_timer.timeout.connect(self.poll_oauth)
        self.setObjectName("EmbeddedConnectors" if embedded_owner else "Connectors")
        self.setWindowTitle("Aedrova · Connectors")
        self.setMinimumSize(0 if embedded_owner else 760, 0 if embedded_owner else 620)
        if embedded_owner is None:
            self.resize(1120, 820)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        rail = QFrame(self)
        rail.setObjectName("ConnectorRail")
        rail.setFixedWidth(180)
        navigation = QVBoxLayout(rail)
        navigation.setContentsMargins(18, 28, 18, 24)
        back = icon_button("back", "Back to app")
        back.clicked.connect(self.accept)
        navigation.addWidget(back)
        navigation.addSpacing(22)
        navigation.addWidget(label("Workspace", "muted"))
        navigation.addWidget(label("Connectors", "subheading"))
        navigation.addWidget(label("Your tools.\nYour Buds.", "muted", wrap=True))
        navigation.addStretch()
        navigation.addWidget(label("Shared tools\nPer-Bud switches", "muted", wrap=True))
        root.addWidget(rail)
        rail.setVisible(embedded_owner is None)
        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0) if embedded_owner else main.setContentsMargins(
            30, 28, 30, 24
        )
        main.setSpacing(12 if embedded_owner else 18)
        root.addLayout(main, 1)
        header = QHBoxLayout()
        header.addWidget(label("Connectors", "heading"))
        header.addStretch()
        refresh = icon_button("refresh", "Refresh connectors")
        refresh.clicked.connect(self.refresh)
        header.addWidget(refresh)
        main.addLayout(header)
        controls = QHBoxLayout()
        self.bud = ChoiceBox(self)
        self.bud.setAccessibleName("Bud to connect")
        self.bud.currentIndexChanged.connect(self.bud_changed)
        self.filter = ChoiceBox(self)
        self.filter.addItem("All tools", "all")
        for key, (name, _, _) in ROLES.items():
            self.filter.addItem(name + " tools", key)
        self.filter.currentIndexChanged.connect(self.rebuild_gallery)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText("Find a connector…")
        self.search.setAccessibleName("Search connectors")
        self.search.textChanged.connect(self.rebuild_gallery)
        controls.addWidget(self.bud, 1)
        controls.addWidget(self.filter)
        controls.addWidget(self.search, 1)
        main.addLayout(controls)
        self.bud.setVisible(embedded_owner is None)
        self.pages = QStackedWidget(self)
        from aedrova.desktop.spinner import CenteredSpinner

        self.loading_overlay = CenteredSpinner(self.pages)
        self.loading_spinner = self.loading_overlay.spinner
        self.pages.currentChanged.connect(
            lambda index: (
                self.filter.setVisible(index == 0),
                self.search.setVisible(index == 0),
                self.bud.setVisible(index == 0 and embedded_owner is None),
                refresh.setVisible(index == 0),
            )
        )
        main.addWidget(self.pages, 1)
        self.gallery = QScrollArea(self)
        self.gallery.setWidgetResizable(True)
        self.gallery.setFrameShape(QFrame.Shape.NoFrame)
        self.gallery.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pages.addWidget(self.gallery)
        detail = QWidget(self)
        detail.setObjectName("ConnectorPage")
        form = QVBoxLayout(detail)
        form.setContentsMargins(0, 4, 0, 4)
        form.setSpacing(14)
        back_tools = icon_button("back", "All connectors")
        back_tools.clicked.connect(self.back_to_gallery)
        form.addWidget(back_tools, alignment=Qt.AlignmentFlag.AlignLeft)
        self.detail_heading = label("", "heading")
        detail_identity = QHBoxLayout()
        self.detail_icon = label("")
        self.detail_icon.setFixedSize(48, 48)
        detail_identity.addWidget(self.detail_icon)
        detail_identity.addWidget(self.detail_heading, 1)
        self.detail_copy = label("", "muted", wrap=True)
        self.detail_copy.setTextFormat(Qt.TextFormat.PlainText)
        form.addSpacing(12)
        form.addLayout(detail_identity)
        form.addWidget(self.detail_copy)
        self.access_note = label(ACCESS_NOTE, "muted", wrap=True)
        form.addWidget(self.access_note)

        self.legacy_setup = QWidget(self)
        self.legacy_setup.hide()
        legacy = QVBoxLayout(self.legacy_setup)
        self.resource_label = label("Resource link or ID", "muted")
        legacy.addWidget(self.resource_label)
        self.resource = QLineEdit(self)
        self.resource.setMaxLength(2048)
        self.resource.setAccessibleName("Connector resource")
        legacy.addWidget(self.resource)
        self.resource_help = label("", "muted", wrap=True)
        self.resource_help.setTextFormat(Qt.TextFormat.PlainText)
        self.resource_help.setAccessibleName("Where to find the resource ID")
        legacy.addWidget(self.resource_help)
        self.oauth = button("Connect your account", role="primary")
        self.oauth.setMinimumSize(220, 44)
        self.oauth.clicked.connect(self.connection_action)
        form.addWidget(self.oauth, alignment=Qt.AlignmentFlag.AlignLeft)
        self.oauth_hint = label("", "muted", wrap=True)
        form.addWidget(self.oauth_hint)
        self.token_panel = QWidget(self)
        token_form = QVBoxLayout(self.token_panel)
        token_form.setContentsMargins(0, 0, 0, 0)
        legacy.addWidget(self.token_panel)
        token_form.addWidget(label("Scoped access token", "muted"))
        self.credential = QLineEdit(self)
        self.credential.setEchoMode(QLineEdit.EchoMode.Password)
        self.credential.setMaxLength(4096)
        self.credential.setAccessibleName("Private provider access token")
        self.credential.setPlaceholderText("Paste securely here")
        token_form.addWidget(self.credential)
        token_form.addWidget(
            label(
                "Your token is encrypted on Aedrova’s service. It is never sent to the AI or "
                "shared with teammates.",
                "muted",
                wrap=True,
            )
        )
        self.existing = QWidget(self)
        self.existing_layout = QVBoxLayout(self.existing)
        self.existing_layout.setContentsMargins(0, 8, 0, 0)
        form.addStretch()
        details = QScrollArea(self)
        details.setWidgetResizable(True)
        details.setFrameShape(QFrame.Shape.NoFrame)
        details.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        details.setWidget(detail)
        self.pages.addWidget(details)
        success = QWidget(self)
        success.setObjectName("ConnectorPage")
        success_layout = QVBoxLayout(success)
        success_layout.setContentsMargins(24, 24, 24, 24)
        success_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        success_layout.setSpacing(12)
        success_layout.addStretch()
        self.success_bud = Character(parent=success, reduced_motion=window.reduced_motion)
        self.success_bud.setFixedSize(160, 160)
        success_layout.addWidget(self.success_bud, alignment=Qt.AlignmentFlag.AlignHCenter)
        success_layout.addSpacing(12)
        check = label("✓", "subheading")
        check.setAccessibleName("Connection verified")
        check.setMinimumHeight(28)
        success_layout.addWidget(check, alignment=Qt.AlignmentFlag.AlignHCenter)
        success_layout.addSpacing(26)
        self.success_heading = label("", "heading")
        self.success_heading.setMinimumHeight(40)
        self.success_copy = label("", "muted", wrap=True)
        self.success_copy.setMinimumHeight(72)
        for item in (self.success_heading, self.success_copy):
            item.setAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setTextFormat(Qt.TextFormat.PlainText)
            success_layout.addWidget(item)
        success_layout.addSpacing(16)
        self.success_permissions = label("Verified access · Read-only", "muted")
        success_layout.addWidget(self.success_permissions, alignment=Qt.AlignmentFlag.AlignHCenter)
        back_connected = button(
            "Connect another tool", role="outline" if embedded_owner else "primary"
        )
        back_connected.setMinimumSize(220, 44)
        back_connected.clicked.connect(lambda: self.pages.setCurrentIndex(0))
        success_layout.addSpacing(24)
        success_layout.addWidget(back_connected, alignment=Qt.AlignmentFlag.AlignHCenter)
        success_layout.addWidget(
            label("Disconnect anytime in your workspace connections.", "muted"),
            alignment=Qt.AlignmentFlag.AlignHCenter,
        )
        success_layout.addStretch()
        self.success_scroll = QScrollArea(self)
        self.success_scroll.setWidgetResizable(True)
        self.success_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.success_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.success_scroll.setWidget(success)
        self.pages.addWidget(self.success_scroll)
        selection = QWidget(self)
        selection.setObjectName("ConnectorPage")
        selection_layout = QVBoxLayout(selection)
        selection_layout.setContentsMargins(28, 28, 28, 28)
        selection_layout.addWidget(label("Choose what your Bud can read", "heading"))
        self.selection_copy = label("", "muted", wrap=True)
        selection_layout.addWidget(self.selection_copy)
        self.resource_picker = ChoiceBox(self)
        self.resource_picker.setAccessibleName("Authorized resources")
        selection_layout.addWidget(self.resource_picker)
        self.selection_link = QLineEdit(self)
        self.selection_link.setPlaceholderText("Paste your Figma file link")
        self.selection_link.setAccessibleName("Authorized Figma file link")
        selection_layout.addWidget(self.selection_link)
        self.selection_submit = button("Connect selected resource", role="primary")
        self.selection_submit.clicked.connect(self.select_oauth_resource)
        selection_layout.addWidget(self.selection_submit)
        self.selection_retry = button("Sign in again")
        self.selection_retry.clicked.connect(self.restart_oauth)
        selection_layout.addWidget(self.selection_retry)
        selection_layout.addStretch()
        self.pages.addWidget(selection)
        management = QWidget(self)
        management.setObjectName("ConnectorPage")
        management_layout = QVBoxLayout(management)
        back_manage = icon_button("back", "Back to connector")
        back_manage.clicked.connect(lambda: self.pages.setCurrentIndex(1))
        management_layout.addWidget(back_manage, alignment=Qt.AlignmentFlag.AlignLeft)
        management_layout.addWidget(label("Workspace connections", "heading"))
        management_layout.addWidget(
            label(
                "Buds that work with this tool share these connections. The person who "
                "connected one, or a workspace admin, can disconnect it. You can also revoke "
                "Aedrova in the provider’s settings.",
                "muted",
                wrap=True,
            )
        )
        management_layout.addWidget(self.existing)
        management_layout.addStretch()
        management_scroll = QScrollArea(self)
        management_scroll.setWidgetResizable(True)
        management_scroll.setFrameShape(QFrame.Shape.NoFrame)
        management_scroll.setWidget(management)
        self.pages.addWidget(management_scroll)
        self.status = label("Loading connectors…", "muted", wrap=True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        main.addWidget(self.status)
        self.refresh()

    def update_controls(self):
        busy = (
            self.pending
            or self.job is not None
            or bool(
                self.embedded_owner and (self.embedded_owner.pending or self.embedded_owner.job)
            )
        )
        self.loading_overlay.set_active(busy)
        self.status.setVisible(not busy)
        self.bud.setEnabled(not busy)
        # Connections belong to the workspace, so Account → Connectors needs no Bud.
        can_connect = not self.guest and (
            not self.embedded_owner
            or bool(self.bud.currentData())
            or bool(self.embedded_owner.admin())
        )
        self.oauth.setEnabled(
            can_connect
            and not busy
            and bool(
                self.selected_provider
                and (
                    is_browser(self.selected_provider)
                    or self.selected_provider.get("oauth_available")
                    or self.selected_provider.get("managed_available")
                    or self.connected_resources()
                )
            )
        )
        self.resource.setEnabled(not busy)
        self.credential.setEnabled(not busy)
        self.selection_submit.setEnabled(not busy)
        self.selection_retry.setEnabled(not busy)
        self.resource_picker.setEnabled(not busy)
        self.selection_link.setEnabled(not busy)
        for card in self.cards:
            card.setEnabled(not busy and bool(card.property("providerAvailable")) and can_connect)
        for switch in self.switches.values():
            switch.setEnabled(not busy and not self.guest)
        if self.embedded_owner:
            self.embedded_owner.update_controls()

    def set_loading(self, target, active, kind="form"):
        self.loading_overlay.set_active(active)
        self.status.setVisible(not active)

    def back_to_gallery(self):
        self.stop_oauth()
        self.pages.setCurrentIndex(0)

    def connection_action(self):
        if self.oauth_state:
            self.poll_oauth()
        elif self.needs_reconnect() and self.selected_provider.get("oauth_available"):
            self.restart_oauth()
        elif self.connected_resources():
            self.pages.setCurrentIndex(4)
        elif is_browser(self.selected_provider):
            self.connect_browser()
        else:
            self.connect_oauth()

    def connections(self):
        """The workspace's connections when the service lists them, else the Bud's own rows."""
        if self.workspace_items is not None:
            return self.workspace_items
        return self.row().get("connections", [])

    def connected(self, provider_id):
        return any(
            c["provider"] == provider_id and c["status"] == "Connected" for c in self.connections()
        )

    def connected_resources(self):
        return [
            c
            for c in self.connections()
            if self.selected_provider
            and c["provider"] == self.selected_provider["id"]
            and c["status"] == "Connected"
        ]

    def needs_reconnect(self, provider=None):
        """True when a connection reads but needs a fresh sign-in before its Bud can act."""
        provider = provider or self.selected_provider
        return bool(provider) and any(
            c["provider"] == provider["id"] and c.get("actions") == "reconnect"
            for c in self.connections()
        )

    def reconnect(self, provider):
        self.open_provider(provider)
        self.restart_oauth()

    def restart_oauth(self):
        self.stop_oauth()
        self.connect_oauth()

    def refresh(self, *, on_loaded=None):
        selected = self.bud.currentData() or self.selected
        current = self.embedded_owner.current() if self.embedded_owner else None
        target = (current or {}).get("id") if self.embedded_owner else selected

        def fetch(service):
            api = client(service)
            providers = api.request("/api/buds/connectors")["providers"]
            rows = api.request("/api/dots?workspace=" + self.workspace)["items"]
            try:
                items, guest = workspace_connections(api, self.workspace), False
            except ServiceRefused as error:
                if error.status == 404:
                    # Older services have no workspace routes; their rows still list connections.
                    items, guest = None, False
                elif str(error) == GUEST:
                    items, guest = None, True
                else:
                    raise  # a real failure: the dialog reports it and offers Retry
            bud = target
            if not self.embedded_owner and bud not in {r["id"] for r in rows}:
                bud = rows[0]["id"] if rows else None
            off = self.fetch_off(api, bud) if items is not None else None
            return providers, rows, items, guest, (bud, off)

        def loaded(value):
            self.providers, self.rows, self.workspace_items, self.guest, (bud, off) = value
            if off is not None:
                self.remember_off(bud, off)
            DotDialog.sync_connection_rows(self, self.rows)
            if self.selected_provider:
                refreshed = next(
                    (p for p in self.providers if p["id"] == self.selected_provider["id"]), None
                )
                if refreshed:
                    self.selected_provider = refreshed
                    self.auth_details(refreshed)
            self.bud.blockSignals(True)
            self.bud.clear()
            for row in self.rows:
                self.bud.addItem(row["name"], row["id"])
            if self.embedded_owner:
                current = self.embedded_owner.current()
                selected_bud = current["id"] if current else None
                self.bud.setCurrentIndex(self.bud.findData(selected_bud))
                if current:
                    fresh = next((r for r in self.rows if r["id"] == current["id"]), None)
                    if fresh:
                        current.update(fresh)
                self.embedded_owner.update_controls()
            else:
                self.bud.setCurrentIndex(max(0, self.bud.findData(selected)))
            self.bud.blockSignals(False)
            self.apply_role_filter()
            self.rebuild_gallery()
            self.refresh_existing()
            if self.initial_provider:
                provider = next(
                    (p for p in self.providers if p["id"] == self.initial_provider), None
                )
                self.initial_provider = None
                if provider:
                    self.open_provider(provider)
            if self.selected_provider:
                self.auth_details(self.selected_provider)
            self.status.setText(
                GUEST
                if self.guest
                else "Choose a tool to connect."
                if self.rows
                else "Tools are optional. Connect one now, or skip and add it later."
                if self.embedded_owner
                else "Connect a tool for your workspace. Buds that work with it can use it."
            )
            if self.on_change:
                self.on_change()
            if on_loaded:
                on_loaded()

        self.run(fetch, loaded, recovery=True)

    def bud_changed(self):
        self.stop_oauth()
        self.credential.clear()
        self.pages.setCurrentIndex(0)
        self.apply_role_filter()
        self.rebuild_gallery()
        bud = self.bud.currentData()
        if bud and self.workspace_items is not None:

            def loaded(off):
                if off is not None:
                    self.remember_off(bud, off)
                if self.bud.currentData() == bud:
                    self.rebuild_gallery()

            self.run(lambda service: self.fetch_off(client(service), bud), loaded)

    def fetch_off(self, api, bud):
        """The Bud's switched-off tools from the service; None from a service without the route."""
        if not bud:
            return None
        try:
            return bud_tools_off(api, self.workspace, bud)
        except ServiceRefused as error:
            if error.status == 404:
                return None
            raise

    def remember_off(self, bud, off):
        store = self.tools_off(bud)
        store.clear()
        store.update(off)

    def sync_target(self):
        self.stop_oauth()
        if self.embedded_owner:
            current = self.embedded_owner.current()
            self.bud.blockSignals(True)
            self.bud.clear()
            if current:
                self.bud.addItem(current["name"], current["id"])
            self.bud.blockSignals(False)
            self.credential.clear()
            self.pages.setCurrentIndex(0)
            self.apply_role_filter()
            self.rebuild_gallery()

    def row(self):
        if self.embedded_owner:
            return {
                **(self.embedded_owner.current() or {"connections": []}),
                "role": self.embedded_owner.configured_role(),
            }
        return next((r for r in self.rows if r["id"] == self.bud.currentData()), {})

    def apply_role_filter(self):
        row = self.row()
        role = role_for(row.get("role", ""))
        target = (row.get("id"), role)
        if target != self.role_target:
            self.role_target = target
            self.filter.blockSignals(True)
            self.filter.setCurrentIndex(max(0, self.filter.findData(role)))
            self.filter.blockSignals(False)
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)

    def show_confirmation(self, provider, bud_id):
        row = self.row()
        if row.get("id") != bud_id:
            return
        if not self.connected(provider["id"]):
            self.pages.setCurrentIndex(1)
            self.status.setText(
                "Account authorization finished, but verified access is not available yet. "
                "Return to the gallery and refresh before trying again."
            )
            return
        if row:
            self.success_bud.set_config(row)
        self.success_heading.setText(provider["name"] + " is connected.")
        self.success_permissions.setText(
            "Post access · Each publication needs approval"
            if provider["id"] == "buffer"
            else "Opens in your browser · No password stored"
            if is_browser(provider)
            else "Verified access · Read-only"
        )
        self.success_copy.setText(
            "Buds that work with " + provider["name"] + " can use it."
            if not row
            else "Buds that work with "
            + provider["name"]
            + " can use it in your browser while Aedrova is open."
            if is_browser(provider)
            else row["name"]
            + " can now access: "
            + connector_description(provider)
            + "\nMention @"
            + row["name"]
            + " in your conversation."
        )
        if provider["id"] == "buffer":
            self.success_copy.setText(
                "Your Buffer organization is connected. Open Social in your "
                "Marketing Bud to choose channels and review drafts."
            )
        self.pages.setCurrentIndex(2)
        self.status.setText(
            "Added. Your Bud will use it in your browser while Aedrova is open."
            if is_browser(provider)
            else "Connected. Your Bud’s access has been verified."
        )

    def column_count(self):
        if self.width() >= (790 if self.embedded_owner else 1080):
            return 3
        return 2 if self.width() >= 560 else 1

    def tools_off(self, bud=None):
        """Tools this Bud switched off: the service's list when it has one, else what this app
        last set (older services cannot list them, so that lasts one app session)."""
        store = getattr(self.window, "bud_tools_off", None)
        if store is None:
            store = self.window.bud_tools_off = {}
        return store.setdefault((self.workspace, bud or self.bud.currentData()), set())

    def card_state(self, provider_id):
        return self.card_states.get(provider_id)

    def rebuild_gallery(self):
        body = QWidget(self.gallery)
        body.setObjectName("ConnectorGallery")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 4, 8)
        layout.setSpacing(16 if self.embedded_owner else 22)
        banner = QFrame(body)
        banner.setObjectName("ConnectorFeature")
        featured = QVBoxLayout(banner)
        featured.setContentsMargins(20, 12, 20, 12)
        featured.setSpacing(6)
        featured.addWidget(label("Put your tools in the conversation.", "subheading", wrap=True))
        featured.addWidget(
            label(
                "Connect a tool once for the workspace. Every Bud whose work fits it can use it, "
                "and each Bud can switch it off for itself.",
                "muted",
                wrap=True,
            )
        )
        layout.addWidget(banner)
        self.cards, self.card_frames, self.grid_layouts = [], [], []
        self.card_states, self.switches, self.sections = {}, {}, []
        choice = self.filter.currentData()
        bud_role = role_for(self.row().get("role", ""))
        focus = bud_role if choice in (None, "all") else choice
        query = self.search.text().casefold()
        visible = [
            p
            for p in self.providers
            if not query or query in (p["name"] + " " + connector_description(p)).casefold()
        ]
        recommended, also, browser = role_groups(focus, visible)
        if choice == "all":
            # Every browser tool keeps its own group; only those that fit get the switch.
            browser = [p for p in visible if is_browser(p)]
        name = ROLES[focus][0]
        groups = [
            ("Recommended for " + name, recommended),
            ("Also works with " + name, also),
            ("Uses your browser", browser),
        ]
        if choice == "all":
            shown = {p["id"] for _, providers in groups for p in providers}
            groups.append(("More workspace tools", [p for p in visible if p["id"] not in shown]))
        # The switch appears only where this Bud could use the tool at all.
        bud_fits = {p["id"] for group in role_groups(bud_role, self.providers) for p in group}
        columns = self.column_count()
        for title, providers in groups:
            if not providers:
                continue
            self.sections.append((title, [p["id"] for p in providers]))
            heading = label(title, "section")
            heading.setAccessibleName(title)
            layout.addWidget(heading)
            grid = QGridLayout()
            grid.setSpacing(14)
            self.grid_layouts.append(grid)
            for column_index in range(columns):
                grid.setColumnStretch(column_index, 1)
            for index, provider in enumerate(providers):
                card = self.make_card(body, provider, provider["id"] in bud_fits)
                grid.addWidget(card, index // columns, index % columns)
            for index in range(len(providers), -(-len(providers) // columns) * columns):
                # An empty cell keeps the gutter, so cards line up across sections.
                filler = QWidget(body)
                filler.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
                grid.addWidget(filler, index // columns, index % columns)
            layout.addLayout(grid)
        if not self.sections:
            layout.addWidget(label("No matching connectors.", "muted"))
        layout.addStretch(1)  # spare height stays below the cards instead of inside them
        old = self.gallery.takeWidget()
        self.gallery.setWidget(body)
        if old:
            old.deleteLater()
        self.update_controls()

    def make_card(self, parent, provider, fits_bud):
        from aedrova.desktop.bud_monitor_dialog import Switch

        key = provider["id"]
        card = QFrame(parent)
        card.setObjectName("ConnectorCard")
        card.setProperty("provider", key)
        # Equal columns in every section, whatever each tool's name and copy.
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        column = QVBoxLayout(card)
        column.setContentsMargins(16, 14, 16, 14)
        column.setSpacing(8)
        heading = QHBoxLayout()
        heading.setSpacing(10)
        glyph = label(GLYPHS.get(key, ""), "subheading")
        glyph.setObjectName("ConnectorGlyph")
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        glyph.setFixedSize(36, 36)
        mark = connector_pixmap(key, name=provider["name"])
        if not mark.isNull():
            glyph.setPixmap(mark)
        glyph.setAccessibleName(provider["name"] + " app icon")
        heading.addWidget(glyph)
        heading.addWidget(label(provider["name"], "subheading", wrap=True), 1)
        column.addLayout(heading)
        copy = label(connector_description(provider), "muted", wrap=True)
        copy.setMinimumHeight(42)
        column.addWidget(copy)
        connected = self.connected(key)
        browser = is_browser(provider)
        login_ready = browser or bool(
            provider.get("oauth_available") or provider.get("managed_available")
        )
        reconnect = connected and login_ready and self.needs_reconnect(provider)
        state = (
            "Reconnect to allow actions"
            if reconnect
            else CONNECTED
            if connected
            else "Unavailable right now"
            if not login_ready
            else "Available"
        )
        self.card_states[key] = state
        column.addWidget(label(state, "badge" if connected else "muted", wrap=True))
        bud = self.bud.currentData()
        # Older services can't say which tools a Bud switched off, so they get no switch.
        if connected and fits_bud and bud and self.workspace_items is not None:
            switch = Switch("Use with this Bud", card)
            switch.setAccessibleName("Use " + provider["name"] + " with this Bud")
            switch.setChecked(key not in self.tools_off(bud))
            switch.clicked.connect(lambda checked, k=key: self.set_tool_off(k, not checked))
            column.addWidget(switch)
            self.switches[key] = switch
        action_text = (
            "Reconnect"
            if reconnect
            else "Manage"
            if connected
            else "Add"
            if browser
            else "Connect"
            if login_ready
            else "View setup"
        )
        action = button(action_text)
        action.setProperty("provider", key)
        action.setProperty("providerAvailable", provider.get("available", False) or connected)
        action.setAccessibleName(action_text + " " + provider["name"])
        action.clicked.connect(
            lambda checked=False, p=provider, again=reconnect: (
                self.reconnect(p) if again else self.open_provider(p)
            )
        )
        column.addStretch()
        column.addWidget(action, alignment=Qt.AlignmentFlag.AlignLeft)
        self.cards.append(action)
        self.card_frames.append(card)
        return card

    def set_tool_off(self, provider_id, off):
        """The per-Bud off switch: the workspace connection stays for every other Bud."""
        bud = self.bud.currentData()
        if not bud:
            return
        self.pending_switch = provider_id
        finished = []

        def switched(_value):
            finished.append(True)
            self.pending_switch = None
            (self.tools_off(bud).add if off else self.tools_off(bud).discard)(provider_id)
            self.status.setText(
                "Switched off for this Bud. Other Buds still use it."
                if off
                else "Switched back on for this Bud."
            )

        self.run(
            lambda service: switch_bud_tool(client(service), self.workspace, bud, provider_id, off),
            switched,
        )
        if not finished and not (self.pending or self.job):
            # The dialog declined the request (busy, or the account or workspace changed).
            self.pending_switch = None
            self.rebuild_gallery()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "providers") and hasattr(self, "gallery"):
            columns = self.column_count()
            if getattr(self, "columns", None) != columns:
                self.columns = columns
                self.rebuild_gallery()

    def open_provider(self, provider):
        self.stop_oauth()
        self.status.clear()
        self.selected_provider = provider
        self.detail_heading.setText(provider["name"])
        self.detail_icon.setPixmap(connector_pixmap(provider["id"], 40, name=provider["name"]))
        self.detail_icon.setAccessibleName(provider["name"] + " app icon")
        self.auth_details(provider)
        self.resource.setText(
            self.row().get("resource", "") if self.row().get("provider") == provider["id"] else ""
        )
        self.resource.setPlaceholderText("Paste a resource link or " + provider["resource_hint"])
        automatic = bool(provider.get("oauth_available"))
        link_help = {
            "github": "Paste your repository’s GitHub link. We’ll select that repository.",
            "figma": "Paste your Figma file link. We’ll extract the file key for you.",
            "notion": "Paste the shared Notion page link. We’ll extract its page ID.",
            "supabase": "Paste your Supabase dashboard project link. We’ll select that project.",
        }
        self.resource_help.setText(
            "Sign in first. Choose what your Bud can read when you return."
            if automatic
            else link_help.get(provider["id"], RESOURCE_HELP.get(provider["id"], ""))
        )
        self.credential.clear()
        self.refresh_existing()
        self.pages.setCurrentIndex(1)
        self.oauth.setFocus()

    def auth_details(self, provider):
        managed = bool(provider.get("managed_available"))
        connected = bool(self.connected_resources())
        consent = provider.get("consent", "")
        if is_browser(provider):
            # No sign-in and no credential: the person signs in to the tool in their browser.
            self.access_note.setText(consent)
            self.access_note.setVisible(bool(consent))
            self.oauth.setText("Manage access" if connected else "Add to workspace")
            self.detail_copy.setText(connector_description(provider))
            self.oauth.setVisible(True)
            self.oauth_hint.clear()
            self.oauth_hint.setVisible(False)
            self.update_controls()
            return
        self.access_note.setText((consent + " " if consent else "") + ACCESS_NOTE)
        self.access_note.setVisible(True)
        self.oauth.setText(
            "Check connection"
            if self.oauth_state
            else "Reconnect"
            if self.needs_reconnect(provider) and provider.get("oauth_available")
            else "Manage access"
            if connected
            else "Enable web search"
            if managed
            else "Connect your account"
        )
        self.detail_copy.setText(
            "Search the web through Aedrova. No extra account or API key is needed. "
            "Daily usage limits apply."
            if managed
            else provider.get("permissions", provider["description"])
            if provider.get("oauth_available") or connected
            else f"{provider['name']} sign-in is not configured on this Aedrova service yet. "
            "Your Bud can be saved while setup is completed."
        )
        self.oauth.setVisible(True)
        self.oauth_hint.setVisible(True)
        self.oauth_hint.setText(
            "Finish signing in through your browser. Your Bud will update here."
            if self.oauth_state
            else "Sign in to Buffer, then choose channels in Social. Each post needs approval."
            if provider["id"] == "buffer" and provider.get("oauth_available")
            else "Choose a research topic for your Bud. No codes or keys to copy."
            if managed
            else "Sign in and approve read-only access. Finish here without copying codes or IDs."
            if provider.get("oauth_available")
            else "Connected for the workspace. Manage the resources your Buds share."
            if connected
            else "Account sign-in is not available yet. Aedrova must finish this provider’s setup."
        )
        self.update_controls()

    def refresh_existing(self):
        while self.existing_layout.count():
            widget = self.existing_layout.takeAt(0).widget()
            if widget:
                widget.hide()
                widget.setParent(None)  # so a lookup right after this never finds it
                widget.deleteLater()
        if not self.selected_provider:
            return
        for connection in self.connections():
            if connection["provider"] != self.selected_provider["id"]:
                continue
            row = QHBoxLayout()
            state = (
                "Reconnect to allow actions"
                if connection.get("actions") == "reconnect"
                else connection["status"]
            )
            if not connection.get("can_disconnect", True):
                state += " · Added by a teammate. They or an admin can disconnect it."
            copy = label(connection["resource"] + " · " + state, "muted", wrap=True)
            copy.setTextFormat(Qt.TextFormat.PlainText)
            row.addWidget(copy, 1)
            # Only the person who connected it or a workspace admin may disconnect it.
            if connection.get("can_disconnect", self.workspace_items is None and not self.guest):
                disconnect = button("Disconnect")
                disconnect.setAccessibleName("Disconnect " + connection["resource"])
                disconnect.clicked.connect(
                    lambda checked=False, c=connection: self.disconnect_tool(c)
                )
                row.addWidget(disconnect)
            wrapper = QWidget(self.existing)
            wrapper.setLayout(row)
            self.existing_layout.addWidget(wrapper)
            if connection["provider"] == "google" and connection["status"] == "Connected":
                self.google_box = QWidget(self.existing)
                self.existing_layout.addWidget(self.google_box)
                self.show_google()
                self.load_google()

    def load_google(self):
        """Ask the website, off the GUI thread, what this person may do with Google files."""
        from aedrova.desktop.bud_task_view import Call

        service, workspace = self.window.account_dialog.service, self.workspace
        call = Call(lambda: google_state(client(service), workspace))
        self.google_calls.append(call)
        self.google_latest = call

        def loaded(result):
            if call in self.google_calls:
                self.google_calls.remove(call)
            if not isValid(self) or self.google_latest is not call:
                return  # closed, or a newer request answers instead
            self.google = result.get("value")  # any failure keeps the row as it is
            self.show_google()

        call.signals.result.connect(loaded)
        QThreadPool.globalInstance().start(call)

    def google_owner(self):
        """The member who connected Google, by name, or by Google email when not listed."""
        state = self.google
        user = str(state.get("connector_user") or "")
        name = next(
            (
                entry.get("display_name") or ""
                for entry in self.window.account_dialog.snapshot.get("directory", [])
                if entry.get("workspace_id") == self.workspace and str(entry.get("user_id")) == user
            ),
            "",
        )
        return name.strip() or str(state.get("connector_email") or "").strip()

    def show_google(self):
        """Fill the Google row's actions from the last answer; nothing at all without one."""
        box = self.google_box
        if box is None or not isValid(box):
            return
        layout = box.layout() or QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        while layout.count():
            old = layout.takeAt(0).widget()
            if old:
                old.hide()
                old.setParent(None)
                old.deleteLater()
        state = self.google
        owner = "" if not state or state.get("can_pick") is True else self.google_owner()
        if not state or (state.get("can_pick") is not True and not owner):
            box.hide()
            return
        if owner:
            ask = label("Ask " + owner + " to add files from Google.", "muted", wrap=True)
            ask.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(ask)
            box.show()
            return
        content = QWidget(box)
        actions = QHBoxLayout(content)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        add = button("Add files from Google")
        add.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(state["files_url"])))
        actions.addWidget(add)
        folder = state.get("folder")
        name = str(folder.get("name") or "").strip() if isinstance(folder, dict) else ""
        if name:
            text = "Bud folder: " + name
            # A long folder name keeps its start and end; the tooltip has all of it.
            shown = QFontMetrics(self.font()).elidedText(text, Qt.TextElideMode.ElideMiddle, 320)
            pick = button(shown, accessible=text)
            if shown != text:
                pick.setToolTip(text)
        else:
            pick = button("Pick a folder for Bud files")
        pick.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(state["folder_url"])))
        actions.addWidget(pick)
        actions.addStretch()
        layout.addWidget(content)
        box.show()

    def stop_oauth(self):
        self.oauth_timer.stop()
        self.oauth_state = ""
        self.oauth_attempt = None
        if self.selected_provider:
            self.auth_details(self.selected_provider)

    def connect_oauth(self):
        if self.pending or self.job:
            return
        if self.oauth_state:
            self.poll_oauth()
            return
        provider = self.selected_provider
        resource = ""
        if not provider or not (
            provider.get("oauth_available") or provider.get("managed_available")
        ):
            self.status.setText("Provider account sign-in needs owner setup first.")
            return
        if self.embedded_owner and self.embedded_owner.has_changes():
            owner = self.embedded_owner
            if not owner.current():
                owner.provider.setCurrentIndex(owner.provider.findData(provider["id"]))

                owner.resource.setText(
                    "selection/pending" if provider["id"] == "github" else "pending"
                )

            def saved(_row):
                self.rows = owner.rows
                self.bud.blockSignals(True)
                self.bud.clear()
                self.bud.addItem(owner.current()["name"], owner.current()["id"])
                self.bud.blockSignals(False)
                self.resource.setText(resource)
                self.connect_oauth()

            owner.save_dot(on_saved=saved)
            return
        if not self.bud.currentData() and (
            self.embedded_owner or provider.get("managed_available")
        ):
            self.status.setText("Choose a Bud first.")
            return
        if provider.get("managed_available"):
            self.pages.setCurrentIndex(3)
            self.resource_picker.setVisible(False)
            self.selection_link.setVisible(True)
            self.selection_link.setPlaceholderText("What should your Bud research?")
            self.selection_copy.setText(
                "Choose a topic. Live research uses your team's AI allowance and daily limits. "
                "No separate search account needed."
            )
            self.selection_submit.setText("Enable web search")
            self.selection_submit.show()
            self.selection_retry.hide()
            return
        self.selection_submit.setText("Connect selected resource")
        self.selection_link.setPlaceholderText("Paste a Figma file link")
        self.stop_oauth()
        attempt = self.oauth_attempt = object()
        target = (provider["id"], self.bud.currentData())
        body = {
            "workspace": self.workspace,
            "dot": self.bud.currentData(),
            "provider": provider["id"],
            "resource": resource,
            "hours": CONNECTION_HOURS,
        }
        if not body["dot"]:
            del body["dot"]  # a workspace connection made from Account → Connectors

        def started(value):
            if (
                self.oauth_attempt is not attempt
                or not self.selected_provider
                or target != (self.selected_provider["id"], self.bud.currentData())
            ):
                return
            state = value.get("state", "")
            origin = connector_origin()
            if (
                not re.fullmatch(r"[A-Za-z0-9_-]{40,100}", state)
                or not origin
                or value.get("url") != origin.rstrip("/") + "/buds/authorize/" + state
            ):
                self.status.setText("The service returned an invalid authorization link.")
                return
            if not QDesktopServices.openUrl(QUrl(value["url"])):
                self.status.setText("Your browser could not open. Try Connect account again.")
                return
            self.oauth_state, self.oauth_deadline = state, time.monotonic() + 600
            self.auth_details(provider)
            self.oauth_timer.start()
            self.status.clear()

        self.run(lambda service: client(service).request("/api/buds/oauth/start", body), started)

    def connect_browser(self):
        """Add a browser tool for the workspace: no sign-in, no password, no token."""
        provider = self.selected_provider
        if self.pending or self.job or not is_browser(provider):
            return
        bud_id = self.bud.currentData()

        def added(_value):
            self.refresh(on_loaded=lambda: self.show_confirmation(dict(provider), bud_id))

        self.run(
            lambda service: connect_browser_tool(client(service), self.workspace, provider["id"]),
            added,
        )

    def request_failed(self):
        if self.pending_switch:
            # The service kept the old setting; show it again.
            self.pending_switch = None
            self.rebuild_gallery()
        if self.oauth_state:
            self.stop_oauth()
            if self.selected_provider:
                self.auth_details(self.selected_provider)

    def poll_oauth(self):
        if not self.oauth_state or self.pending or self.job:
            return
        if time.monotonic() >= self.oauth_deadline or not self.isVisible():
            self.stop_oauth()
            self.status.setText("Authorization expired. Try Connect account again.")
            return
        state = self.oauth_state
        self.oauth_timer.stop()

        def checked(value):
            if state != self.oauth_state:
                return
            if value.get("status") == "connected":
                self.stop_oauth()
                provider, bud_id = dict(self.selected_provider), self.bud.currentData()
                self.refresh(on_loaded=lambda: self.show_confirmation(provider, bud_id))
            elif value.get("status") == "choose_resource":
                self.resource_picker.clear()
                self.resource_picker.addItem("Choose a resource…", "")
                for row in value.get("resources", []):
                    self.resource_picker.addItem(row["name"], row["id"])
                link = bool(value.get("requires_link"))
                self.resource_picker.setVisible(not link)
                self.selection_link.setVisible(link)
                available = link or bool(value.get("resources"))
                self.selection_submit.setVisible(available)
                self.selection_retry.setVisible(not available)
                self.selection_retry.setText("Connect your account")
                if not available:
                    self.resource_picker.hide()
                self.selection_copy.setText(
                    "Paste a Figma file link. Your Bud will only read that file."
                    if link
                    else "Select from your account. Your Bud will only use this resource."
                    if value.get("resources")
                    else "No resources found. Share a page or install Aedrova on a repository, "
                    "then reconnect."
                )
                self.pages.setCurrentIndex(3)
                self.status.setText("Account authorized. Choose a resource to finish.")
            elif value.get("status") == "failed":
                self.stop_oauth()
                self.status.setText("Authorization did not complete. Try Connect account again.")
            else:
                self.status.clear()
                self.oauth_timer.start()

        self.run(
            lambda service: client(service).request(
                "/api/buds/oauth/status?" + urlencode({"state": state})
            ),
            checked,
        )

    def select_oauth_resource(self):
        if self.selected_provider and self.selected_provider.get("managed_available"):
            topic = self.selection_link.text().strip()
            if not 3 <= len(topic) <= 200:
                self.status.setText("Enter a research topic of 3–200 characters.")
                return
            body = {
                "workspace": self.workspace,
                "dot": self.bud.currentData(),
                "topic": topic,
                "hours": CONNECTION_HOURS,
            }
            provider, bud_id = dict(self.selected_provider), self.bud.currentData()
            self.run(
                lambda service: client(service).request("/api/buds/connections/search", body),
                lambda _value: self.refresh(
                    on_loaded=lambda: self.show_confirmation(provider, bud_id)
                ),
            )
            return
        if not self.oauth_state or not self.selected_provider:
            return
        if time.monotonic() >= self.oauth_deadline:
            self.stop_oauth()
            self.status.setText("Authorization expired. Connect account again.")
            return
        try:
            resource = (
                normalize_resource("figma", self.selection_link.text())
                if self.selection_link.isVisible()
                else self.resource_picker.currentData()
            )
        except ValueError as error:
            self.status.setText(str(error))
            return
        if not resource:
            self.status.setText("Choose what your Bud may read.")
            return
        body = {"state": self.oauth_state, "resource": resource}

        def connected(_value):
            self.stop_oauth()
            provider, bud_id = dict(self.selected_provider), self.bud.currentData()
            self.refresh(on_loaded=lambda: self.show_confirmation(provider, bud_id))

        self.run(lambda service: client(service).request("/api/buds/oauth/select", body), connected)

    def connect_tool(self):
        if not self.selected_provider or (not self.bud.currentData() and not self.embedded_owner):
            self.status.setText("Choose a Bud and a tool first.")
            return
        try:
            resource = normalize_resource(self.selected_provider["id"], self.resource.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        credential = self.credential.text().strip()
        if not resource or not credential:
            self.status.setText("Add the resource and access token first.")
            return
        if self.embedded_owner and self.embedded_owner.has_changes():
            owner = self.embedded_owner
            if not owner.current():
                owner.provider.setCurrentIndex(
                    owner.provider.findData(self.selected_provider["id"])
                )
                owner.resource.setText(resource)

            def saved(_row):
                self.rows = owner.rows
                self.bud.blockSignals(True)
                self.bud.clear()
                self.bud.addItem(owner.current()["name"], owner.current()["id"])
                self.bud.blockSignals(False)
                self.resource.setText(resource)
                self.credential.setText(credential)
                self.connect_tool()

            owner.save_dot(on_saved=saved)
            return
        body = {
            "workspace": self.workspace,
            "dot": self.bud.currentData(),
            "provider": self.selected_provider["id"],
            "resource": resource,
            "credential": credential,
            "hours": CONNECTION_HOURS,
        }
        self.credential.clear()
        self.status.setText("Verifying access to your selected resource…")

        def operation(service):
            try:
                return client(service).request("/api/buds/connections", body, timeout=70)
            except RuntimeError as exc:
                raise ValueError(str(exc).replace(credential, "[redacted]")) from None
            finally:
                body["credential"] = ""

        provider, bud_id = dict(self.selected_provider), self.bud.currentData()

        def connected(_value):
            self.refresh(on_loaded=lambda: self.show_confirmation(provider, bud_id))

        self.run(operation, connected)

    def disconnect_tool(self, connection):
        body = {
            "workspace": self.workspace,
            "dot": self.bud.currentData(),
            "connection": connection["id"],
        }
        workspace = self.workspace_items is not None

        def removed(_value):
            def refreshed():
                self.pages.setCurrentIndex(1)
                self.status.setText(
                    "Access removed from Aedrova. You can also revoke Aedrova "
                    "in the provider’s settings."
                )

            self.refresh(on_loaded=refreshed)

        self.run(
            lambda service: (
                disconnect_workspace_connection(client(service), self.workspace, connection["id"])
                if workspace
                else client(service).request("/api/buds/connections/disconnect", body)
            ),
            removed,
        )

    def done(self, result):
        self.stop_oauth()
        self.credential.clear()
        super().done(result)


def open_connectors(window, selected=None, on_change=None, *, initial_provider=None):
    if not window.current_user():
        window.show_account()
        return
    window.connectors_dialog = ConnectorsDialog(
        window, selected, on_change=on_change, initial_provider=initial_provider
    )
    window.connectors_dialog.show()
