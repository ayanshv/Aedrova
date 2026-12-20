"""Bud drafts work before OAuth; connection and authorization remain real gates."""

from copy import deepcopy

import pytest
from PySide6.QtCore import Qt
from test_connected import setup

from aedrova.desktop.dots import DotDialog, open_dots


@pytest.fixture
def editor(qtbot, tmp_path, monkeypatch):
    window, service = setup(qtbot, tmp_path)
    rows, saved = [], []
    providers = [
        dict(
            id="github",
            name="GitHub",
            available=False,
            configurable=True,
            permissions="Read-only repository",
        )
    ]

    class API:
        def request(self, path, body=None, **kwargs):
            if path == "/api/buds/connectors":
                return {
                    "providers": [
                        dict(
                            id=key,
                            name=name,
                            group=group,
                            description=description,
                            resource_hint=hint,
                            available=True,
                        )
                        for key, name, group, description, hint in [
                            (
                                "github",
                                "GitHub",
                                "Code & delivery",
                                "Repository context",
                                "owner/repository",
                            ),
                            ("figma", "Figma", "Design & knowledge", "Design context", "file key"),
                            ("notion", "Notion", "Design & knowledge", "Shared notes", "page UUID"),
                        ]
                    ]
                }
            if path == "/api/buds/connections":
                rows[0]["connections"] = [
                    dict(
                        id="grant-1",
                        provider=body["provider"],
                        resource=body["resource"],
                        status="Connected",
                        version="grant-1",
                    )
                ]
                rows[0]["status"] = "Connected"
                return {"connected": True}
            return (
                {"providers": providers}
                if path.endswith("providers")
                else {"items": deepcopy(rows)}
            )

    def save(parameters):
        saved.append(parameters)
        item = dict(
            id="bud-1",
            workspace_id="w",
            version=parameters["p_version"] + 1,
            status="Needs authorization",
            last_sync=0,
            tools={"changes": "Recent commits"},
            permissions="Read-only repository",
        )
        item.update(
            {
                key: parameters["p_" + key]
                for key in [
                    "name",
                    "provider",
                    "resource",
                    "shape",
                    "color",
                    "role",
                    "instructions",
                    "appearance",
                ]
            }
        )
        rows[:] = [item]
        return item

    service.save_bud = save
    monkeypatch.setattr("aedrova.desktop.dots.client", lambda service: API())
    monkeypatch.setattr("aedrova.desktop.bud_connectors.client", lambda service: API())
    from aedrova.desktop.bud_connectors import ConnectorsDialog

    monkeypatch.setattr(
        ConnectorsDialog,
        "run",
        lambda self, operation, completed, **kwargs: completed(operation(service)),
    )
    monkeypatch.setattr(
        DotDialog, "run", lambda self, operation, completed, **kwargs: completed(operation(service))
    )
    dialog = DotDialog(window)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog, rows, saved, window


def test_seven_stages_save_without_oauth_and_never_fake_ready(editor, qtbot):
    dialog, rows, saved, window = editor
    assert dialog.pages.currentIndex() == 0
    dialog.next.click()
    assert dialog.pages.currentIndex() == 1
    assert dialog.next.accessibleName() == "Continue"
    dialog.name.setText("Orbit")
    dialog.role.setText("Engineering updates")
    dialog.instructions.setPlainText("Focus on open pull requests.")
    dialog.shape.setCurrentIndex(dialog.shape.findData("cloud"))
    dialog.color.addItem("Custom", "#334455")
    dialog.color.setCurrentIndex(dialog.color.findData("#334455"))
    for stage in [2, 3, 4, 5]:
        dialog.next.click()
        assert dialog.pages.currentIndex() == stage
    dialog.resource.setText("team/project")
    assert dialog.save.isEnabled() and not dialog.connect.isEnabled()
    assert dialog.next.text() == "Skip tools for now"
    dialog.next.click()
    assert saved[0]["p_role"] == "Builder · Engineering updates"
    assert saved[0]["p_shape"] == "cloud"
    assert saved[0]["p_resource"] == "team/project"
    assert dialog.current()["id"] == "bud-1"
    assert dialog.pages.currentIndex() == 6
    assert dialog.ready_copy.text() == "Orbit"
    dialog.next.click()
    assert len(saved) == 1
    assert window.composer.editor.toPlainText().endswith("@Orbit ")
    assert window.composer.mention_tokens["Orbit"] == "<@dot:bud-1|Orbit>"
    assert not dialog.isVisible()


def test_bud_saves_without_any_tool_and_never_blocks_on_connectors(editor):
    dialog, rows, saved, _ = editor
    dialog.name.setText("Scout")
    dialog.show_step(5)
    assert dialog.next.text() == "Skip tools for now"
    dialog.next.click()
    assert saved[0]["p_provider"] == "search"
    # Each Bud without a tool gets its own placeholder: a workspace allows one Bud per
    # tool and resource, so a shared one refused every Bud after the first.
    assert saved[0]["p_resource"] == "General research for Scout"
    assert dialog.pages.currentIndex() == 6
    assert rows[0]["name"] == "Scout"


def test_every_look_and_color_control_is_enabled_before_membership_syncs(editor):
    dialog, _, _, window = editor
    window.account_dialog.snapshot["members"] = []
    dialog.preview()
    assert all(tile.isEnabled() for tile, _ in dialog.appearance_buttons)
    assert all(swatch.isEnabled() for swatch, _ in dialog.swatch_buttons)
    assert dialog.new.isEnabled() or dialog.capacity is not None


def test_validation_and_member_cannot_save(editor):
    dialog, rows, saved, window = editor
    dialog.name.setText("Orbit")
    dialog.resource.setText("https://github.com/team/project")
    dialog.save_dot()
    assert not saved and "repository identifier" in dialog.status.text()
    dialog.resource.setText("team/project")
    window.account_dialog.snapshot["members"][0]["role"] = "member"
    dialog.save_dot()
    assert not saved and "owners or admins" in dialog.status.text()


def test_choices_preview_and_no_extra_top_level_widgets(editor, qtbot):
    dialog, _, _, _ = editor
    dialog.show_step(1)
    tile, shape = dialog.appearance_buttons[-2]
    tile.click()
    assert dialog.character.config["appearance"] == shape
    for control in [dialog.color, dialog.shape, dialog.character]:
        assert not control.isWindow()
    qtbot.keyClick(dialog.exit_button, Qt.Key.Key_Space)
    assert not dialog.isVisible()


@pytest.mark.parametrize(
    "specialty", ["builder", "designer", "marketing", "finance", "research", "product"]
)
def test_accessible_appearance_selection_updates_real_specialty(editor, specialty):
    dialog, _, _, _ = editor
    dialog.show_step(1)
    tile = next(tile for tile, value in dialog.appearance_buttons if value == specialty)
    tile.setChecked(True)
    assert dialog.job_role.currentData() == specialty
    assert dialog.character.config["appearance"] == specialty
    assert dialog.configured_role().split(" · ")[0].lower() == specialty


@pytest.mark.parametrize("has_notes", [False, True])
def test_missing_bud_migration_preserves_notes_or_uses_safe_fallback(has_notes):
    from unittest.mock import Mock

    from aedrova.identity.service import IdentityService

    class MissingRPC(Exception):
        code = "PGRST202"

    service = IdentityService.__new__(IdentityService)
    service._authenticated = Mock()
    service.client = Mock()
    service.client.rpc.return_value.execute.side_effect = MissingRPC()
    service.save_dot = Mock(return_value={"id": "legacy"})
    params = {"p_name": "Orbit", "p_role": "Engineering" if has_notes else "", "p_instructions": ""}
    if has_notes:
        with pytest.raises(ValueError, match="202610070002_bud_profiles.sql"):
            service.save_bud(params)
        service.save_dot.assert_not_called()
    else:
        assert service.save_bud(params)["id"] == "legacy"
        service.save_dot.assert_called_once_with({"p_name": "Orbit"})


def test_back_navigation_preserves_configuration_and_reduced_motion(editor):
    dialog, _, _, window = editor
    window.reduced_motion = True
    dialog.show_step(2)
    dialog.name.setText("Scout")
    dialog.next.click()
    dialog.role.setText("Research")
    dialog.back.click()
    assert dialog.name.text() == "Scout"
    assert dialog.role.text() == "Research"
    assert dialog.pages.graphicsEffect() is None  # no step is left half-faded
    dialog.name.clear()
    dialog.next.click()
    assert dialog.pages.currentIndex() == 2
    assert "name" in dialog.status.text()


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize(
    "look", ["builder", "designer", "marketing", "finance", "research", "product"]
)
def test_color_controls_render_after_transition_and_change_preview(editor, qtbot, theme, look):
    from PySide6.QtGui import QColor

    from aedrova.desktop.bud_art import original_color
    from aedrova.desktop.bud_setup import choose_look

    dialog, _, _, window = editor
    dialog.hide_intro()  # these guard the panel the edit view and gallery still use
    window.set_theme(theme)
    choose_look(dialog, look)
    dialog.show_step(1)
    dialog.show_step(2)
    qtbot.wait(220)
    assert dialog.pages.graphicsEffect() is None
    assert dialog.custom_color_button.isVisible()
    for tile, value in dialog.swatch_buttons:
        assert tile.isVisible() and tile.width() == 28

        drawn = tile.grab().toImage()
        sample = drawn.pixelColor(drawn.width() // 2, drawn.height() // 2)
        expected = QColor(original_color(dialog.character.config) if value == "#4388F5" else value)
        assert abs(sample.red() - expected.red()) < 15
        assert abs(sample.green() - expected.green()) < 15
        assert abs(sample.blue() - expected.blue()) < 15
    tile, value = dialog.swatch_buttons[-1]
    tile.click()
    assert dialog.color.currentData() == value
    assert dialog.character.config["color"] == value


def test_role_presets_persist_independently_of_appearance(editor):
    dialog, rows, saved, _ = editor
    dialog.appearance.setCurrentIndex(dialog.appearance.findData("marketing"))
    dialog.job_role.setCurrentIndex(dialog.job_role.findData("designer"))
    dialog.role.setText("Review our designs")
    dialog.resource.setText("team/project")
    assert "Figma: coming next" in dialog.recommendations.text()
    assert "Notion: coming next" in dialog.recommendations.text()
    assert "Each account authorizes its own access" in dialog.recommendations.text()
    dialog.save_dot()
    assert saved[-1]["p_role"] == "Designer · Review our designs"
    assert saved[-1]["p_appearance"] == "marketing"
    assert dialog.job_role.currentData() == "designer"
    assert dialog.role.text() == "Review our designs"
    assert not dialog.has_changes()


def test_every_specialty_has_curated_tools_without_fake_access(editor):
    dialog, _, _, _ = editor
    expected = {
        "builder": ("GitHub: owner setup required", "Supabase: coming next"),
        "designer": ("Figma: coming next", "Notion: coming next"),
        "marketing": ("Buffer: coming next",),
        "finance": ("Stripe: coming next", "QuickBooks"),
        "research": ("AI model: uses workspace AI access", "Web search: coming next"),
        "product": ("Notion: coming next", "PostHog"),
    }
    for specialty, phrases in expected.items():
        dialog.job_role.setCurrentIndex(dialog.job_role.findData(specialty))
        for phrase in phrases:
            assert phrase in dialog.recommendations.text()
        assert not dialog.connect.isEnabled()
        dialog.role.setText("x" * 240)
        dialog.resource.setText("team/project")
        dialog.save_dot()
        assert "240 characters" in dialog.status.text()


def test_legacy_long_purpose_survives_role_picker(editor):
    dialog, rows, _, _ = editor
    dialog.resource.setText("team/project")
    dialog.save_dot()
    rows[0]["role"] = "x" * 240
    dialog.refresh()
    assert dialog.role.text() == rows[0]["role"]
    assert dialog.configured_role() == rows[0]["role"]
    assert not dialog.has_changes()


def test_connector_step_is_inline_gallery_and_draft_connects_without_extra_window(editor, qtbot):
    from PySide6.QtWidgets import QFrame

    dialog, rows, saved, window = editor
    dialog.hide_intro()  # these guard the panel the edit view and gallery still use
    dialog.show_step(5)
    gallery = dialog.embedded_connectors
    assert not gallery.isWindow()
    assert gallery.parentWidget() is dialog.pages.widget(5)
    assert not dialog.provider.isVisible() and not dialog.resource.isVisible()
    assert not dialog.recommendations.isVisible()
    assert gallery.filter.currentData() == "builder"
    assert len(gallery.findChildren(QFrame, "ConnectorCard")) == 1
    qtbot.wait(40)
    assert dialog.minimumWidth() == 600
    assert gallery.columns in {1, 2}
    assert gallery.gallery.horizontalScrollBar().maximum() == 0
    gallery.open_provider(gallery.providers[0])
    gallery.resource.setText("team/project")
    gallery.credential.setText("private-fixture-token")
    gallery.connect_tool()
    assert len(saved) == 1
    assert rows[0]["connections"][0]["resource"] == "team/project"
    assert gallery.credential.text() == ""
    assert dialog.pages.currentIndex() == 5
    dialog.next.click()
    assert dialog.pages.currentIndex() == 6
    dialog.back.click()
    assert gallery.bud.currentData() == rows[0]["id"]
    gallery.credential.setText("never-retain-this")
    dialog.reject()
    assert gallery.credential.text() == ""


def test_new_bud_clears_previous_connector_target(editor):
    dialog, rows, saved, _ = editor
    dialog.resource.setText("team/project")
    dialog.save_dot()
    gallery = dialog.embedded_connectors
    assert gallery.bud.currentData() == rows[0]["id"]
    dialog.new_dot()
    dialog.show_step(5)
    assert gallery.bud.currentData() is None
    assert gallery.row().get("connections") == []


def test_connector_saves_changed_profile_before_authorizing_current_version(editor):
    dialog, rows, saved, _ = editor
    dialog.resource.setText("team/project")
    dialog.save_dot()
    dialog.name.setText("Renamed Bud")
    dialog.show_step(5)
    gallery = dialog.embedded_connectors
    gallery.open_provider(gallery.providers[0])
    gallery.resource.setText("team/project")
    gallery.credential.setText("private-fixture-token")
    gallery.connect_tool()
    assert len(saved) == 2
    assert rows[0]["name"] == "Renamed Bud"
    assert rows[0]["status"] == "Connected"
    assert not dialog.has_changes()
    dialog.next.click()
    assert dialog.pages.currentIndex() == 6


def test_pending_inline_connection_prevents_changing_bud_or_advancing(editor):
    dialog, _, _, _ = editor
    dialog.show_step(5)
    gallery = dialog.embedded_connectors
    gallery.pending = True
    gallery.update_controls()
    assert not dialog.back.isEnabled()
    assert not dialog.next.isEnabled()
    assert not dialog.new.isEnabled()
    assert not dialog.list.isEnabled()
    gallery.pending = False
    gallery.update_controls()
    assert dialog.back.isEnabled() and dialog.next.isEnabled()


def test_inline_oauth_saves_draft_opens_same_service_and_updates_real_connection(
    editor, monkeypatch
):
    dialog, rows, saved, window = editor
    dialog.hide_intro()  # the gallery's own sign-in, which the edit view still uses
    dialog.show_step(5)
    gallery = dialog.embedded_connectors
    provider = {
        **gallery.providers[0],
        "oauth_available": True,
        "oauth_supported": True,
        "permissions": "Read-only repository",
    }
    gallery.open_provider(provider)
    gallery.resource.setText("team/project")
    origin, state = "http://127.0.0.1:8090", "a" * 43
    monkeypatch.setattr("aedrova.desktop.bud_connectors.connector_origin", lambda: origin)
    opened = []
    monkeypatch.setattr(
        "aedrova.desktop.bud_connectors.QDesktopServices.openUrl",
        lambda url: opened.append(url.toString()) or True,
    )
    original = __import__("aedrova.desktop.bud_connectors", fromlist=["client"]).client
    calls = []

    class API:
        def request(self, path, body=None, **kwargs):
            calls.append((path, body))
            if path == "/api/buds/oauth/start":
                return {"url": origin + "/buds/authorize/" + state, "state": state}
            if path.startswith("/api/buds/oauth/status?"):
                rows[0]["status"] = "Connected"
                rows[0]["connections"] = [
                    dict(id="grant", provider="github", resource="team/project", status="Connected")
                ]
                return {"status": "connected", "connection": "grant"}
            return original(None).request(path, body, **kwargs)

    monkeypatch.setattr("aedrova.desktop.bud_connectors.client", lambda _: API())
    gallery.connect_oauth()
    assert len(saved) == 1 and opened == [origin + "/buds/authorize/" + state]
    assert gallery.oauth_timer.isActive() and gallery.oauth_state == state
    assert "credential" not in calls[0][1] and calls[0][1]["dot"] == rows[0]["id"]
    gallery.poll_oauth()
    assert not gallery.oauth_timer.isActive() and not gallery.oauth_state
    assert dialog.current()["status"] == "Connected"
    assert window.composer.dots[0]["status"] == "Connected"
    dialog.next.click()
    assert dialog.pages.currentIndex() == 6


def test_oauth_rejects_external_redirect_and_stops_polling_when_closed(editor, monkeypatch):
    dialog, _, _, _ = editor
    dialog.resource.setText("team/project")
    dialog.save_dot()
    gallery = dialog.embedded_connectors
    gallery.open_provider(
        {
            **gallery.providers[0],
            "oauth_available": True,
            "oauth_supported": True,
            "permissions": "Read-only repository",
        }
    )
    gallery.resource.setText("team/project")
    monkeypatch.setattr(
        "aedrova.desktop.bud_connectors.connector_origin", lambda: "http://127.0.0.1:8090"
    )

    class API:
        def request(self, *_args, **_kwargs):
            return {"url": "https://evil.test/authorize", "state": "a" * 43}

    monkeypatch.setattr("aedrova.desktop.bud_connectors.client", lambda _: API())
    gallery.connect_oauth()
    assert "invalid authorization link" in gallery.status.text()
    assert not gallery.oauth_state
    gallery.oauth_state = "a" * 43
    gallery.oauth_timer.start()
    dialog.reject()
    assert not gallery.oauth_timer.isActive() and not gallery.oauth_state


def test_look_selection_sets_specialty_and_recommendations(editor):
    from aedrova.dots.roles import ROLES

    dialog, _, _, _ = editor
    for tile, specialty in dialog.appearance_buttons:
        tile.click()
        assert dialog.appearance.currentData() == specialty
        assert dialog.job_role.currentData() == specialty
        assert dialog.recommendations.text().startswith(ROLES[specialty][0] + " tools")
    assert not any("Match" in tile.text() for tile, _ in dialog.appearance_buttons)


def test_required_bud_setup_cannot_be_accepted_before_a_bud_is_saved(editor):
    dialog, rows, saved, window = editor
    dialog.required = True
    dialog.accept()
    assert dialog.isVisible()
    assert "Finish configuring" in dialog.status.text()
    assert not rows


def test_finish_later_closes_required_setup_without_completing_it(editor):
    dialog, rows, saved, _ = editor
    dialog.required = True
    assert dialog.exit_button.text() == "Finish later"
    dialog.exit_button.click()
    assert not dialog.isVisible()
    assert dialog.result() == dialog.DialogCode.Rejected
    assert not rows and not saved


def test_required_setup_finishes_at_the_final_stage_with_or_without_a_tool(editor):
    dialog, rows, _, _ = editor
    dialog.required = True
    dialog.show_step(5)
    gallery = dialog.embedded_connectors
    gallery.open_provider(gallery.providers[0])
    gallery.resource.setText("team/project")
    gallery.credential.setText("private-fixture-token")
    gallery.connect_tool()
    assert rows[0]["status"] == "Connected"
    dialog.accept()
    assert dialog.isVisible()
    dialog.next.click()
    assert dialog.pages.currentIndex() == 6
    dialog.name.setText("Changed after authorization")
    dialog.accept()
    assert dialog.isVisible()
    dialog.name.setText(rows[0]["name"])
    dialog.current()["status"] = "Needs authorization"
    dialog.accept()
    assert not dialog.isVisible()
    assert dialog.result() == dialog.DialogCode.Accepted


def test_custom_personality_roundtrips_and_invalidates_saved_profile(editor):
    from aedrova.dots.personality import unpack

    dialog, rows, saved, _ = editor
    dialog.personality_sliders["warmth"].setValue(83)
    dialog.personality_sliders["diligence"].setValue(91)
    dialog.personality_sliders["reporting"].setValue(47)
    dialog.personality_voice.setText("Candid, thoughtful, dry wit.")
    dialog.resource.setText("team/project")
    dialog.save_dot()
    _, preferences, voice = unpack(saved[-1]["p_instructions"])
    assert preferences["warmth"] == 83 and preferences["diligence"] == 91
    assert preferences["reporting"] == 47 and voice == "Candid, thoughtful, dry wit."
    assert not dialog.has_changes()
    dialog.personality_sliders["detail"].setValue(76)
    assert dialog.has_changes()
    dialog.select(0)
    assert dialog.personality_sliders["detail"].value() == 45
    dialog.finish_later()
    assert dialog.deferred_setup and not dialog.isVisible()


def test_embedded_connectors_show_centered_spinner_for_parent_work(editor, qtbot):
    dialog, _, _, window = editor
    dialog.hide_intro()  # these guard the panel the edit view and gallery still use
    window.set_reduced_motion(True)
    dialog.show_step(5)
    gallery = dialog.embedded_connectors
    dialog.pending = True
    dialog.update_controls()
    qtbot.waitUntil(lambda: gallery.loading_overlay.isVisible())
    assert gallery.loading_spinner.timer.isActive()
    dialog.set_loading(dialog.pages, True)
    skeleton = getattr(dialog, "_loading_skeleton", None)
    assert skeleton is None or not skeleton.isVisible()
    assert gallery.loading_overlay.geometry() == gallery.pages.rect()
    assert not dialog.status.isVisible()
    dialog.pending = False
    dialog.set_loading(dialog.pages, False)
    dialog.update_controls()
    assert gallery.loading_overlay.isHidden()
    assert not gallery.loading_spinner.timer.isActive()


def test_plan_capacity_is_visible_and_prevents_new_buds(editor):
    dialog, rows, saved, window = editor
    dialog.capacity = {"plan": "pro", "limit": 5, "used": 5, "remaining": 0}
    dialog.update_controls()
    assert dialog.capacity_note.text() == "5 / 5 Buds · Pro · shared by your team"
    assert not dialog.new.isEnabled()
    dialog.selected_id = None
    dialog.save_dot()
    assert not saved
    assert "Bud limit" in dialog.status.text()
    dialog.capacity = {"plan": "pro", "limit": 5, "used": 4, "remaining": 1}
    dialog.update_controls()
    assert dialog.new.isEnabled()


def test_capacity_is_loaded_from_authenticated_service(editor):
    dialog, rows, saved, window = editor
    calls = []

    def capacity(workspace):
        calls.append(workspace)
        return {"plan": "team", "limit": 15, "used": 2, "remaining": 13}

    window.account_dialog.service.bud_capacity = capacity
    dialog.refresh()
    assert calls == [window.workspace_id]
    assert dialog.capacity_note.text() == "2 / 15 Buds · Teams · shared by your team"


def test_wizard_visits_personality_and_back_keeps_custom_settings(editor):
    from aedrova.dots.personality import unpack

    dialog, _, saved, _ = editor
    dialog.hide_intro()  # these guard the panel the edit view and gallery still use
    for step in (1, 2, 3, 4):
        dialog.next.click()
        assert dialog.pages.currentIndex() == step
    assert dialog.personality_sliders["warmth"].isVisible()
    dialog.personality_sliders["warmth"].setValue(82)
    dialog.personality_sliders["reporting"].setValue(47)
    dialog.personality_voice.setText("Precise, calm, curious.")
    dialog.next.click()
    assert dialog.pages.currentIndex() == 5
    dialog.back.click()
    assert dialog.pages.currentIndex() == 4
    assert dialog.personality_sliders["warmth"].value() == 82
    assert dialog.personality_sliders["reporting"].value() == 47
    dialog.next.click()
    dialog.resource.setText("team/project")
    dialog.save_dot()
    _, style, voice = unpack(saved[-1]["p_instructions"])
    assert style["warmth"] == 82 and style["reporting"] == 47
    assert voice == "Precise, calm, curious."


def test_saved_bud_config_is_usable_before_any_network_request(qtbot, tmp_path):
    from test_dots import dot

    window, service = setup(qtbot, tmp_path)
    qtbot.waitUntil(
        lambda: (
            not window.account_dialog.busy
            and not window.connected.current_action
            and not window.connected.queue
        )
    )
    bud = dot("Orbit")

    for key in ("status", "last_sync", "tools", "permissions"):
        bud.pop(key)
    window.account_dialog.snapshot["dots"] = [bud]
    window.account_dialog.busy = True
    dialog = DotDialog(window, bud["id"])
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.pending and dialog._read_only_loading
    assert dialog.current()["id"] == bud["id"]
    assert dialog.name.text() == "Orbit" and dialog.name.isEnabled()
    assert dialog.list.isEnabled() and dialog.next.isEnabled()
    dialog.name.setText("My draft")
    assert dialog.tabs.isVisible() and dialog.next.text() == "Save changes"
    assert not dialog.next.isEnabled()  # saving waits for the connection check
    dialog.tabs.setCurrentIndex(2)
    assert dialog.pages.currentIndex() == 3
    assert dialog.name.text() == "My draft"
    assert not dialog.save.isEnabled()
    dialog.reject()
    window.connected.queue.clear()
    window.account_dialog.busy = False


def test_slow_refresh_keeps_draft_and_original_conflict_version(editor, monkeypatch):
    from test_dots import dot

    dialog, rows, _, window = editor
    old = dot("Orbit")
    rows[:] = [old]
    dialog.refresh()
    callbacks = []
    monkeypatch.setattr(
        DotDialog, "run", lambda self, operation, done, **kw: callbacks.append(done)
    )
    dialog.refresh()
    dialog.name.setText("My unsaved name")
    dialog.instructions.setPlainText("Keep this draft")
    dialog.show_step(3)
    fresh = dict(old, name="Someone else's update", version=old["version"] + 1)
    callbacks[0]((dialog.providers, [fresh], None))
    assert dialog.name.text() == "My unsaved name"
    assert dialog.instructions.toPlainText() == "Keep this draft"
    assert dialog.pages.currentIndex() == 3
    assert dialog.current()["id"] == old["id"]
    assert dialog.current()["version"] == old["version"]
    assert window.account_dialog.snapshot["dots"][0]["version"] == fresh["version"]


def test_reopening_visible_bud_setup_keeps_draft_without_refetch(editor, monkeypatch):
    from aedrova.desktop.dots import open_dots

    dialog, _, _, window = editor
    window.dots_dialog = dialog
    dialog.name.setText("My draft")
    dialog.show_step(3)
    monkeypatch.setattr(
        DotDialog, "refresh", lambda self: pytest.fail("Do not restart visible setup")
    )
    open_dots(window)
    assert window.dots_dialog is dialog
    assert dialog.pages.currentIndex() == 3 and dialog.name.text() == "My draft"


def existing_bud(rows, window, name="Orbit"):
    row = dict(
        id="bud-1",
        workspace_id="w",
        version=3,
        name=name,
        provider="github",
        resource="owner/repository",
        shape="round",
        color="#4388F5",
        role="Research · notes",
        instructions="",
        appearance="auto",
        status="Connected",
        last_sync=0,
        tools={},
        permissions="Read-only repository",
    )
    rows[:] = [row]
    window.account_dialog.snapshot["dots"] = [deepcopy(row)]
    return row


def blank(dialog):
    return (
        dialog.selected_id is None
        and dialog.current() is None
        and dialog.pages.currentIndex() == 0
        and not dialog.resource.text()
        and dialog.name.text() != "Orbit"  # never the name an existing Bud already has
    )


def choose_workspace_bud(window):
    section = window.ai_team_section
    section.add_button.click()
    assert section.add_menu.isVisible()
    action = next(a for a in section.add_menu.actions() if a.text() == "Workspace Bud")
    section.add_menu.close()
    action.trigger()


def test_the_sidebar_plus_starts_a_new_workspace_bud(editor, qtbot):
    first, rows, saved, window = editor
    first.close()
    existing_bud(rows, window)
    choose_workspace_bud(window)
    dialog = window.dots_dialog
    qtbot.addWidget(dialog)
    assert dialog is not first and blank(dialog)  # still blank after the list refreshed
    dialog.refresh()
    assert blank(dialog)
    dialog.close()


def test_the_plus_switches_an_open_editor_to_a_new_bud(editor, qtbot):
    first, rows, saved, window = editor
    first.close()
    existing_bud(rows, window)
    open_dots(window, "bud-1")
    dialog = window.dots_dialog
    qtbot.addWidget(dialog)
    assert dialog.selected_id == "bud-1"
    choose_workspace_bud(window)
    assert window.dots_dialog is dialog and blank(dialog)
    # Pressing it again keeps what is being typed into the new Bud.
    dialog.name.setText("Scribe")
    choose_workspace_bud(window)
    assert dialog.name.text() == "Scribe"
    dialog.close()


def test_managing_a_chosen_bud_still_opens_that_bud(editor, qtbot):
    first, rows, saved, window = editor
    first.close()
    existing_bud(rows, window)
    open_dots(window, "bud-1")
    qtbot.addWidget(window.dots_dialog)
    assert window.dots_dialog.selected_id == "bud-1"
    assert window.dots_dialog.name.text() == "Orbit"
    window.dots_dialog.close()


def test_existing_bud_opens_a_direct_edit_view_not_the_wizard(editor, qtbot):
    first, rows, saved, window = editor
    first.close()
    existing_bud(rows, window)
    open_dots(window, "bud-1")
    dialog = window.dots_dialog
    qtbot.addWidget(dialog)
    assert dialog.editing and dialog.tabs.isVisible()
    assert not dialog.back.isVisible() and not dialog.dots.isVisible()
    assert not dialog.list.isVisible()  # one Bud: nothing to choose between
    assert dialog.next.text() == "Done"
    dialog.tabs.setCurrentIndex(3)
    assert dialog.pages.currentIndex() == 4
    dialog.name.setText("Orbit Two")
    assert dialog.next.text() == "Save changes"
    dialog.next.click()
    assert saved[-1]["p_name"] == "Orbit Two"
    assert dialog.pages.currentIndex() == 4 and dialog.editing  # stays where it was
    assert dialog.next.text() == "Done"


def test_new_bud_keeps_guided_steps_after_its_first_save(editor, qtbot):
    dialog, rows, saved, window = editor
    dialog.new_dot()
    assert dialog.wizard and not dialog.tabs.isVisible()
    dialog.save_dot(next_step=None)
    assert dialog.current() and dialog.intro.isVisible()
    assert not dialog.tabs.isVisible() and not dialog.setup_panel.isVisible()


def test_capacity_note_only_shows_when_it_matters(editor):
    dialog, *_ = editor
    dialog.capacity = {"used": 2, "limit": 15, "remaining": 13, "plan": "team"}
    dialog.update_controls()
    assert dialog.intro.capacity.isVisible()
    assert dialog.intro.capacity.text() == "2 / 15 Buds · Teams · shared by your team"
    dialog.intro.primary.click()
    assert not dialog.intro.capacity.isVisible()
    dialog.hide_intro()
    dialog.show_step(3)
    assert not dialog.capacity_note.isVisible()
    dialog.capacity = {"used": 15, "limit": 15, "remaining": 0, "plan": "team"}
    dialog.update_controls()
    assert dialog.capacity_note.isVisible()


def removable_bud(editor, qtbot, monkeypatch):
    from aedrova.desktop import dots

    dialog, rows, saved, window = editor
    rows[:] = [
        dict(
            id="bud-1", workspace_id="w", version=3, status="Connected", last_sync=0,
            tools={"changes": "x"}, permissions="Read", name="Orbit", provider="search",
            resource="General research for Orbit", shape="cloud", color="#334455",
            role="Builder · x", instructions="", appearance="calm", connections=[],
        )
    ]  # fmt: skip
    dialog.refresh()
    dialog.pick(0)
    calls, original = [], dots.client

    class API:
        def request(self, path, body=None, **kwargs):
            if path == "/api/dots/remove":
                calls.append(body)
                rows[:] = []
                return {"removed": True}
            return original(None).request(path, body, **kwargs)

    monkeypatch.setattr(dots, "client", lambda service: API())
    return dialog, calls


def test_removing_a_bud_asks_first_and_leaves_nothing_stale_behind(editor, qtbot, monkeypatch):
    from aedrova.desktop import dots

    dialog, calls = removable_bud(editor, qtbot, monkeypatch)
    asked = []
    monkeypatch.setattr(dots, "confirm_action", lambda *args: asked.append(args) or False)
    dialog.remove.click()
    assert asked and not calls, "declining must not remove anything"
    monkeypatch.setattr(dots, "confirm_action", lambda *args: asked.append(args) or True)
    dialog.remove.click()
    assert calls == [{"workspace": "w", "dot": "bud-1", "version": 3}]
    assert not dialog.rows
    assert not dialog.isVisible(), "the form of the removed Bud was left on screen"
