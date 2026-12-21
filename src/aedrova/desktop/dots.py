"""Native Dot shelf, provider picker and contextual connection profile."""

import logging
import re
from copy import deepcopy
from datetime import datetime
from uuid import uuid4

from PySide6.QtCore import Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QDesktopServices

from aedrova.desktop.bud_art import original_color
from aedrova.desktop.controls import AppDialog, AppMenu
from aedrova.desktop.dialogs import row_button
from aedrova.desktop.first_time import bud_saved
from aedrova.desktop.projects import Job
from aedrova.desktop.review import confirm_action
from aedrova.desktop.teammate_habitat import TeamSection
from aedrova.dots.client import client
from aedrova.dots.roles import NAMES, ROLES, purpose_from, role_for, stored_role
from aedrova.identity.names import name_problem

BUD_LIMIT = "Your workspace has reached its Bud limit. Remove a Bud or change your plan."


def shelf_rows(rows):
    return [
        {
            **row,
            "paused": False,
            "config": {
                "name": row["name"],
                "color": row["color"],
                "shape": row["shape"],
                **({"portrait": row["portrait"]} if row.get("portrait") else {}),
                "appearance": row.get("appearance", "auto"),
                "role": row.get("role", ""),
            },
        }
        for row in rows
    ]


class DotSection(TeamSection):
    def __init__(self, window):
        super().__init__(window)
        from aedrova.desktop.personal_bud import open_personal

        self.personal_chat = row_button("smile", "My Bud")
        self.personal_chat.clicked.connect(lambda: open_personal(window))
        self.layout().insertWidget(1, self.personal_chat)
        self.legacy = row_button("activity", "Workspace connections and history")
        self.legacy.setCheckable(True)
        self.legacy.toggled.connect(self.habitat.setVisible)
        self.legacy.hide()
        self.layout().addWidget(self.legacy)
        self.personal_scope = None
        self.personal_icon = self.personal_chat.icon()
        self.title.setText("Buds")
        self.personal_chat.hide()
        self.add_menu = AppMenu(self)
        self.personal_action = self.add_menu.addAction(
            "Personal Bud", lambda: open_personal(window)
        )
        self.add_menu.addAction("Workspace Bud", lambda: open_dots(window, new=True))
        self.habitat.hide()
        add = self.add_button
        add.clicked.disconnect()
        add.setAccessibleName("Add a new Bud")
        add.setToolTip("Add a new Bud")
        add.clicked.connect(self.choose_bud)

    def choose_bud(self):
        if self.personal_scope:
            open_dots(self.window, new=True)
            return
        anchor = self.add_button
        self.add_menu.popup(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def show_personal(self, profile, user, workspace):
        from aedrova.desktop.personal_bud import portrait

        self.personal_scope = (user, workspace)
        settings = profile["settings"]
        self.personal_chat.setText(settings["name"])
        self.personal_chat.setAccessibleName("My Bud · " + settings["name"])
        self.personal_chat.setIcon(portrait(settings["character"], settings["color"]))
        self.title.setText("Buds")
        self.personal_chat.show()
        self.legacy.setChecked(False)
        self.legacy.setVisible(bool(self.habitat.marbles))
        self.habitat.hide()

    def mention(self, row):
        from aedrova.desktop.bud_chat import open_bud_chat

        open_bud_chat(self.window, row["id"])

    def sync(self, rows, workspace):
        from aedrova.desktop.bud_dms import populate

        populate(self.window)
        cache = getattr(self.window, "dot_connection_states", {})
        user = str(self.window.current_user().id) if self.window.current_user() else ""
        rows = [{**row, **cache.get((user, row["id"], row["version"]), {})} for row in rows]
        self.title.setText("Buds" + (f" · {len(rows)}" if rows else ""))
        if self.personal_scope != (user, workspace):
            self.personal_scope = None
            self.personal_chat.setText("My Bud")
            self.personal_chat.setAccessibleName("My Bud")
            self.personal_chat.setIcon(self.personal_icon)
            self.legacy.setChecked(False)
            self.legacy.hide()
            self.personal_chat.hide()
            self.habitat.setVisible(bool(rows))
        else:
            self.title.setText("Buds")
            self.personal_chat.show()
            self.legacy.setVisible(bool(rows))
            self.habitat.setVisible(bool(rows) and self.legacy.isChecked())
        display_rows = shelf_rows(rows)
        self.habitat.sync(display_rows, workspace)
        avatars = {row["name"].casefold(): row["config"] for row in display_rows}
        for view in (self.window.messages, self.window.thread_messages):
            if view.bud_avatars != avatars:
                view.bud_avatars = avatars
                view.viewport().update()
        for marble in self.habitat.marbles.values():
            row = marble.widget.row
            marble.widget.setAccessibleName("Open " + row["name"] + " Bud")
            marble.widget.setToolTip(
                row["name"] + " · " + row["provider"].title() + "\nClick for a private conversation"
            )


# Codes our SQL raises with sentences written for people: a plan limit, a role check, a
# name already in use, a value out of range. Postgres raises the same codes for internal
# faults, whose text names tables and functions, so those keep the generic message.
DATABASE_REFUSALS = {"P0001", "42501", "23505", "22023", "23514"}
INTERNAL = re.compile(r"^(permission denied for|relation |function |column |duplicate key)")


def call_bud(operation, service):
    """Run one Bud request on its own service, turning a deliberate refusal into its words."""
    try:
        return operation(service)
    except RuntimeError as error:
        raise ValueError(str(error)) from None
    except Exception as error:
        code, message = getattr(error, "code", None), getattr(error, "message", None)
        if (
            code in DATABASE_REFUSALS
            and isinstance(message, str)
            and message.strip()
            and not INTERNAL.match(message)
        ):
            raise ValueError(message.strip()) from None
        raise
    finally:
        service.close_context()


class DotDialog(AppDialog):
    def __init__(self, window, selected=None, *, required=False, new=False):
        super().__init__(window)
        self.window, self.workspace = window, window.workspace_id
        self.user = str(window.current_user().id)
        self.rows, self.providers, self.job = [], [], None
        # The Bud this dialog just saved, until the list is read back; and whether that save landed.
        self.created_row, self.save_confirmed = None, False
        self.pending = False
        self.capacity = None
        self.required = required
        self.wizard = False  # creating a Bud walks the guided steps; an existing one edits directly
        self.editing = False
        self.programmatic = 0
        from aedrova.desktop.bud_setup import build_setup

        build_setup(self, window)
        self.selected_id = selected
        self.creating = False  # a blank Bud was asked for; refreshing must not pick an old one
        self.preview()
        self.prime_configuration()
        if new and self.admin():
            self.start_new()
        self.refresh()

    def start_new(self):
        """Clear the editor for a Bud that does not exist yet."""
        self.creating = True
        self.new_dot()
        self.show_step(0)

    def prime_configuration(self):
        """Show authorized in-memory config before the connector host responds."""
        self.rows = deepcopy(
            [
                {
                    "status": "Checking…",
                    "last_sync": 0,
                    "tools": {},
                    "permissions": "Connection access is checked before use.",
                    **row,
                }
                for row in self.window.account_dialog.snapshot.get("dots", [])
                if row.get("workspace_id") == self.workspace
            ]
        )
        self.list.blockSignals(True)
        self.programmatic += 1
        for row in self.rows:
            if self.provider.findData(row["provider"]) < 0:
                self.provider.addItem(row["provider"].title(), row["provider"])
            self.list.addItem(row["name"])
        index = next((i for i, row in enumerate(self.rows) if row["id"] == self.selected_id), 0)
        self.list.setCurrentRow(index if self.rows else -1)
        self.list.setVisible(len(self.rows) > 1)
        self.list.blockSignals(False)
        self.programmatic -= 1
        if self.rows:
            self.select(index)
            self.status.setText("Saved configuration · refreshing connection availability…")

    def draft_state(self):
        return (
            self.selected_id,
            self.name.text(),
            self.resource.text(),
            self.color.currentData(),
            self.shape.currentData(),
            self.appearance.currentData(),
            self.configured_role(),
            self.configured_instructions(),
        )

    def set_loading(self, target, active, kind="form"):
        gallery = getattr(self, "embedded_connectors", None)
        if gallery is not None and self.pages.currentIndex() == 5:
            skeleton = getattr(self, "_loading_skeleton", None)
            if skeleton is not None:
                skeleton.hide()
            gallery.set_loading(gallery.pages, active)
            self.status.setVisible(not active)
            return
        super().set_loading(target, active, kind)

    def run(self, operation, completed, *, recovery=False):
        if (
            (self.job or self.pending)
            or self.window.workspace_id != self.workspace
            or not self.window.current_user()
            or str(self.window.current_user().id) != self.user
        ):
            return
        token = object()
        self._bud_request = token
        loading = not recovery and not bool(getattr(self, "oauth_state", None))
        self._read_only_loading = recovery
        timer = QTimer(self)
        timer.setSingleShot(True)
        retry = getattr(self, "_load_retry", None)
        if recovery and retry is None:
            from aedrova.desktop.dialogs import button

            retry = button("Retry loading", role="outline")
            retry.setAccessibleName("Retry loading Bud configuration")
            retry.clicked.connect(lambda: self.refresh())
            layout = self.status.parentWidget().layout()
            layout.insertWidget(layout.indexOf(self.status) + 1, retry)
            self._load_retry = retry
        if retry is not None:
            retry.hide()
        self.pending = True
        self.update_controls()
        if loading:
            self.set_loading(self.pages, True, "gallery" if hasattr(self, "cards") else "form")

        def current():
            return self._bud_request is token

        def release():
            timer.stop()
            self.pending = False
            self._read_only_loading = False
            self.job = None
            if loading:
                self.set_loading(self.pages, False)

        def recover(message):
            if not current():
                return
            self._bud_request = None
            release()
            self.status.setText(message)
            handler = getattr(self, "request_failed", None)
            if handler:
                handler()
            if recovery and retry is not None:
                retry.show()
            self.update_controls()

        def stalled():
            recover(
                "The Bud service is taking longer than expected to wake up. "
                "Retry loading in a moment. Your configuration has not been changed."
            )

        def closed(*_):
            if current():
                self._bud_request = None
                timer.stop()

        self.finished.connect(closed)
        if recovery:
            timer.timeout.connect(stalled)
            timer.start(getattr(self, "_load_timeout_ms", 100000))

        def ready(value):
            if not current():
                if "service" in value:
                    value["service"].close_context()
                return
            if "error" in value:
                recover(value["error"])
                return
            service = value["service"]

            def work():
                return call_bud(operation, service)

            job = Job(work)
            self.job = job

            jobs = getattr(self, "_bud_jobs", None)
            if jobs is None:
                jobs = self._bud_jobs = []
            jobs.append(job)

            def finished(result):
                jobs.remove(job)
                if not current():
                    return
                release()
                if (
                    not self.window.current_user()
                    or str(self.window.current_user().id) != self.user
                    or self.window.workspace_id != self.workspace
                    or self.window.account_dialog.service is not source_service
                ):
                    self.reject()
                    return
                if "error" in result:
                    recover(result["error"])
                    return
                try:
                    completed(result["value"])
                except Exception:
                    logging.getLogger(__name__).exception("Bud configuration could not be shown")
                    recover("Could not display Bud configuration. Retry loading to refresh it.")
                    return
                self.update_controls()

            job.signals.finished.connect(finished)
            QThreadPool.globalInstance().start(job)

        source_service = self.window.account_dialog.service

        def fork():
            try:
                return {"service": source_service.fork_for_context()}
            except Exception:
                return {"error": "Sign in again before managing Buds."}

        accepted = self.window.connected.enqueue(
            ("bud-config", str(uuid4())),
            fork,
            ready,
            priority=True,
        )
        if not accepted:
            recover("Reconnect the workspace before managing Buds.")

    def sync_connection_rows(self, rows):
        cache = getattr(self.window, "dot_connection_states", {})
        for row in rows:
            cache[(self.user, row["id"], row.get("version"))] = {
                "status": row.get("status"),
                "last_sync": row.get("last_sync"),
            }
        self.window.dot_connection_states = cache
        self.window.account_dialog.snapshot["dots"] = [
            r
            for r in self.window.account_dialog.snapshot.get("dots", [])
            if r["workspace_id"] != self.workspace
        ] + rows
        self.window.ai_team_section.sync(rows, self.workspace)
        self.window.composer.dots = rows
        self.window.thread_composer.dots = rows

    def refresh(self):
        resume_step = self.pages.currentIndex() if self.current() else None
        draft_name = self.name.text()
        original_draft = self.draft_state()
        original_step = self.pages.currentIndex()

        def fetch(service):
            api = client(service)
            try:
                # Loaded here, with the Buds, so the onboarding tool list never waits its turn.
                connectors = api.request("/api/buds/connectors")["providers"]
            except Exception:
                connectors = None
            return (
                api.request("/api/dots/providers")["providers"],
                api.request("/api/dots?workspace=" + self.workspace)["items"],
                service.bud_capacity(self.workspace) if hasattr(service, "bud_capacity") else None,
                connectors,
            )

        def loaded(value):
            keep_draft = (
                self.draft_state() != original_draft or self.pages.currentIndex() != original_step
            )
            previous_row = deepcopy(self.current()) if keep_draft else None
            selected_provider = self.provider.currentData()
            selected_step = self.pages.currentIndex()
            self.providers, self.rows = value[:2]
            self.sync_connection_rows(self.rows)
            if previous_row:
                self.rows = [r for r in self.rows if r["id"] != previous_row["id"]]
                self.rows.append(previous_row)
            self.capacity = value[2] if len(value) > 2 else None
            if len(value) > 3 and value[3]:
                self.connectors = list(value[3])
                self.intro.use_connectors(self.connectors)
            self.provider.blockSignals(True)
            self.provider.clear()
            for provider in self.providers:
                self.provider.addItem(
                    provider["name"]
                    + (
                        ""
                        if provider["available"]
                        else " · Unavailable"
                        if provider["id"] == "github"
                        else " · Unavailable"
                    ),
                    provider["id"],
                )
            if keep_draft:
                self.provider.setCurrentIndex(self.provider.findData(selected_provider))
            self.provider.blockSignals(False)
            if not keep_draft:
                self.role_changed()
            self.list.blockSignals(keep_draft)
            self.programmatic += 1
            self.list.clear()
            for row in self.rows:
                self.list.addItem(row["name"] + "  ·  " + row["status"])
            index = next((i for i, r in enumerate(self.rows) if r["id"] == self.selected_id), 0)
            full = bool(self.capacity and self.capacity["remaining"] <= 0)
            blank = self.creating and self.selected_id is None and not full
            if self.rows:
                show = not blank and (not keep_draft or previous_row)
                self.list.setCurrentRow(index if show else -1)
                self.list.setVisible(len(self.rows) > 1)
            else:
                self.list.setVisible(False)

                if (
                    not keep_draft
                    and not getattr(self, "intro_active", False)  # the onboarding owns the draft
                    and self.name.text() == draft_name
                    and self.pages.currentIndex() == 0
                ):
                    self.new_dot()
            self.list.blockSignals(False)
            self.programmatic -= 1
            if keep_draft:
                self.show_step(selected_step)
                self.status.setText("Your draft is kept. Saving will verify the latest Bud access.")
            elif self.after_refresh is not None:
                step, self.after_refresh = self.after_refresh, None
                self.show_step(step)
            elif resume_step is not None and self.rows:
                self.show_step(resume_step)
            if self.creating and self.selected_id is not None and full:
                self.status.setText(BUD_LIMIT)
            self.update_controls()
            callback, self.after_save = getattr(self, "after_save", None), None
            if callback:
                callback(self.current())

        self.run(fetch, loaded, recovery=True)

    def free_name(self):
        """A starting name no Bud or agent here already has, so saving does not fail on it."""
        snapshot = self.window.account_dialog.snapshot
        names = ("Orbit", "Pixel", "Echo", "Scout", "Milo", "Nova", "Juno", "Atlas", "Wren")
        return next(
            (name for name in names if not name_problem(snapshot, self.workspace, name)), ""
        )

    def current(self):
        index = self.list.currentRow()
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def admin(self):
        """Known members follow their role; an unsynced snapshot must not lock the editor.

        The database function still enforces owner/admin access on every save and removal.
        """
        mine = [
            m
            for m in self.window.account_dialog.snapshot.get("members", [])
            if m["workspace_id"] == self.workspace and m["user_id"] == self.user
        ]
        return not mine or any(m["role"] in {"owner", "admin"} for m in mine)

    def pick(self, index):
        """A person chose a Bud from the list: edit it directly, not through the guided steps."""
        if not self.programmatic:
            self.wizard = False
        self.select(index)

    def select(self, index):
        row = self.current()
        if not row:
            return
        self.creating = False
        self.editing = not self.wizard
        if self.editing:
            self.hide_intro()
        self.selected_id = row["id"]
        if self.provider.findData(row["provider"]) < 0:
            # e.g. a Bud first saved without a tool keeps "search"; re-saving must keep it too.
            self.provider.addItem(row["provider"].title(), row["provider"])
        self.provider.setCurrentIndex(self.provider.findData(row["provider"]))
        self.name.setText(row["name"])
        self.resource.setText(row["resource"])
        self.color.setCurrentIndex(self.color.findData(row["color"]))
        self.shape.setCurrentIndex(self.shape.findData(row["shape"]))
        if self.color.findData(row["color"]) < 0:
            self.color.addItem("Custom", row["color"])
        self.color.setCurrentIndex(self.color.findData(row["color"]))
        self.appearance.setCurrentIndex(self.appearance.findData(row.get("appearance", "auto")))
        self.job_role.blockSignals(True)
        self.job_role.setCurrentIndex(self.job_role.findData(role_for(row.get("role", ""))))
        self.job_role.blockSignals(False)
        self.role.setText(purpose_from(row.get("role", "")))
        self.role_changed()
        from aedrova.dots.personality import unpack

        notes, preferences, voice = unpack(row.get("instructions", ""))
        self.instructions.setPlainText(notes)
        for key, control in self.personality_sliders.items():
            control.setValue(preferences[key])
            control.setEnabled(self.admin())
        self.personality_voice.setText(voice)
        self.personality_voice.setEnabled(self.admin())
        self.provider.setEnabled(False)
        self.resource.setEnabled(False)
        for field in (
            self.name,
            self.role,
            self.job_role,
            self.instructions,
            self.color,
            self.shape,
            self.appearance,
            self.save,
            self.remove,
        ):
            field.setEnabled(self.admin())
        self.connect.setEnabled(bool(row["tools"]))
        self.disconnect.setEnabled(bool(row["tools"]))
        updated = (
            datetime.fromtimestamp(row["last_sync"]).strftime("%b %d, %H:%M")
            if row["last_sync"]
            else "Not read yet"
        )
        self.status.setText(row["status"] + " · Last update: " + updated)
        provider_name = next(
            (p["name"] for p in self.providers if p["id"] == row["provider"]), row["provider"]
        )
        self.summary.setText(
            row["name"]
            if row["name"].casefold() == provider_name.casefold()
            else row["name"] + " · " + provider_name
        )
        self.capabilities.setText(row["permissions"] + "\n" + " · ".join(row["tools"].values()))
        self.preview()
        self.show_step(2)
        self.update_controls()

    def reject(self):
        intro = getattr(self, "intro", None)
        if getattr(self, "intro_active", False) and intro is not None and intro.work is not None:
            intro.finish_later()  # the Bud is already added: closing here skips its Work step
            return
        super().reject()

    def finish_later(self):

        self.deferred_setup = True
        self.reject()

    def configured_instructions(self):
        from aedrova.dots.personality import DEFAULTS, pack

        preferences = {key: control.value() for key, control in self.personality_sliders.items()}
        voice = self.personality_voice.text().strip()
        row = self.current()
        original = row.get("instructions", "") if row else ""
        if preferences == DEFAULTS and not voice and "[Aedrova personality v1]" not in original:
            return self.instructions.toPlainText().strip()
        return pack(self.instructions.toPlainText(), preferences, voice)

    def configured_role(self):
        specialty = self.job_role.currentData() or "builder"
        row = self.current()
        old = row.get("role", "") if row else ""

        if row and role_for(old) == specialty and purpose_from(old) == self.role.text().strip():
            return old
        return stored_role(specialty, self.role.text())

    def role_changed(self):
        specialty = self.job_role.currentData() or "builder"
        title, core, additional = ROLES[specialty]
        providers = {p["id"]: p for p in self.providers}

        def description(key):
            if key == "llm":
                return "AI model: uses workspace AI access; provider setup required"
            provider = providers.get(key, {})
            state = (
                "available to connect"
                if provider.get("available")
                else "owner setup required"
                if key == "github"
                else "coming next"
            )
            return NAMES[key] + ": " + state

        self.recommendations.setText(
            title
            + " tools\n"
            + "\n".join(description(key) for key in core)
            + "\n\nAlso useful: "
            + ", ".join(NAMES[key] for key in additional)
            + "\nConnect tools in the gallery. Each account authorizes its own access."
        )
        if not self.current() and self.provider.count():
            suggested = next((key for key in core if self.provider.findData(key) >= 0), None)
            if suggested:
                self.provider.setCurrentIndex(self.provider.findData(suggested))
        self.preview()

    def provider_changed(self):
        provider = next((p for p in self.providers if p["id"] == self.provider.currentData()), None)
        if provider:
            if not self.name.text():
                self.name.setText("Orbit")
            self.capabilities.setText(provider["permissions"])
            self.save.setEnabled(self.admin())
            self.resource.setPlaceholderText(
                "owner/repository"
                if provider["id"] == "github"
                else provider.get("resource_hint", "Resource identifier")
            )
            self.update_controls()

    def new_dot(self):
        if self.capacity and self.capacity["remaining"] <= 0:
            self.status.setText(BUD_LIMIT)
            return
        self.wizard, self.editing = True, False
        self.created_row = None
        self.programmatic += 1
        self.list.setCurrentRow(-1)
        self.programmatic -= 1
        self.selected_id = None
        self.name.setText(self.free_name())
        self.appearance.setCurrentIndex(0)
        self.job_role.setCurrentIndex(0)
        self.role.clear()
        self.role_changed()
        self.instructions.clear()
        from aedrova.dots.personality import DEFAULTS

        for key, control in self.personality_sliders.items():
            control.setValue(DEFAULTS[key])
            control.setEnabled(self.admin())
        self.personality_voice.clear()
        self.personality_voice.setEnabled(self.admin())
        self.provider.setEnabled(self.admin())
        self.provider.setCurrentIndex(max(0, self.provider.findData("github")))
        self.resource.clear()
        self.resource.setEnabled(self.admin())
        self.name.setEnabled(self.admin())
        self.role.setEnabled(self.admin())
        self.job_role.setEnabled(self.admin())
        self.instructions.setEnabled(self.admin())
        self.color.setEnabled(self.admin())
        self.shape.setEnabled(self.admin())
        self.remove.setEnabled(False)
        self.connect.setEnabled(False)
        self.disconnect.setEnabled(False)
        self.summary.setText("Name it. Make it yours. Connect what matters.")
        self.status.setText("")
        self.provider_changed()
        self.show_step(0)
        self.preview()
        self.show_intro()

    def show_intro(self):
        """A new Bud is made through the four onboarding screens, not the edit pages."""
        self.intro_active, self.intro_finished = True, False
        # Hide the list first: hiding the panel moves focus, and a focused list with no
        # current row selects its first Bud, which would close this flow.
        self.programmatic += 1
        for widget in (
            self.list,
            self.setup_panel,
            self.dots,
            self.new,
            self.capacity_note,
            self.brand,
            self.personal,
        ):
            widget.hide()
        self.programmatic -= 1
        self.intro.start()
        self.intro.primary.setFocus()

    def hide_intro(self):
        if not self.intro_active:
            return
        self.intro_active = False
        self.intro.hide_flow()
        self.brand.show()
        self.personal.show()
        self.setup_panel.show()
        self.new.show()

    def intro_done(self, row):
        self.intro_finished = True
        # The intro saves without reloading every Bud, so hand its saved Bud to the
        # conversation now: @mentions and the team list use the new name straight away.
        self.rows = [r for r in self.rows if r.get("id") != row.get("id")] + [
            {**row, "workspace_id": self.workspace}
        ]
        self.sync_connection_rows(self.rows)
        self.accept()
        from aedrova.desktop import bud_handoff

        bud_handoff.play_handoff(self.window, row, self.owner_first_name())

    def request_failed(self):
        if self.intro_active:
            self.intro.request_failed()

    def owner_first_name(self):
        directory = self.window.account_dialog.snapshot.get("directory", [])
        name = next(
            (
                entry.get("display_name") or ""
                for entry in directory
                if entry.get("workspace_id") == self.workspace
                and str(entry.get("user_id")) == self.user
            ),
            "",
        )
        return name.split()[0] if name.split() else ""

    def preview(self):
        self.character.set_config(
            {
                "name": self.name.text() or "Bud",
                "color": self.color.currentData() or "#4388F5",
                "shape": self.shape.currentData() or "round",
                "appearance": self.appearance.currentData() or "auto",
                "role": self.configured_role(),
            }
        )
        self.appearance_group.setExclusive(False)
        for tile, value in self.appearance_buttons:
            tile.setChecked(self.appearance.currentData() == value)
            tile.setEnabled(self.admin())
        self.appearance_group.setExclusive(True)
        for tile, value in self.planet_buttons:
            tile.setChecked(self.shape.currentData() == value)
            tile.setEnabled(self.admin())
        for tile, value in self.swatch_buttons:
            selected = self.color.currentData() == value
            display_color = original_color(self.character.config) if value == "#4388F5" else value
            tile.setStyleSheet(
                "QPushButton {background:"
                + display_color
                + ";border-radius:12px;border:"
                + (
                    "3px solid " + self.palette().windowText().color().name()
                    if selected
                    else "2px solid transparent"
                )
                + ";}"
            )
            tile.setEnabled(self.admin())
        self.update_controls()

    def custom_color(self):
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QColorDialog

        if not self.admin():
            return
        color = QColorDialog.getColor(QColor(self.color.currentData()), self, "Bud color")
        if color.isValid():
            value = color.name().upper()
            if self.color.findData(value) < 0:
                self.color.addItem("Custom", value)
            self.color.setCurrentIndex(self.color.findData(value))

    def show_step(self, step):
        previous = self.pages.currentIndex()
        changed = previous != step
        self.setup_panel.setMinimumWidth(500)
        self.setup_panel.setMaximumWidth(1120 if step == 5 else 560)
        if step == 5:
            self.setMinimumWidth(600)
            if self.embedded_connectors is None:
                from aedrova.desktop.bud_connectors import ConnectorsDialog

                self.embedded_connectors = ConnectorsDialog(
                    self.window, self.selected_id, embedded_owner=self
                )
                self.tools_layout.addWidget(self.embedded_connectors)
            else:
                self.embedded_connectors.sync_target()
        else:
            self.setMinimumWidth(600)
        from aedrova.desktop.bud_setup import slide_out

        editing_now = self.editing and 1 <= step <= 5
        if changed and not editing_now:
            slide_out(self, step >= previous)
        self.pages.setCurrentIndex(step)
        size = {1: 128, 2: 144, 3: 100, 6: 210}.get(step, 100)
        self.character.setFixedSize(size, size)
        editing = self.editing and 1 <= step <= 5
        self.progress.setText(f"{step + 1} / 7")
        self.dots.set_step(step)
        self.progress.setVisible(not editing)
        self.dots.setVisible(not editing)
        self.tabs.setVisible(editing)
        if editing:
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(step - 1)
            self.tabs.blockSignals(False)
        self.back.setVisible(step > 0 and not editing)
        layout = self.character_layouts.get(step)
        if layout is not None:
            layout.addWidget(self.character, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.character.setVisible(layout is not None)
        self.next.setText(
            "Start chatting" if step == 6 else "Get started" if step == 0 else "Continue"
        )
        if step == 6:
            self.ready_copy.setText(self.ready_text())
        self.exit_button.setText("Close" if self.current() else "Finish later")
        self.next.setAccessibleName(self.next.text())
        self.update_controls()
        if getattr(self, "intro_active", False):
            self.setup_panel.hide()
            self.dots.hide()

    def edit_personal(self):
        from aedrova.desktop.personal_bud import PersonalBud

        def loaded(profile):
            editor = PersonalBud(self, profile["settings"])
            if editor.exec():
                params = {
                    "p_workspace": self.workspace,
                    "p_revision": profile["revision"],
                    "p_settings": editor.settings(),
                }
                self.run(
                    lambda service: service.rpc("personal_bud", params),
                    lambda _: self.status.setText("Personal Bud saved."),
                )
            editor.deleteLater()

        self.run(
            lambda service: service.rpc("personal_bud", {"p_workspace": self.workspace}),
            loaded,
        )

    def update_controls(self):
        if hasattr(self, "personal"):
            self.personal.setEnabled(not self.pending and not self.job)
        if not hasattr(self, "next"):
            return
        capacity = self.capacity
        if capacity:
            plan = "Teams" if capacity["plan"] == "team" else capacity["plan"].title()
            self.capacity_note.setText(
                f"{capacity['used']} / {capacity['limit']} Buds · {plan} · shared by your team"
            )
        self.capacity_note.setAccessibleName("Workspace Bud capacity: " + self.capacity_note.text())
        # Capacity only matters when a new Bud is about to be made, or when none are left.
        self.capacity_note.setVisible(
            bool(capacity)
            and not self.editing
            and (self.pages.currentIndex() == 0 or capacity["remaining"] <= 0)
        )
        gallery = getattr(self, "embedded_connectors", None)
        busy = (
            self.pending
            or self.job is not None
            or bool(gallery and (gallery.pending or gallery.job))
        )
        if gallery is not None:
            gallery.loading_overlay.set_active(busy)
            if self.pages.currentIndex() == 5:
                self.status.setVisible(not busy)
        self.back.setEnabled(not busy)
        self.list.setEnabled(not busy or getattr(self, "_read_only_loading", False))
        local_step = self.pages.currentIndex() < 5
        self.back.setEnabled(not busy or getattr(self, "_read_only_loading", False))
        self.next.setEnabled(
            not busy or (local_step and getattr(self, "_read_only_loading", False))
        )
        if self.editing and 1 <= self.pages.currentIndex() <= 5 and row_dirty(self):
            self.next.setEnabled(not busy)  # saving waits for the connection check to finish
        self.new.setEnabled(
            self.admin()
            and (not busy or getattr(self, "_read_only_loading", False))
            and (not capacity or capacity["remaining"] > 0)
        )
        self.save.setEnabled(self.admin() and not busy)
        if getattr(self, "intro_active", False):
            self.intro.update_controls()
        if self.editing and 1 <= self.pages.currentIndex() <= 5:
            dirty = self.has_changes() and bool(self.current())
            self.next.setText("Save changes" if dirty else "Done")
            self.next.setAccessibleName(self.next.text())
        elif self.pages.currentIndex() == 5:
            connected = bool(self.current() and self.current().get("status") == "Connected")
            self.next.setText("Continue" if connected else "Skip tools for now")
            self.next.setAccessibleName(self.next.text())
        row = self.current()
        provider = next((p for p in self.providers if p["id"] == self.provider.currentData()), {})
        self.connector_gallery.setEnabled(bool(row) and not busy)
        self.connect.setText("Connect " + provider.get("name", "tool"))
        self.connect.setEnabled(bool(row and provider.get("available")) and not busy)
        self.connect.setToolTip(
            ""
            if provider.get("available")
            else "Aedrova’s owner must configure this connector. Your Bud can still be saved."
        )
        legacy_access = bool(
            row
            and row.get("provider") == "github"
            and any("." not in tool for tool in row.get("tools", {}))
        )
        self.disconnect.setText("Disconnect my GitHub OAuth access")
        self.disconnect.setEnabled(legacy_access and not busy)

        self.disconnect.hide()
        self.remove.setEnabled(bool(row) and self.admin() and not busy)
        self.remove.setVisible(bool(row) and self.admin())
        self.connection_hint.setText(
            ""
            if provider.get("available")
            else "Connector setup is pending. Save your Bud now; your workspace owner "
            "must configure this connector before you can connect it. "
            "Account sign-in will be available when that setup is complete."
        )

    def continue_setup(self):
        step = self.pages.currentIndex()
        if self.editing and 1 <= step <= 5:
            if self.current() and self.has_changes():
                self.save_dot(next_step=step)
            else:
                self.accept()
            return
        if step < 5:
            if step == 2 and not self.name.text().strip():
                self.status.setText("Give your Bud a name first.")
                self.name.setFocus()
                return
            if step in (3, 4) and len(self.configured_instructions()) > 2000:
                self.status.setText("Keep instructions under 2,000 characters.")
                return
            self.show_step(step + 1)
        elif step == 5:
            row = self.current()
            if row and not self.has_changes():
                self.show_step(6)
            else:
                self.save_dot(next_step=6)
        else:
            row = self.current()
            if row:
                name = row["name"]
                self.window.composer.mention_tokens[name] = "<@dot:" + row["id"] + "|" + name + ">"
                cursor = self.window.composer.editor.textCursor()
                cursor.insertText("@" + name + " ")
                self.window.composer.editor.setTextCursor(cursor)
                self.window.composer.editor.setFocus()
            self.accept()

    def ready_text(self):
        row = self.current() or {}
        sources = list(
            dict.fromkeys(
                c["provider"].title()
                for c in row.get("connections", [])
                if c.get("status") == "Connected"
            )
        )
        return self.name.text().strip() + (" · " + ", ".join(sources) if sources else "")

    def has_changes(self):
        row = self.current()
        return not row or any(
            [
                self.name.text().strip() != row["name"],
                self.color.currentData() != row["color"],
                self.shape.currentData() != row["shape"],
                self.appearance.currentData() != row.get("appearance", "auto"),
                self.configured_role() != row.get("role", ""),
                self.configured_instructions() != row.get("instructions", ""),
            ]
        )

    def save_dot(self, checked=False, *, on_saved=None, next_step=5, reload=True):
        # Until the list is read back, a Bud saved a moment ago is still this Bud: saving again
        # updates it instead of clashing with its own name.
        row = self.current() or self.created_row
        if not self.admin():
            self.status.setText("Only workspace owners or admins can configure Buds.")
            return
        if not row and self.capacity and self.capacity["remaining"] <= 0:
            self.status.setText(
                "Your workspace has reached its Bud limit. Remove a Bud or change your plan."
            )
            return
        provider_id, resource = self.provider.currentData(), self.resource.text().strip()
        if row is not None and not self.current():
            # Saved a moment ago and not listed yet: its tool is the one it was saved with.
            provider_id, resource = row["provider"], row["resource"]
        if not row and not resource:
            # Tools are optional. A Bud saved without one can connect tools later. A workspace
            # allows one Bud per tool and resource, so each gets a placeholder of its own.
            name = " ".join(self.name.text().split())
            provider_id, resource = "search", f"General research for {name}"
        elif not row and not any(
            p.get("configurable") and p["id"] == provider_id for p in self.providers
        ):
            self.status.setText("This tool is not available yet. Choose an available connector.")
            return
        if not self.name.text().strip():
            self.status.setText("Give your Bud a name first.")
            self.show_step(2)
            return
        snapshot = self.window.account_dialog.snapshot
        known = {
            "agent_preferences": snapshot.get("agent_preferences", []),
            "dots": [
                *snapshot.get("dots", []),
                *({**other, "workspace_id": self.workspace} for other in self.rows),
            ],
        }
        problem = name_problem(
            known,
            self.workspace,
            self.name.text(),
            own_id=row["id"] if row else None,
            previous=row["name"] if row else None,
        )
        if problem:
            self.status.setText(problem)
            self.show_step(2)
            return
        if len(self.configured_role()) > 240:
            self.status.setText(
                "Shorten the purpose so specialty and purpose fit in 240 characters."
            )
            self.show_step(3)
            return
        if len(self.configured_instructions()) > 2000:
            self.status.setText("Keep instructions under 2,000 characters.")
            self.show_step(3)
            return
        import re

        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,31}", self.name.text().strip()):
            self.status.setText(
                "Use letters, numbers, spaces, hyphens or underscores for the name."
            )
            self.show_step(2)
            return
        if provider_id == "github" and not re.fullmatch(
            r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", resource
        ):
            self.status.setText("Use a repository identifier like your-team/your-project.")
            return
        parameters = {
            "p_id": row["id"] if row else None,
            "p_workspace": self.workspace,
            "p_version": row["version"] if row else 0,
            "p_provider": provider_id,
            "p_resource": resource,
            "p_name": " ".join(self.name.text().split()),
            "p_color": self.color.currentData(),
            "p_shape": self.shape.currentData(),
            "p_appearance": self.appearance.currentData(),
            "p_role": self.configured_role(),
            "p_instructions": self.configured_instructions(),
        }

        was_first = row is None and not self.rows

        self.save_confirmed = False

        def saved(value):
            self.save_confirmed, self.created_row = True, value
            bud_saved(self.window, self, was_first=was_first)
            self.selected_id = value["id"]
            if not reload and on_saved and not self.required:
                # The caller is closing: hand over the saved Bud now, not after a full reload.
                on_saved(value)
                return
            self.after_refresh = next_step
            self.after_save = on_saved
            self.refresh()

        self.run(lambda service: service.save_bud(parameters), saved)

    def show_brief(self):
        """Write this Bud's role brief from its current setup and open it."""
        row = self.current()
        if not row:
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from aedrova.dots.brief import write_brief

        try:
            path = write_brief(row)
        except OSError:
            self.status.setText("The Bud brief could not be written on this Mac.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_connectors(self):
        self.show_step(5)

    def authorize(self):
        row = self.current()
        if not row:
            return
        if row["provider"] != "github":
            self.open_connectors()
            return
        self.status.setText("Connecting… Authorize only the repository you selected.")
        self.run(
            lambda service: client(service).request(
                "/api/dots/connect", {"workspace": self.workspace, "dot": row["id"]}
            ),
            lambda value: (
                QDesktopServices.openUrl(QUrl(value["url"])),
                self.status.setText("Complete GitHub authorization, then click Refresh."),
            ),
        )

    def disconnect_dot(self):
        row = self.current()
        if row:

            def disconnected(value):
                self.refresh()
                if not value["provider_revoked"]:
                    self.status.setText(
                        "Access removed. Revoke Aedrova in GitHub → Settings → Applications too."
                    )

            self.run(
                lambda service: client(service).request(
                    "/api/dots/disconnect", {"workspace": self.workspace, "dot": row["id"]}
                ),
                disconnected,
            )

    def done(self, result):
        if self.required and result == self.DialogCode.Accepted:
            row = self.current()
            finished = self.intro_finished or self.pages.currentIndex() == 6
            if not row or self.has_changes() or not finished:
                self.status.setText("Finish configuring your Bud to continue.")
                return
        if self.embedded_connectors:
            self.embedded_connectors.stop_oauth()
            self.embedded_connectors.credential.clear()
        super().done(result)

    def remove_dot(self):
        row = self.current()
        if not row:
            return
        name = row["name"]
        if not confirm_action(
            self,
            "Remove this Bud?",
            f"Remove {name}?",
            "Its tool connections are revoked and its history leaves this workspace. "
            "This cannot be undone.",
            "Remove Bud",
        ):
            return

        def removed(_value):
            self.selected_id = self.created_row = None
            self.after_save = lambda _row: self.removal_done(name)
            self.refresh()

        self.run(
            lambda service: client(service).request(
                "/api/dots/remove",
                {"workspace": self.workspace, "dot": row["id"], "version": row["version"]},
            ),
            removed,
        )

    def removal_done(self, name):
        """The Bud is gone: leave nothing of its form behind."""
        self.window.notify(f"Removed {name}.")
        if self.rows:
            self.programmatic += 1
            self.list.setCurrentRow(0)
            self.programmatic -= 1
            self.select(0)
        elif self.required:
            self.new_dot()
        else:
            self.accept()


def row_dirty(dialog):
    return bool(dialog.current()) and dialog.has_changes()


def open_dots(window, selected=None, *, new=False):
    if not window.connected or not window.current_user():
        window.notify("Sign in to connect Buds.")
        return
    existing = getattr(window, "dots_dialog", None)
    if (
        existing
        and existing.isVisible()
        and existing.workspace == window.workspace_id
        and existing.user == str(window.current_user().id)
    ):
        if new and existing.selected_id is not None and not existing.pending and existing.admin():
            existing.start_new()  # an unsaved new Bud already on screen is left as typed
        elif selected and selected != existing.selected_id and not existing.pending:
            index = next((i for i, row in enumerate(existing.rows) if row["id"] == selected), -1)
            existing.list.setCurrentRow(index)
        existing.raise_()
        existing.activateWindow()
        return
    dialog = DotDialog(window, selected, new=new)
    window.dots_dialog = dialog
    dialog.open()
