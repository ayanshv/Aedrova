"""Design row 5: one Settings window, with Personal and Workspace groups."""

from PySide6.QtWidgets import QLabel, QPushButton
from test_connected import setup

from aedrova.desktop.preferences import SettingsDialog

PERSONAL = {"profile", "appearance", "messages", "privacy", "support", "about"}
TEAM = {"overview", "members", "agent", "history", "integrations", "billing"}


def opened(qtbot, tmp_path, monkeypatch, **kwargs):
    monkeypatch.setattr("aedrova.desktop.preferences.application_origin", lambda: "")
    window, _ = setup(qtbot, tmp_path)
    dialog = SettingsDialog(window, **kwargs)
    qtbot.addWidget(dialog)
    return window, dialog


def test_one_window_holds_both_groups_under_their_names(qtbot, tmp_path, monkeypatch):
    _, dialog = opened(qtbot, tmp_path, monkeypatch)
    headings = [
        label.text()
        for label in dialog.view.findChildren(QLabel)
        if label.parentWidget().objectName() == "SettingsSidebar"
    ]

    assert PERSONAL | TEAM <= set(dialog.view.pages)
    assert headings.index("Account") < headings.index("Workspace")
    assert dialog.windowTitle() == "Aedrova · Settings"
    assert dialog.view.sections.currentIndex() == dialog.view.pages["profile"]


def test_asking_for_workspace_settings_starts_at_the_workspace(qtbot, tmp_path, monkeypatch):
    _, dialog = opened(qtbot, tmp_path, monkeypatch, scope="workspace")

    assert dialog.view.sections.currentIndex() == dialog.view.pages["overview"]
    assert PERSONAL <= set(dialog.view.pages)


def test_the_sidebar_row_opens_the_same_window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("aedrova.desktop.preferences.application_origin", lambda: "")
    window, _ = setup(qtbot, tmp_path)

    window.workspace_settings_button.click()

    dialog = window.preferences_dialog
    assert dialog.isVisible()
    assert dialog.view.sections.currentIndex() == dialog.view.pages["overview"]


def test_channels_and_access_are_one_click_from_the_overview(qtbot, tmp_path, monkeypatch):
    window, dialog = opened(qtbot, tmp_path, monkeypatch, scope="workspace")
    asked = []
    monkeypatch.setattr(window, "show_account", asked.append)
    buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}

    buttons["Channels, invitations and access…"].click()

    assert asked == ["manage"]
    assert "Workspace settings" not in buttons  # no second window of the same name


def test_usage_is_only_requested_when_billing_is_looked_at(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    monkeypatch.setattr(
        "aedrova.desktop.preferences.application_origin", lambda: "https://staging.example"
    )
    queued = []
    monkeypatch.setattr(
        window.connected, "enqueue", lambda key, op, done, **kw: queued.append(key) or True
    )
    dialog = SettingsDialog(window)
    qtbot.addWidget(dialog)
    assert not queued

    dialog.view.buttons["billing"].click()
    dialog.view.buttons["profile"].click()
    dialog.view.buttons["billing"].click()

    assert [key[0] for key in queued] == ["managed-balance"]


def test_the_account_screen_no_longer_shares_the_name(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    titles = {
        label.text() for label in window.account_dialog.workspace_settings.findChildren(QLabel)
    }

    assert "Manage workspace" in titles and "Workspace settings" not in titles


def test_the_section_it_opens_at_is_in_view_in_the_sidebar(qtbot, tmp_path, monkeypatch):
    _, dialog = opened(qtbot, tmp_path, monkeypatch, scope="workspace")
    dialog.resize(820, 600)
    dialog.show()
    chosen = dialog.view.buttons["overview"]

    qtbot.waitUntil(lambda: chosen.visibleRegion().boundingRect().height() == chosen.height())
