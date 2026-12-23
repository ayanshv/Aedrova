"""Working account and desktop preferences; no placeholder account actions."""

import sys
from urllib.parse import quote

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from aedrova.agents.managed import ManagedClient, ai_access_mode, application_origin
from aedrova.desktop.controls import AppDialog, ChoiceBox, CodingProviderChoice
from aedrova.desktop.design_system import FlowActions
from aedrova.desktop.dialogs import button, label
from aedrova.identity.names import name_problem


class SettingsDialog(AppDialog):
    """One window for personal and workspace settings. `scope` only picks where it opens."""

    def __init__(self, window, *, scope="personal"):
        super().__init__(window)
        self.window = window
        self.scope = scope
        self.setWindowTitle("Aedrova · Settings")
        self.setMinimumSize(860, 600)
        self.resize(1000, 700)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        from aedrova.desktop.workspace_settings import WorkspaceSettingsView

        account = getattr(window, "account_dialog", None)
        user = account.service.user if account and account.service else None
        connected = bool(window.connected and window.connected.active)
        team = bool(user and (connected or scope == "workspace"))
        self.view = WorkspaceSettingsView(
            "Settings",
            "Your preferences, and settings for " + window.workspace.name + "."
            if team
            else "Your preferences, across workspaces.",
        )
        outer.addWidget(self.view, 1)
        if user:
            profile = account.snapshot.get("user_profile", {})
            self.view.set_account(
                profile.get("display_name")
                or (getattr(user, "user_metadata", None) or {}).get("full_name", ""),
                getattr(user, "email", "") or "",
            )

        columns = []
        self.text_size_boxes = []

        def text_size_box():
            """A message text size choice. Every copy stays in step with the saved setting."""
            box = ChoiceBox()
            box.setAccessibleName("Message text size")
            for text, value in (("Small", 0.9), ("Default", 1.0), ("Large", 1.15), ("Larger", 1.3)):
                box.addItem(text, value)
            current = window.settings.value("textScale", 1.0, type=float)
            box.setCurrentIndex(min(range(4), key=lambda i: abs(box.itemData(i) - current)))

            def changed():
                window.settings.setValue("textScale", box.currentData())
                window.apply_message_preferences()
                for other in self.text_size_boxes:
                    if other is not box:
                        other.blockSignals(True)
                        other.setCurrentIndex(box.currentIndex())
                        other.blockSignals(False)

            box.currentIndexChanged.connect(changed)
            self.text_size_boxes.append(box)
            return box

        def section(key, title, detail="", symbol="settings", group="Preferences"):
            if columns:
                columns[-1].addStretch(1)
            column = self.view.add_section(key, title, detail, symbol, group=group)
            columns.append(column)
            return column

        self.user = user
        self.account = account
        if self.user:
            layout = section(
                "profile", "Profile", "Your identity across workspaces.", "people", "Account"
            )
            profile = account.snapshot.get("user_profile", {})
            shown_name = profile.get("display_name") or (
                getattr(self.user, "user_metadata", None) or {}
            ).get("full_name", "")
            from aedrova.desktop.profile import open_profile_editor
            from aedrova.desktop.settings_rows import ValueRow, row_group

            mine_rows = [
                m
                for m in account.snapshot.get("members", [])
                if str(m.get("user_id")) == str(self.user.id)
            ]
            self.name = QLineEdit(shown_name)
            self.name.setPlaceholderText("Your display name")
            self.name.setAccessibleName("Display name")
            self.name.setMaxLength(80)
            self.save = button("Save name", role="outline")
            self.save.clicked.connect(self.save_name)
            name_box = QWidget()
            name_row = QHBoxLayout(name_box)
            name_row.setContentsMargins(0, 0, 0, 0)
            name_row.addWidget(self.name)
            name_row.addWidget(self.save)
            full_profile = button("Edit", role="outline")
            full_profile.setAccessibleName("Edit full profile")
            full_profile.clicked.connect(lambda: open_profile_editor(window))
            count = len(mine_rows)
            layout.addWidget(
                row_group(
                    [
                        ValueRow("Display name", "How teammates see you", name_box),
                        ValueRow(
                            "Sign-in",
                            (getattr(self.user, "email", None) or "Google account")
                            + " · member of "
                            + str(count)
                            + (" workspace" if count == 1 else " workspaces"),
                        ),
                        ValueRow("Full profile", "Photo, username and language", full_profile),
                    ]
                )
            )
            layout.addWidget(
                label(
                    "Email and sign-in security are managed by your Google account.",
                    "muted",
                    wrap=True,
                )
            )
        layout = section(
            "appearance", "Appearance", "Choose a comfortable way to work.", "appearance"
        )
        self.appearance = ChoiceBox()
        self.appearance.setAccessibleName("Appearance")
        for text, value in (("System default", "system"), ("Light", "light"), ("Dark", "dark")):
            self.appearance.addItem(text, value)
        self.appearance.setCurrentIndex(self.appearance.findData(window.theme_mode))
        self.appearance.currentIndexChanged.connect(
            lambda: window.set_theme(self.appearance.currentData())
        )
        from aedrova.desktop.settings_rows import ValueRow, row_group

        text_size = text_size_box()
        self.clock_format = ChoiceBox()
        self.clock_format.setAccessibleName("Time format")
        for text, value in (("System default", "system"), ("12-hour", "12h"), ("24-hour", "24h")):
            self.clock_format.addItem(text, value)
        self.clock_format.setCurrentIndex(
            max(0, self.clock_format.findData(window.settings.value("clockFormat", "system")))
        )

        def change_clock():
            window.settings.setValue("clockFormat", self.clock_format.currentData())
            window.apply_message_preferences()

        self.clock_format.currentIndexChanged.connect(change_clock)
        layout.addWidget(
            row_group(
                [
                    ValueRow(
                        "Theme",
                        "System default follows your Mac or Windows light and dark setting.",
                        self.appearance,
                    ),
                    ValueRow("Message text size", "How large messages read", text_size),
                    ValueRow("Time format", "How times of day read in messages", self.clock_format),
                ]
            )
        )
        layout.addStretch(1)
        layout = section(
            "accessibility",
            "Accessibility",
            "Motion and transparency adapt throughout Aedrova.",
            "permission_auto",
        )
        from aedrova.desktop.settings_rows import ValueRow, row_group

        self.motion = QCheckBox()
        self.motion.setAccessibleName("Reduce motion")
        self.motion.setChecked(window.user_reduced_motion)
        self.motion.toggled.connect(window.reduce_motion_action.setChecked)
        self.transparency = QCheckBox()
        self.transparency.setAccessibleName("Reduce transparency")
        self.transparency.setChecked(window.reduced_transparency)
        self.transparency.toggled.connect(window.reduce_transparency_action.setChecked)
        layout.addWidget(
            row_group(
                [
                    ValueRow("Reduce motion", "Fewer animations throughout the app", self.motion),
                    ValueRow(
                        "Reduce transparency",
                        "Solid surfaces instead of see-through ones",
                        self.transparency,
                    ),
                    ValueRow("Message text size", "How large messages read", text_size_box()),
                ]
            )
        )
        layout.addWidget(
            label(
                "Buttons, messages and fields are labelled for screen readers such as "
                "VoiceOver and Narrator.",
                "muted",
                wrap=True,
            )
        )
        layout.addStretch(1)
        layout = section(
            "messages", "Messages", "How messages look and how you send them.", "context"
        )
        self.text_size = text_size_box()
        self.send_key = ChoiceBox()
        self.send_key.setAccessibleName("Send messages with")
        self.send_key.addItem("Enter (Shift+Enter adds a line)", False)
        self.send_key.addItem("Ctrl or Cmd+Enter (Enter adds a line)", True)
        self.send_key.setCurrentIndex(
            self.send_key.findData(window.settings.value("sendWithModifier", False, type=bool))
        )

        def change_send_key():
            window.settings.setValue("sendWithModifier", self.send_key.currentData())
            window.apply_message_preferences()

        self.send_key.currentIndexChanged.connect(change_send_key)
        from aedrova.desktop.settings_rows import ValueRow, row_group

        layout.addWidget(
            row_group(
                [
                    ValueRow("Message text size", "How large messages read", self.text_size),
                    ValueRow("Send messages with", "The key that sends a message", self.send_key),
                ]
            )
        )
        layout.addStretch(1)
        layout = section(
            "notifications",
            "Notifications",
            "Choose what Aedrova tells you about, and how.",
            "bell",
        )
        from aedrova.desktop.notification_settings import build as notification_settings

        self.notification_page = notification_settings(window, layout)
        self.activity_alerts = self.notification_page.enabled
        layout.addStretch(1)
        layout = section(
            "workflow", "Editor", "Your preferred app for opening project files.", "folder"
        )
        self.editor = ChoiceBox()
        self.editor.setAccessibleName("Preferred editor")
        editors = (
            ("Visual Studio Code", "Cursor", "File Explorer")
            if sys.platform == "win32"
            else ("Visual Studio Code", "Cursor", "Xcode", "Finder")
        )
        for name in editors:
            self.editor.addItem(name)
        self.editor.setCurrentText(window.settings.value("editor", "Visual Studio Code"))
        self.editor.currentTextChanged.connect(
            lambda value: window.settings.setValue("editor", value)
        )
        from aedrova.desktop.settings_rows import ValueRow, row_group

        layout.addWidget(
            row_group(
                [
                    ValueRow(
                        "Open project files with",
                        "Used whenever Aedrova opens a file or folder from a project, a build "
                        "or an agent’s work.",
                        self.editor,
                    )
                ]
            )
        )
        layout.addStretch(1)
        layout = section(
            "language",
            "Language & translation",
            "Read and write in your preferred language.",
            "context",
        )
        from aedrova.desktop.localization import show_language_settings
        from aedrova.desktop.settings_rows import ValueRow, row_group

        languages = button("Manage", role="outline")
        languages.setAccessibleName("Manage languages")
        languages.clicked.connect(lambda: show_language_settings(window))
        layout.addWidget(
            row_group([ValueRow("Languages", "Reading, writing and translation", languages)])
        )
        layout.addStretch(1)
        if self.user:
            layout = section(
                "privacy",
                "Privacy & data",
                "Review what reaches AI, export information or request deletion.",
                "permission_ask",
                "Privacy",
            )
            from aedrova.desktop.settings_rows import ValueRow, row_group

            privacy = button("Review", role="outline")
            privacy.setAccessibleName("Review Aedrova data and AI privacy controls")
            privacy.clicked.connect(
                lambda: QDesktopServices.openUrl(QUrl("https://aedrova.com/data-controls"))
            )
            self.share_typing = QCheckBox()
            self.share_typing.setAccessibleName("Let teammates see when I’m typing")
            self.share_typing.setChecked(window.settings.value("shareTyping", True, type=bool))
            self.share_typing.toggled.connect(
                lambda checked: window.settings.setValue("shareTyping", checked)
            )
            layout.addWidget(
                row_group(
                    [
                        ValueRow(
                            "Data controls", "Review what reaches AI, export or delete", privacy
                        ),
                        ValueRow(
                            "Typing indicator",
                            "Let teammates see when I’m typing",
                            self.share_typing,
                        ),
                    ]
                )
            )
        if team:
            self.build_workspace_sections(section)
            from aedrova.desktop.bud_connectors import open_connectors

            layout = section(
                "integrations",
                "Integrations",
                "Connections remain scoped to each Bud and its authorized tools.",
                "link",
                "Connected tools",
            )
            connectors = button("Manage connectors…", role="outline")
            connectors.clicked.connect(lambda: open_connectors(window))
            from aedrova.desktop.settings_rows import ValueRow, row_group

            layout.addWidget(
                row_group([ValueRow("Connectors", "Tools each Bud may use", connectors)])
            )
        self.billing_origin = application_origin()
        if team:
            layout = section(
                "billing",
                "Billing & credits",
                "Manage your subscription and see available AI capacity.",
                "activity",
                "Plan & governance",
            )
            if ai_access_mode() == "local":
                layout.addWidget(
                    label(
                        "AI builds use your own provider login on this Mac.",
                        "muted",
                        wrap=True,
                    )
                )
            self.billing_status = label(
                "Checking your workspace’s plan…"
                if self.billing_origin
                else (
                    "Included AI isn’t available in this build. Builds use your own "
                    "provider access."
                ),
                "muted",
                wrap=True,
            )
            layout.addWidget(self.billing_status)
            if self.billing_origin:
                row = QHBoxLayout()
                manage = button("Plan & billing", role="outline")
                manage.clicked.connect(
                    lambda: QDesktopServices.openUrl(
                        QUrl(
                            self.billing_origin
                            + "/account?workspace="
                            + quote(window.workspace_id, safe="")
                        )
                    )
                )
                refresh = button("Refresh usage", role="outline")
                refresh.clicked.connect(self.load_balance)
                row.addWidget(manage)
                row.addWidget(refresh)
                layout.addLayout(row)
                self.activate_ai = button("Activate included AI", role="primary")
                self.activate_ai.setToolTip(
                    "Activate available free access. No card or subscription."
                )
                self.activate_ai.clicked.connect(self.activate_included_ai)
                self.activate_ai.hide()
                layout.addWidget(self.activate_ai)
                if scope == "workspace":
                    self.load_balance()
                else:  # ask the server only when billing is actually looked at
                    self.balance_asked = False
                    self.view.buttons["billing"].toggled.connect(self.balance_when_shown)
        layout = section(
            "support", "Help & support", "Get help from the Aedrova team.", "smile", "Support"
        )
        from aedrova.desktop.settings_rows import ValueRow, row_group

        guide = button("Show", role="outline")
        guide.setAccessibleName("Show the workspace guide")
        guide.clicked.connect(self.replay_guide)
        support_rows = [ValueRow("Workspace guide", "Replay the first-run tour", guide)]
        for caption, url in (
            ("Help center", "https://aedrova.com/support"),
            ("Contact support", "mailto:contact@aedrova.com"),
            ("Privacy policy", "https://aedrova.com/privacy"),
            ("Terms of service", "https://aedrova.com/terms"),
        ):
            action = button("Open", role="outline")
            action.setAccessibleName(caption)
            action.clicked.connect(
                lambda checked=False, target=url: QDesktopServices.openUrl(QUrl(target))
            )
            support_rows.append(ValueRow(caption, "", action))
        layout.addWidget(row_group(support_rows))
        layout.addStretch(1)
        from aedrova import __version__

        layout = section("about", "About Aedrova", "Your team, plus Agents", "spaces", "Support")
        from aedrova.desktop.settings_rows import ValueRow, row_group

        website = button("Visit", role="outline")
        website.setAccessibleName("Visit aedrova.com")
        website.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://aedrova.com")))
        layout.addWidget(
            row_group(
                [
                    ValueRow("Version", __version__),
                    ValueRow("Website", "aedrova.com", website),
                ]
            )
        )
        layout.addStretch(1)
        if team and scope == "workspace":
            self.view.show_section("overview")
        else:
            self.view.show_section("profile" if self.user else "appearance")
        if columns:
            columns[-1].addStretch(1)
        self.status = label(
            "Preferences save automatically on this device."
            + (" Workspace access and limits are enforced by the server." if team else ""),
            "muted",
            wrap=True,
        )
        self.status.setContentsMargins(24, 8, 24, 0)
        outer.addWidget(self.status)
        footer = QWidget()
        footer.setObjectName("SettingsFooter")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(24, 10, 24, 12)
        actions = FlowActions()
        footer_layout.addLayout(actions)
        outer.addWidget(footer)
        if self.user:
            signout = button("Log out", role="outline")
            signout.clicked.connect(window.log_out)
            actions.addWidget(signout)
            account.session_closed.connect(self.clear_account)
        done = button("Done", role="primary")
        done.clicked.connect(self.accept)
        actions.addWidget(done)

    def replay_guide(self):
        self.accept()  # the guide points at the workspace, so settings has to be out of the way
        self.window.replay_tour()

    def build_workspace_sections(self, section):
        """Team controls that were previously only reachable from the account window."""
        window, account, user = self.window, self.account, self.user
        workspace = str(window.workspace_id)
        snapshot = account.snapshot if account else {}
        members = [
            m for m in snapshot.get("members", []) if str(m.get("workspace_id")) == workspace
        ]
        mine = next((m for m in members if str(m.get("user_id")) == str(user.id)), {})
        self.is_admin = mine.get("role") in ("owner", "admin")
        connected = bool(window.connected and window.connected.active)

        layout = section(
            "overview", "Overview", "Who and what this workspace is.", "spaces", "Workspace"
        )
        from aedrova.desktop.settings_rows import ValueRow, row_group

        everything = button("Channels, invitations and access…", role="outline")
        everything.clicked.connect(self.workspace_settings)
        layout.addWidget(
            row_group(
                [
                    ValueRow("Workspace", window.workspace.name),
                    ValueRow("Your role", (mine.get("role") or "member").title()),
                    ValueRow("Members", str(len(members))),
                    ValueRow("Access", "Manage the workspace", everything),
                ]
            )
        )
        layout.addStretch(1)

        layout = section(
            "members", "Members & invites", "Add people and manage their access.", "people"
        )
        self.invite_button = button("Invite teammates…", role="primary")
        self.invite_button.setEnabled(self.is_admin and connected)
        self.invite_button.clicked.connect(self.open_invites)
        from aedrova.desktop.settings_rows import ValueRow, row_group

        manage = button("Manage", role="outline")
        manage.setAccessibleName("Manage members and roles")
        manage.clicked.connect(self.workspace_settings)
        layout.addWidget(
            row_group(
                [
                    ValueRow(
                        "Invite teammates", "Send a join code or invitation", self.invite_button
                    ),
                    ValueRow("Members and roles", "Change who can do what", manage),
                ]
            )
        )
        if not self.is_admin:
            layout.addWidget(label("Only owners and admins can invite people.", "muted", wrap=True))
        layout.addStretch(1)

        layout = section(
            "agent",
            "Aedrova agent",
            "The name and coding agent your team talks to in this workspace.",
            "work",
        )
        preference = next(
            (
                p
                for p in snapshot.get("agent_preferences", [])
                if str(p.get("workspace_id")) == workspace
            ),
            {},
        )
        self.agent_name = QLineEdit(preference.get("nickname", ""))
        self.agent_name.setMaxLength(32)
        self.agent_name.setAccessibleName("Agent nickname")
        self.agent_provider = CodingProviderChoice()
        self.agent_provider.setAccessibleName("Aedrova agent")
        index = self.agent_provider.findData(preference.get("provider", "auto"))
        self.agent_provider.setCurrentIndex(
            index if index >= 0 else self.agent_provider.findData("auto")
        )
        from aedrova.desktop.settings_rows import ValueRow, row_group

        self.save_agent = button("Save agent", role="primary")
        self.save_agent.setEnabled(self.is_admin and connected)
        self.save_agent.clicked.connect(self.save_agent_preferences)
        layout.addWidget(
            row_group(
                [
                    ValueRow("Agent name", "What your team calls it", self.agent_name),
                    ValueRow("Agent", "The coding agent behind it", self.agent_provider),
                    ValueRow(
                        "Save changes", "Applies to everyone in this workspace", self.save_agent
                    ),
                ]
            )
        )
        if not self.is_admin:
            layout.addWidget(
                label("Only owners and admins can change the agent.", "muted", wrap=True)
            )
        layout.addStretch(1)

        layout = section(
            "history",
            "Imported history",
            "Bring earlier conversations into this workspace.",
            "context",
        )
        slack = button("Import from Slack…", role="outline")
        slack.setEnabled(self.is_admin and connected)
        slack.clicked.connect(self.open_history)
        from aedrova.desktop.settings_rows import ValueRow, row_group

        layout.addWidget(row_group([ValueRow("Slack", "Import channels and messages", slack)]))
        layout.addStretch(1)

    def open_invites(self):
        from aedrova.desktop.team_invite import open_workspace_join_code

        if open_workspace_join_code(self.window, self.window.workspace_id):
            self.accept()
        else:
            self.status.setText("Only owners and admins can invite people.")

    def open_history(self):
        from aedrova.desktop.slack_history import open_slack_history

        window = self.window
        service = self.account.service if self.account else None
        self.accept()
        open_slack_history(window, service, window.workspace_id)

    def save_agent_preferences(self):
        connected = self.window.connected
        if not connected or not connected.active or not self.is_admin:
            return
        workspace = str(self.window.workspace_id)
        values = {
            "p_workspace": workspace,
            "p_nickname": " ".join(self.agent_name.text().split()),
            "p_provider": self.agent_provider.currentData(),
        }
        snapshot = self.account.snapshot
        current = next(
            (
                p["nickname"]
                for p in snapshot.get("agent_preferences", [])
                if p["workspace_id"] == workspace
            ),
            None,
        )
        problem = name_problem(
            snapshot, workspace, values["p_nickname"], kind="agent", previous=current
        )
        if problem:
            self.status.setText(problem)
            return
        self.save_agent.setEnabled(False)
        self.status.setText("Saving the agent…")

        def done(_):
            self.save_agent.setEnabled(True)
            self.status.setText("Agent saved.")
            connected.refresh()

        connected.enqueue(
            ("agent-preferences", workspace),
            lambda: self.account.service.rpc("set_agent_preferences", values),
            done,
        )

    def load_balance(self):
        if not self.user or not self.billing_origin or not self.window.connected:
            return
        workspace, expected = self.window.workspace_id, str(self.user.id)
        self.billing_status.setText("Checking your workspace’s plan…")

        def operation():
            try:
                _, _, access, user = self.account.service.realtime_credentials()
                if user != expected:
                    return {"error": "Your account changed. Sign in again."}
                return ManagedClient(self.billing_origin, access).balance(workspace)
            except Exception:
                return {
                    "error": "Could not load included AI usage. Check your connection and retry."
                }

        def completed(result):
            if (
                not self.user
                or str(self.user.id) != expected
                or self.window.workspace_id != workspace
            ):
                return
            self.activate_ai.hide()
            if result.get("status") == "no_plan":
                authorized = any(
                    row.get("workspace_id") == workspace
                    and row.get("user_id") == expected
                    and row.get("role") in {"owner", "admin"}
                    for row in self.account.snapshot.get("members", [])
                )
                self.activate_ai.setVisible(authorized)
                self.activate_ai.setEnabled(authorized)
            if result.get("error"):
                self.billing_status.setText(result["error"])
            elif result.get("status") == "active":
                names = {
                    "free": "Free",
                    "monthly": "Pro",
                    "annual": "Teams",
                    "pro_monthly": "Pro",
                    "pro_annual": "Pro",
                    "power_monthly": "Teams",
                    "power_annual": "Teams",
                }
                plan = names.get(result["plan"], result["plan"].title())
                weekly, five = result.get("weekly_budget"), result.get("five_hour_budget")
                if type(weekly) is int and weekly > 0:
                    week_left = max(0, min(100, round(100 * (1 - result["weekly_spent"] / weekly))))
                    five_left = 100
                    if type(five) is int and five > 0:
                        used = result.get("five_hour_spent", 0)
                        five_left = max(0, min(100, round(100 * (1 - used / five))))
                    capacity = (
                        f"{week_left}% of this week and {five_left}% of the next 5 hours remain. "
                    )
                else:
                    spent = result.get("monthly_spent", result["spent"])
                    budget = max(1, result.get("monthly_budget", result["allowance"]))
                    left = max(0, min(100, round(100 * (1 - spent / budget))))
                    capacity = f"{left}% monthly AI capacity remaining. "
                holder = "Your" if result.get("personal") else "This workspace’s"
                self.billing_status.setText(
                    f"{holder} {plan} plan · " + capacity + "No automatic overage charges."
                )
            else:
                self.billing_status.setText(
                    "Included AI is not active for this Space. Its owner or admin can activate "
                    "available free access here, without a card or subscription. Plan limits apply."
                )

        if not self.window.connected.enqueue(
            ("managed-balance", expected, workspace), operation, completed
        ):
            self.billing_status.setText("Connection busy. Refresh usage shortly.")

    def balance_when_shown(self, shown):
        if shown and not self.balance_asked:
            self.balance_asked = True
            self.load_balance()

    def activate_included_ai(self):
        if not self.user or not self.window.connected or getattr(self, "activation_pending", False):
            return
        workspace, expected = self.window.workspace_id, str(self.user.id)
        self.activation_pending = True
        self.activate_ai.setEnabled(False)
        self.billing_status.setText("Activating your Space’s included AI…")

        def operation():
            try:
                _, _, access, user = self.account.service.realtime_credentials()
                if user != expected:
                    return {"error": "Your account changed. Sign in again."}
                return ManagedClient(self.billing_origin, access).activate_free(workspace)
            except RuntimeError as error:
                return {"error": str(error)}
            except Exception:
                return {"error": "Could not confirm activation. Refresh usage before retrying."}

        def completed(result):
            self.activation_pending = False
            if (
                not self.user
                or str(self.user.id) != expected
                or self.window.workspace_id != workspace
            ):
                return
            if result.get("error"):
                self.billing_status.setText(result["error"])
                self.activate_ai.setEnabled(True)
            else:
                self.activate_ai.hide()
                self.window.workspace_usage.refresh(workspace)
                self.load_balance()

        if not self.window.connected.enqueue(
            ("activate-included", expected, workspace), operation, completed
        ):
            self.activation_pending = False
            self.activate_ai.setEnabled(True)
            self.billing_status.setText("Connection busy. Retry activation shortly.")

    def workspace_settings(self):
        self.close()
        self.window.show_account("manage")

    def save_name(self):
        value = self.name.text().strip()
        if not value:
            self.status.setText("Enter your display name.")
            return
        connected = self.window.connected
        if not connected or not connected.active:
            return
        self.save.setEnabled(False)
        self.status.setText("Saving your name…")

        def operation():
            try:
                self.account.service.update_profile(value)
                return {"saved": True}
            except Exception:
                return {"error": "Could not save your name. Check your connection and sign-in."}

        def completed(result):
            if not self.user:
                return
            self.save.setEnabled(True)
            self.status.setText(result.get("error", "Your display name is saved."))
            self.window.update_profile_button()

        if not connected.enqueue(("profile-name", str(self.user.id)), operation, completed):
            self.save.setEnabled(True)
            self.status.setText("Connection busy. Try saving again shortly.")

    def clear_account(self):
        self.user = None
        if hasattr(self, "name"):
            self.name.clear()
        self.close()
