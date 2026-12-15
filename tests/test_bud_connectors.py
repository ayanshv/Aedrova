"""Gallery hierarchy, actual connection handoff and credential-safe UI states."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from layout_checks import no_horizontal_overflow
from test_connected import setup

from aedrova.agents.managed import ServiceRefused
from aedrova.desktop.bud_connectors import ConnectorsDialog
from aedrova.desktop.theme import DARK, LIGHT, palette, stylesheet


@pytest.fixture
def gallery(qtbot, tmp_path, monkeypatch):
    window, service = setup(qtbot, tmp_path)
    providers = [
        dict(
            id=key,
            name=name,
            group=group,
            description=description,
            resource_hint=hint,
            available=True,
        )
        for key, name, group, description, hint in [
            ("github", "GitHub", "Code & delivery", "Repository changes", "owner/repository"),
            ("figma", "Figma", "Design & knowledge", "Design file context", "file key"),
            ("notion", "Notion", "Design & knowledge", "Shared page content", "page UUID"),
            ("stripe", "Stripe", "Finance", "Account balance", "acct_ account ID"),
            ("buffer", "Buffer", "Marketing", "Social channels", "organization"),
            ("search", "Web search", "Research", "Search results", "research topic"),
        ]
    ]
    rows = [
        dict(
            id="bud-1",
            workspace_id=window.workspace_id,
            version=1,
            status="Needs authorization",
            last_sync=0,
            shape="orb",
            color="#7AAEF5",
            name="Orbit",
            provider="github",
            resource="team/project",
            role="Designer",
            connections=[],
        )
    ]
    sent = []

    class API:
        def request(self, path, body=None, **kwargs):
            if path == "/api/buds/connectors":
                return {"providers": deepcopy(providers)}
            if path.startswith("/api/dots?"):
                return {"items": deepcopy(rows)}
            if path.startswith("/api/workspaces/") and body is None and not kwargs.get("method"):
                raise ServiceRefused("Not Found", 404)  # a server from before workspace routes
            sent.append((path, deepcopy(body)))
            if path.endswith("disconnect"):
                rows[0]["connections"] = []
                return {"disconnected": True, "provider_revoked": False}
            rows[0]["connections"].append(
                dict(
                    id="connection-1",
                    provider=body["provider"],
                    resource=body["resource"],
                    status="Connected",
                    version="connection-1",
                )
            )
            return {"connected": True, "id": "connection-1"}

    monkeypatch.setattr("aedrova.desktop.bud_connectors.client", lambda service: API())
    monkeypatch.setattr(
        ConnectorsDialog,
        "run",
        lambda self, operation, completed, **kwargs: completed(operation(service)),
    )
    dialog = ConnectorsDialog(window, "bud-1")
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog, sent, rows, providers


def test_gallery_hierarchy_filters_and_native_themes(gallery, qtbot):
    dialog, _, _, _ = gallery
    assert dialog.filter.currentData() == "designer"
    assert len(dialog.cards) == 2
    dialog.filter.setCurrentIndex(dialog.filter.findData("all"))
    assert len(dialog.cards) == 6
    dialog.filter.setCurrentIndex(dialog.filter.findData("designer"))
    assert {card.accessibleName() for card in dialog.cards} == {
        "View setup Figma",
        "View setup Notion",
    }
    dialog.search.setText("figma")
    assert len(dialog.cards) == 1
    for theme in [LIGHT, DARK]:
        dialog.setStyleSheet(stylesheet(theme))
        dialog.setPalette(palette(theme))
        dialog.resize(760, 680)
        qtbot.wait(30)
        assert dialog.columns == 2
        assert not dialog.grab().isNull()
        no_horizontal_overflow(qtbot, dialog.gallery)


def test_verify_flow_clears_password_and_reloads_real_connection(gallery):
    dialog, sent, rows, providers = gallery
    dialog.open_provider(next(p for p in providers if p["id"] == "figma"))
    dialog.connect_tool()
    assert not sent and "Add the resource" in dialog.status.text()
    dialog.resource.setText("designFile")
    dialog.credential.setText("private-token-fixture")
    dialog.connect_tool()
    assert sent[-1][0] == "/api/buds/connections"
    assert sent[-1][1]["dot"] == "bud-1"
    assert sent[-1][1]["credential"] == "private-token-fixture"
    assert dialog.credential.text() == ""
    assert "Connected" in dialog.status.text()
    assert dialog.pages.currentIndex() == 2
    assert dialog.success_heading.text() == "Figma is connected."
    assert "Orbit" in dialog.success_copy.text()
    assert len(rows[0]["connections"]) == 1
    dialog.disconnect_tool(rows[0]["connections"][0])
    assert "revoke Aedrova" in dialog.status.text()
    assert rows[0]["connections"] == []


def test_ai_rechecks_individual_connection_after_model_work():
    import json

    from aedrova.dots.client import recheck

    source = {"dot": "bud", "dot_version": 1, "connection_id": "c1", "connection_version": "c1"}
    context = SimpleNamespace(workspace_id="w", text=json.dumps({"dot_evidence": source}))
    api = SimpleNamespace(
        request=lambda path: {
            "items": [dict(id="bud", status="Connected", version=1, connections=[])]
        }
    )
    with pytest.raises(PermissionError, match="Connector access changed"):
        recheck(api, context)
    api.request = lambda path: {
        "items": [
            dict(
                id="bud",
                status="Connected",
                version=1,
                connections=[dict(id="c1", status="Connected", version="c1")],
            )
        ]
    }
    recheck(api, context)


@pytest.mark.parametrize(
    "role", ["builder", "designer", "marketing", "finance", "research", "product"]
)
def test_selected_bud_defaults_to_role_tools(gallery, role):
    from aedrova.dots.roles import recommendation_set

    dialog, _, rows, _ = gallery
    rows[0]["role"] = role
    dialog.refresh()
    assert dialog.filter.currentData() == role
    assert all(card.property("providerAvailable") for card in dialog.cards)
    expected = {p["name"] for p in dialog.providers if p["id"] in recommendation_set(role)}
    assert {card.accessibleName().removeprefix("View setup ") for card in dialog.cards} == expected
    dialog.filter.setCurrentIndex(dialog.filter.findData("all"))
    dialog.refresh()
    assert dialog.filter.currentData() == "all"


def test_confirmation_stays_inline_and_readable_in_both_themes(gallery, qtbot, tmp_path):
    dialog, _, _, providers = gallery
    dialog.rows[0]["connections"] = [
        dict(id="verified", provider=providers[1]["id"], resource="file", status="Connected")
    ]
    dialog.open_provider(providers[1])
    for theme in (LIGHT, DARK):
        dialog.setStyleSheet(stylesheet(theme))
        dialog.setPalette(palette(theme))
        dialog.resize(1000, 760)
        dialog.show_confirmation(providers[1], "bud-1")
        qtbot.wait(20)
        assert not dialog.success_bud.isWindow()
        assert dialog.success_bud.isVisible()
        assert dialog.success_heading.geometry().bottom() < dialog.pages.height()
        assert dialog.success_copy.geometry().bottom() < dialog.pages.height()
        assert dialog.grab().save(str(tmp_path / ("confirmation-" + theme.name + ".png")))


def test_resource_lookup_help_covers_every_supported_connector(gallery):
    from aedrova.desktop.bud_connectors import HELP, RESOURCE_HELP

    assert RESOURCE_HELP.keys() == HELP.keys()
    dialog, _, _, providers = gallery
    for provider in providers:
        dialog.open_provider(provider)
        assert dialog.resource_help.text()
        assert (
            "Paste" in dialog.resource_help.text()
            if provider["id"] in {"github", "figma", "notion"}
            else dialog.resource_help.text() == RESOURCE_HELP[provider["id"]]
        )
    supabase = {
        **providers[0],
        "id": "supabase",
        "name": "Supabase",
        "oauth_supported": True,
        "oauth_available": False,
        "oauth_setup_hint": "Supabase requires an HTTPS callback.",
    }
    dialog.open_provider(supabase)
    assert "Paste your Supabase dashboard project link" in dialog.resource_help.text()
    assert "not available yet" in dialog.oauth_hint.text()
    assert "token" not in dialog.oauth_hint.text()
    assert not dialog.oauth.isEnabled()


@pytest.mark.parametrize(
    "provider,url,expected",
    [
        ("github", "https://github.com/team/project/tree/main", "team/project"),
        ("figma", "https://www.figma.com/design/abc123/My-file", "abc123"),
        ("supabase", "https://supabase.com/dashboard/project/abcdefgh/settings", "abcdefgh"),
        (
            "notion",
            "https://www.notion.so/My-page-0123456789abcdef0123456789abcdef?source=copy",
            "0123456789abcdef0123456789abcdef",
        ),
    ],
)
def test_resource_links_preserve_exact_scope(provider, url, expected):
    from aedrova.desktop.bud_connectors import normalize_resource

    assert normalize_resource(provider, url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com.evil.test/team/project",
        "http://github.com/team/project",
        "https://token@github.com/team/project",
    ],
)
def test_resource_links_reject_foreign_hosts_and_credentials(url):
    from aedrova.desktop.bud_connectors import normalize_resource

    with pytest.raises(ValueError):
        normalize_resource("github", url)


@pytest.mark.parametrize("provider_id", ["github", "notion", "figma", "buffer"])
def test_account_sign_in_requires_no_id_or_token(gallery, monkeypatch, provider_id):
    dialog, _, _, providers = gallery
    provider = next(p for p in providers if p["id"] == provider_id)
    provider.update(oauth_available=True, oauth_supported=True, permissions="Read-only")
    dialog.open_provider(provider)
    assert not dialog.resource.isVisible() and not dialog.credential.isVisible()
    calls = []
    state, origin = "a" * 43, "https://connections.test"
    monkeypatch.setattr("aedrova.desktop.bud_connectors.connector_origin", lambda: origin)
    monkeypatch.setattr("aedrova.desktop.bud_connectors.QDesktopServices.openUrl", lambda url: True)

    class API:
        def request(self, path, body=None):
            calls.append((path, body))
            return {"state": state, "url": origin + "/buds/authorize/" + state}

    monkeypatch.setattr("aedrova.desktop.bud_connectors.client", lambda _: API())
    dialog.connect_oauth()
    assert calls[0][1]["resource"] == ""
    assert "credential" not in calls[0][1]


def test_authorized_account_picker_connects_only_selected_resource(gallery, monkeypatch):
    dialog, _, _, providers = gallery
    provider = {
        **providers[0],
        "oauth_available": True,
        "oauth_supported": True,
        "permissions": "Read-only",
    }
    dialog.open_provider(provider)
    dialog.oauth_state = "a" * 43
    import time

    dialog.oauth_deadline = time.monotonic() + 600
    calls = []

    class API:
        def request(self, path, body=None):
            calls.append((path, body))
            if path.startswith("/api/buds/oauth/status"):
                return {
                    "status": "choose_resource",
                    "resources": [{"id": "team/app", "name": "Team app"}],
                    "requires_link": False,
                }
            return {"id": "verified"}

    monkeypatch.setattr("aedrova.desktop.bud_connectors.client", lambda _: API())
    dialog.poll_oauth()
    assert dialog.pages.currentIndex() == 3
    assert dialog.resource_picker.itemText(1) == "Team app"
    dialog.select_oauth_resource()
    assert len(calls) == 1
    dialog.resource_picker.setCurrentIndex(1)
    confirmed = []
    monkeypatch.setattr(dialog, "refresh", lambda *, on_loaded: confirmed.append(True))
    dialog.select_oauth_resource()
    assert calls[-1][1] == {"state": "a" * 43, "resource": "team/app"}
    assert not dialog.oauth_state and confirmed


def test_managed_search_uses_topic_only_without_tokens_or_browser(gallery, monkeypatch):
    dialog, _, rows, providers = gallery
    provider = next(p for p in providers if p["id"] == "search")
    provider.update(managed_available=True, oauth_supported=False, oauth_available=False)
    dialog.open_provider(provider)
    assert dialog.oauth.isVisible() and dialog.oauth.isEnabled()
    assert dialog.oauth.text() == "Enable web search"
    assert not dialog.credential.isVisible()
    monkeypatch.setattr(
        "aedrova.desktop.bud_connectors.QDesktopServices.openUrl",
        lambda *_: pytest.fail("Managed search must not open external login"),
    )
    dialog.connect_oauth()
    assert dialog.pages.currentIndex() == 3
    assert not dialog.resource_picker.isVisible()
    assert dialog.selection_link.isVisible()
    sent = []

    class API:
        def request(self, path, body):
            sent.append((path, body))
            return {"connected": True}

    monkeypatch.setattr("aedrova.desktop.bud_connectors.client", lambda *_: API())
    monkeypatch.setattr(dialog, "refresh", lambda **kwargs: None)
    dialog.selection_link.setText("launch research")
    dialog.select_oauth_resource()
    assert sent[0][0] == "/api/buds/connections/search"
    assert set(sent[0][1]) == {"workspace", "dot", "topic", "hours"}
    assert sent[0][1]["topic"] == "launch research"


def test_success_content_never_overlaps_when_height_is_constrained(gallery, qtbot):
    dialog, _, _, providers = gallery
    dialog.setMinimumSize(0, 0)
    dialog.resize(900, 460)
    dialog.show_confirmation(providers[0], "bud-1")
    qtbot.wait(50)
    bud = dialog.success_bud.geometry()
    heading = dialog.success_heading.geometry()
    copy = dialog.success_copy.geometry()
    assert bud.bottom() < heading.top()
    assert heading.bottom() < copy.top()
    assert dialog.success_scroll.verticalScrollBar().maximum() > 0
    dialog.resize(900, 800)
    qtbot.wait(50)
    dialog.grab().save("work/connector-confirmation-fixed.png")


def test_failed_oauth_poll_restores_login_action(gallery):
    dialog, _, _, providers = gallery
    provider = dict(providers[0], oauth_available=True)
    dialog.open_provider(provider)
    dialog.oauth_state = "pending-state"
    dialog.oauth_timer.start()
    dialog.request_failed()
    assert not dialog.oauth_state and not dialog.oauth_timer.isActive()
    assert dialog.oauth.text() == "Connect your account"
    assert dialog.oauth.isEnabled()


@pytest.mark.parametrize("theme", [LIGHT, DARK])
def test_loading_spinner_is_centered_visible_and_themed(gallery, qtbot, theme):
    dialog, _, _, _ = gallery
    dialog.setPalette(palette(theme))
    dialog.setStyleSheet(stylesheet(theme))
    dialog.pending = True
    dialog.update_controls()
    overlay, spinner = dialog.loading_overlay, dialog.loading_spinner
    qtbot.waitUntil(lambda: overlay.isVisible() and spinner.timer.isActive())
    assert overlay.geometry() == dialog.pages.rect()
    center = spinner.mapTo(overlay, spinner.rect().center())
    assert abs(center.x() - overlay.rect().center().x()) <= 1
    assert abs(center.y() - overlay.rect().center().y()) <= 1
    from PySide6.QtGui import QPalette

    colors = spinner.window().palette()
    assert (
        abs(
            colors.color(QPalette.ColorRole.Text).lightness()
            - colors.color(QPalette.ColorRole.Base).lightness()
        )
        > 150
    )
    assert not dialog.status.isVisible()
    dialog.resize(900, 700)
    qtbot.waitUntil(lambda: overlay.geometry() == dialog.pages.rect())
    dialog.pending = False
    dialog.update_controls()
    assert overlay.isHidden() and not spinner.timer.isActive()
    assert dialog.status.isVisible()


def test_web_search_description_is_provider_neutral():
    from aedrova.desktop.bud_connectors import connector_description

    assert connector_description({"id": "search", "description": "Brave Search results"}) == (
        "Live web research with clickable sources · Uses your team's AI allowance"
    )
    assert connector_description({"id": "github", "description": "Repository changes"}) == (
        "Repository changes"
    )


RETIRED = ("instagram", "tiktok")


def test_no_retired_providers_in_roles():
    from aedrova.dots.roles import NAMES, ROLES, SOURCE_SCOPE, recommendation_set

    for key in RETIRED:
        assert key not in NAMES and key not in SOURCE_SCOPE
        assert all(key not in recommendation_set(role) for role in ROLES)


def test_no_retired_providers_in_desktop_surfaces():
    from aedrova.agents.tool_calls import PROVIDERS
    from aedrova.desktop import bud_connectors, bud_intro_copy, connector_icons

    tables = (
        connector_icons.COLORS,
        bud_connectors.HELP,
        bud_connectors.RESOURCE_HELP,
        bud_connectors.GLYPHS,
        bud_intro_copy._REASONS,
        PROVIDERS,
    )
    for key in RETIRED:
        assert all(key not in table for table in tables)
        assert not (connector_icons.ASSETS / (key + ".svg")).exists()


def test_a_provider_without_local_help_still_opens(gallery):
    dialog, _, _, providers = gallery
    provider = {**providers[0], "id": "tiktok", "name": "TikTok"}
    dialog.open_provider(provider)
    assert dialog.detail_heading.text() == "TikTok"
    assert dialog.resource_help.text() == ""
    assert not dialog.detail_icon.pixmap().isNull()  # a plain lettermark, never a blank tile


# Workspace connections: one connection per workspace, grouped by what each Bud does.

GUEST = "Guests can't manage workspace tools."


def entry(key, name, kind, roles, **extra):
    return dict(
        id=key,
        name=name,
        group="Tools",
        description=name + " details",
        resource_hint="",
        available=True,
        kind=kind,
        roles=roles,
        home="",
        consent="Connect "
        + name
        + " to this workspace. Buds that work with "
        + name
        + " can use it.",
        oauth_supported=kind != "browser",
        oauth_available=True,
        **extra,
    )


@pytest.fixture
def workspace(qtbot, tmp_path, monkeypatch):
    window, service = setup(qtbot, tmp_path)
    providers = [
        entry("github", "GitHub", "native", {"builder": True, "product": False}),
        entry("linear", "Linear", "mcp", {"product": True, "builder": True}),
        entry("figma", "Figma", "native", {"designer": True, "builder": False}),
        entry("stripe", "Stripe", "native", {"finance": True}),
        entry("sketch", "Sketch", "browser", {"designer": True}),
        # A browser tool never offers sign-in, even if a server says it could.
        entry("loom", "Loom", "browser", {"designer": True, "product": True}),
        entry("gusto", "Gusto", "browser", {"finance": True}),
    ]
    rows = [
        dict(
            id=bud,
            workspace_id=window.workspace_id,
            version=1,
            status="Connected",
            last_sync=0,
            shape="orb",
            color="#7AAEF5",
            name=name,
            provider="github",
            resource="team/project",
            role=role,
            connections=[],
        )
        for bud, name, role in (("bud-1", "Orbit", "Builder"), ("bud-2", "Pixel", "Designer"))
    ]
    items = [
        dict(
            id="connection-1",
            provider="github",
            resource="team/project",
            status="Connected",
            kind="oauth",
            version="connection-1",
            connected_by_me=False,
            can_disconnect=False,
        )
    ]
    state = {"error": None, "off": {}, "features": {"tasks": True}, "google": None}
    sent = []

    class API:
        origin = "https://aedrova.test"

        def request(self, path, body=None, **kwargs):
            method = kwargs.get("method") or ("GET" if body is None else "POST")
            if path == "/api/buds/connectors":
                return {"providers": deepcopy(providers)}
            if path == "/api/buds/features":
                return deepcopy(state["features"])
            if path.startswith("/api/buds/google/status?"):
                if isinstance(state["google"], Exception):
                    raise state["google"]
                if state["google"] is None:
                    raise ServiceRefused("Not Found", 404)
                return deepcopy(state["google"])
            if path.startswith("/api/dots?"):
                return {"items": deepcopy(rows)}
            if method == "GET" and path.endswith("/connections"):
                if state["error"]:
                    raise state["error"]
                return {"items": deepcopy(items)}
            if method == "GET" and path.endswith("/tools"):
                bud = path.split("/buds/", 1)[1].split("/", 1)[0]
                return {"off": sorted(state["off"].get(bud, ()))}
            sent.append((method, path, deepcopy(body)))
            if method == "DELETE":
                items[:] = [i for i in items if not path.endswith("/" + i["id"])]
                return {"disconnected": True}
            if method == "PUT":
                bud, provider = path.split("/buds/", 1)[1].split("/tools/")
                (
                    state["off"].setdefault(bud, set()).add
                    if body["off"]
                    else state["off"].setdefault(bud, set()).discard
                )(provider)
                return {"provider": provider, "off": body["off"]}
            items.append(
                dict(
                    id="connection-2",
                    provider=body["provider"],
                    resource=body["resource"],
                    status="Connected",
                    kind="browser",
                    version="connection-2",
                    connected_by_me=True,
                    can_disconnect=True,
                )
            )
            return {"connected": True, "id": "connection-2"}

    def run(self, operation, completed, **kwargs):
        # Errors take the dialog's recovery path, as DotDialog.run does.
        try:
            value = operation(service)
        except RuntimeError as error:
            self.status.setText(str(error))
            self.request_failed()
            return
        completed(value)

    monkeypatch.setattr("aedrova.desktop.bud_connectors.client", lambda service: API())
    monkeypatch.setattr(ConnectorsDialog, "run", run)
    dialog = ConnectorsDialog(window, "bud-2")
    qtbot.addWidget(dialog)
    dialog.show()
    return SimpleNamespace(
        dialog=dialog,
        sent=sent,
        rows=rows,
        items=items,
        providers=providers,
        state=state,
        window=window,
        qtbot=qtbot,
    )


def card_ids(dialog):
    return [card.property("provider") for card in dialog.cards]


def test_gallery_groups_by_what_the_bud_does(workspace):
    dialog = workspace.dialog
    assert dialog.filter.currentData() == "designer"
    assert [(title, ids) for title, ids in dialog.sections] == [
        ("Recommended for Designer", ["figma"]),
        ("Uses your browser", ["sketch", "loom"]),
    ]
    dialog.bud.setCurrentIndex(dialog.bud.findData("bud-1"))
    assert dialog.sections == [
        ("Recommended for Navigator", ["github", "linear"]),
        ("Also works with Navigator", ["figma"]),
    ]
    dialog.filter.setCurrentIndex(dialog.filter.findData("all"))
    titles = [title for title, _ in dialog.sections]
    assert titles[:2] == ["Recommended for Navigator", "Also works with Navigator"]
    assert sorted(id for _, ids in dialog.sections for id in ids) == sorted(
        p["id"] for p in workspace.providers
    )


def test_browser_card_adds_without_sign_in_or_secret(workspace):
    dialog, sent = workspace.dialog, workspace.sent
    loom = next(p for p in workspace.providers if p["id"] == "loom")
    copy = "Your Bud uses Loom in your browser while Aedrova is open. You sign in yourself."
    card = next(c for c in dialog.card_frames if c.property("provider") == "loom")
    from PySide6.QtWidgets import QLabel

    assert copy in [w.text() for w in card.findChildren(QLabel)]
    dialog.open_provider(loom)
    assert dialog.detail_copy.text() == copy
    assert dialog.access_note.text().startswith(loom["consent"])
    assert dialog.oauth.text() == "Add to workspace"
    assert "Sign in" not in dialog.oauth_hint.text() or dialog.oauth_hint.isHidden()
    assert not dialog.credential.isVisible() and not dialog.resource.isVisible()
    dialog.connection_action()
    assert sent[-1] == (
        "POST",
        "/api/workspaces/" + dialog.workspace + "/connections",
        {"provider": "loom", "resource": "browser", "credential": "", "hours": 2160},
    )


def test_workspace_connection_shows_on_every_bud_it_fits(workspace):
    dialog = workspace.dialog
    dialog.filter.setCurrentIndex(dialog.filter.findData("all"))
    for bud in ("bud-1", "bud-2"):
        dialog.bud.setCurrentIndex(dialog.bud.findData(bud))
        dialog.filter.setCurrentIndex(dialog.filter.findData("all"))
        assert dialog.card_state("github") == "Connected for the workspace"
        assert dialog.card_state("figma") != "Connected for the workspace"
    dialog.bud.setCurrentIndex(dialog.bud.findData("bud-1"))
    assert dialog.switches["github"].text() == "Use with this Bud"
    assert dialog.switches["github"].isChecked()
    dialog.bud.setCurrentIndex(dialog.bud.findData("bud-2"))
    dialog.filter.setCurrentIndex(dialog.filter.findData("all"))
    assert "github" not in dialog.switches  # GitHub is not a Designer tool


def test_off_switch_calls_the_put_route(workspace):
    dialog, sent = workspace.dialog, workspace.sent
    dialog.bud.setCurrentIndex(dialog.bud.findData("bud-1"))
    dialog.switches["github"].click()
    assert sent[-1] == (
        "PUT",
        "/api/workspaces/" + dialog.workspace + "/buds/bud-1/tools/github",
        {"off": True},
    )
    dialog.rebuild_gallery()
    assert not dialog.switches["github"].isChecked()
    dialog.switches["github"].click()
    assert sent[-1][2] == {"off": False}
    assert dialog.switches["github"].isChecked()


def test_disconnect_only_for_who_may_disconnect(workspace):
    from PySide6.QtWidgets import QPushButton

    dialog, items = workspace.dialog, workspace.items
    github = next(p for p in workspace.providers if p["id"] == "github")
    dialog.bud.setCurrentIndex(dialog.bud.findData("bud-1"))
    dialog.open_provider(github)
    dialog.connection_action()
    assert dialog.pages.currentIndex() == 4
    texts = [b.text() for b in dialog.existing.findChildren(QPushButton)]
    assert "Disconnect" not in texts
    items[0]["can_disconnect"] = True
    dialog.refresh()
    dialog.refresh_existing()
    buttons = [b for b in dialog.existing.findChildren(QPushButton) if b.text() == "Disconnect"]
    assert len(buttons) == 1
    buttons[0].click()
    assert workspace.sent[-1][:2] == (
        "DELETE",
        "/api/workspaces/" + dialog.workspace + "/connections/connection-1",
    )
    assert dialog.card_state("github") != "Connected for the workspace"


def test_guests_see_the_workspace_tools_copy(workspace):
    dialog = workspace.dialog
    workspace.state["error"] = ServiceRefused(GUEST, 403)
    dialog.refresh()
    assert dialog.status.text() == GUEST
    assert not any(card.isEnabled() for card in dialog.cards)


def test_old_servers_without_roles_fall_back_to_local_sets():
    from aedrova.dots.roles import ROLES, role_groups

    old = [{"id": key, "name": key} for key in ("github", "vercel", "figma", "stripe")]
    recommended, also, browser = role_groups("builder", old)
    _, core, additional = ROLES["builder"]
    assert [p["id"] for p in recommended] == [k for k in ("github",) if k in core]
    assert [p["id"] for p in also] == ["vercel"] and "vercel" in additional
    assert browser == []
    new = [{"id": "github", "name": "GitHub", "kind": "native", "roles": {"designer": False}}]
    assert role_groups("builder", new) == ([], [], [])
    assert [p["id"] for p in role_groups("designer", new)[1]] == ["github"]


def test_every_gallery_provider_has_resource_help_or_needs_none():
    from aedrova.desktop.bud_connectors import NO_RESOURCE_HELP, RESOURCE_HELP
    from aedrova.desktop.connector_icons import COLORS

    gallery = set(COLORS) - {"codex", "claude_code"}  # coding providers are not connectors
    assert not NO_RESOURCE_HELP & RESOURCE_HELP.keys()
    assert all(key in RESOURCE_HELP or key in NO_RESOURCE_HELP for key in gallery)


BROWSER_TOOLS = (
    "adobe_cc",
    "sketch",
    "loom",
    "linkedin",
    "hootsuite",
    "gusto",
    "jirav",
    "google_scholar",
    "pitchbook",
    "statista",
    "g2",
    "similarweb",
    "exploding_topics",
    "usertesting",
)


@pytest.mark.parametrize("provider", ("linear", *BROWSER_TOOLS))
def test_linear_and_browser_tools_have_local_icons(qtbot, provider):
    from aedrova.desktop.connector_icons import ASSETS, connector_pixmap

    assert (ASSETS / (provider + ".svg")).exists()
    assert not connector_pixmap(provider).isNull()


def test_unknown_provider_gets_a_lettermark(qtbot):
    from aedrova.desktop.connector_icons import connector_pixmap

    assert connector_pixmap("acme").isNull()
    assert not connector_pixmap("acme", name="Acme").isNull()


def disconnect_buttons(dialog):
    from PySide6.QtWidgets import QPushButton

    return [b for b in dialog.existing.findChildren(QPushButton) if b.text() == "Disconnect"]


def test_a_failing_listing_is_reported_not_taken_for_an_old_server(workspace):
    dialog = workspace.dialog
    dialog.bud.setCurrentIndex(dialog.bud.findData("bud-1"))
    workspace.state["error"] = ServiceRefused("The connector service is down.", 503)
    dialog.refresh()
    assert dialog.status.text() == "The connector service is down."
    assert dialog.workspace_items is not None  # still the last list the service gave
    dialog.open_provider(next(p for p in workspace.providers if p["id"] == "github"))
    assert not disconnect_buttons(dialog)
    # A fresh dialog whose listing fails shows the error and offers no Disconnect either.
    workspace.rows[0]["connections"] = [dict(workspace.items[0])]
    fresh = ConnectorsDialog(workspace.window, "bud-1")
    workspace.qtbot.addWidget(fresh)
    assert fresh.status.text() == "The connector service is down."
    fresh.open_provider(next(p for p in workspace.providers if p["id"] == "github"))
    assert not disconnect_buttons(fresh)


def test_disconnect_needs_can_disconnect_from_a_new_server(workspace):
    dialog = workspace.dialog
    del workspace.items[0]["can_disconnect"]
    dialog.refresh()
    dialog.open_provider(next(p for p in workspace.providers if p["id"] == "github"))
    assert not disconnect_buttons(dialog)


def test_switch_reads_the_servers_off_list_in_a_fresh_dialog(workspace):
    workspace.state["off"]["bud-1"] = {"github"}
    workspace.items.append(dict(workspace.items[0], id="connection-3", provider="figma"))
    workspace.window.bud_tools_off = {}  # a fresh app session
    fresh = ConnectorsDialog(workspace.window, "bud-1")
    workspace.qtbot.addWidget(fresh)
    assert not fresh.switches["github"].isChecked()
    # Moving to another Bud reads that Bud's list.
    workspace.state["off"]["bud-2"] = {"figma"}
    fresh.bud.setCurrentIndex(fresh.bud.findData("bud-2"))
    assert not fresh.switches["figma"].isChecked()


def test_old_servers_show_no_bud_switch(gallery):
    dialog, _, rows, _ = gallery
    rows[0]["connections"] = [
        dict(id="c1", provider="figma", resource="file", status="Connected", version="c1")
    ]
    dialog.refresh()
    assert dialog.workspace_items is None
    assert dialog.card_state("figma") == "Connected for the workspace"
    assert dialog.switches == {}


def test_a_declined_switch_request_shows_the_old_state(workspace, monkeypatch):
    dialog = workspace.dialog
    dialog.bud.setCurrentIndex(dialog.bud.findData("bud-1"))
    monkeypatch.setattr(dialog, "run", lambda operation, completed, **kwargs: None)
    dialog.switches["github"].click()
    assert dialog.pending_switch is None
    assert dialog.switches["github"].isChecked()


def test_adding_a_browser_tool_does_not_claim_verified_access(workspace):
    dialog = workspace.dialog
    dialog.open_provider(next(p for p in workspace.providers if p["id"] == "sketch"))
    dialog.connection_action()
    assert dialog.pages.currentIndex() == 2
    assert dialog.status.text() == (
        "Added. Your Bud will use it in your browser while Aedrova is open."
    )


# Google: add files and pick the Bud folder from the workspace connection row.

GOOGLE_STATUS = {
    "connected": True,
    "connector_user": "u",
    "connector_email": "me@example.com",
    "can_pick": True,
    "folder": {"id": "folder-1", "name": "Team docs"},
}


@pytest.fixture
def google(workspace, monkeypatch):
    workspace.providers.append(
        entry("google", "Google Docs, Slides and Sheets", "native", {"product": True})
    )
    workspace.items.append(
        dict(
            id="connection-google",
            provider="google",
            resource="me@example.com",
            status="Connected",
            kind="oauth",
            version="connection-google",
            connected_by_me=True,
            can_disconnect=True,
        )
    )
    workspace.state["features"] = {"tasks": True, "google_docs": True}
    workspace.state["google"] = deepcopy(GOOGLE_STATUS)
    opened = []
    monkeypatch.setattr(
        "aedrova.desktop.bud_connectors.QDesktopServices.openUrl",
        lambda url: opened.append(url.toString()) or True,
    )
    # The shared fixture's workspace id is "w"; the task client only takes UUIDs.
    monkeypatch.setattr("aedrova.dots.tasks._id", str)
    workspace.opened = opened
    return workspace


def open_google(workspace):
    dialog = workspace.dialog
    dialog.refresh()
    dialog.open_provider(next(p for p in workspace.providers if p["id"] == "google"))
    workspace.qtbot.waitUntil(lambda: not dialog.google_calls)
    return dialog


def google_buttons(dialog):
    from PySide6.QtWidgets import QPushButton

    return {
        b.text(): b
        for b in dialog.existing.findChildren(QPushButton)
        if b.text() != "Disconnect" and not b.isHidden()
    }


def google_texts(dialog):
    from PySide6.QtWidgets import QLabel

    return [w.text() for w in dialog.existing.findChildren(QLabel) if not w.isHidden()]


def test_the_connector_adds_files_and_changes_the_bud_folder(google):
    dialog = open_google(google)
    buttons = google_buttons(dialog)
    assert set(buttons) == {"Add files from Google", "Bud folder: Team docs"}
    buttons["Add files from Google"].click()
    buttons["Bud folder: Team docs"].click()
    query = "workspace=" + dialog.workspace
    assert google.opened == [
        "https://aedrova.test/buds/google/picker?" + query + "&mode=files",
        "https://aedrova.test/buds/google/picker?" + query + "&mode=folder",
    ]
    assert not any(t.startswith("Ask ") for t in google_texts(dialog))


def test_an_admin_without_a_folder_is_asked_to_pick_one(google):
    google.state["google"].update(connector_user="someone-else", folder=None)
    dialog = open_google(google)
    assert set(google_buttons(dialog)) == {"Add files from Google", "Pick a folder for Bud files"}
    google_buttons(dialog)["Pick a folder for Bud files"].click()
    assert google.opened[-1].endswith("&mode=folder")


def test_a_member_is_told_who_can_add_files(google):
    google.state["google"].update(connector_user="u2", can_pick=False)
    snapshot = google.window.account_dialog.snapshot
    snapshot["directory"] = [
        {"workspace_id": "other", "user_id": "u2", "display_name": "Someone Else"},
        {"workspace_id": "w", "user_id": "u2", "display_name": "Maya Chen"},
    ]
    dialog = open_google(google)
    assert google_buttons(dialog) == {}
    assert "Ask Maya Chen to add files from Google." in google_texts(dialog)
    # Someone the workspace no longer lists is named by their Google email.
    snapshot["directory"] = []
    dialog = open_google(google)
    assert "Ask me@example.com to add files from Google." in google_texts(dialog)
    assert google.opened == []


@pytest.mark.parametrize(
    "features, status",
    [
        ({"tasks": True, "google_docs": False}, GOOGLE_STATUS),  # the feature is off
        ({"tasks": True}, GOOGLE_STATUS),  # a website from before Google
        ({"tasks": True, "google_docs": True}, None),  # status route 404
        ({"tasks": True, "google_docs": True}, ServiceRefused("Down", 503)),
        ({"tasks": True, "google_docs": True}, dict(GOOGLE_STATUS, connected=False)),
    ],
)
def test_nothing_google_shows_when_off_or_unreadable(google, features, status):
    google.state["features"] = features
    google.state["google"] = deepcopy(status) if isinstance(status, dict) else status
    dialog = open_google(google)
    assert google_buttons(dialog) == {}
    assert not any("Google" in t for t in google_texts(dialog))
    assert dialog.status.text() != "Down"  # no error for a row that stays as it was
