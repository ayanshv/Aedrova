"""The deferred startup dashboard must not remain in release navigation."""

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMenu

from aedrova.desktop.window import AedrovaWindow


def test_pulse_is_not_exposed_and_primary_navigation_survives(qtbot, tmp_path):
    window = AedrovaWindow(settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(window)
    assert window.pages.count() == 6  # chat, four pages, Home
    assert not hasattr(window, "pulse_page")
    assert not hasattr(window, "open_pulse")
    for menu in window.menuBar().findChildren(QMenu):
        assert all("Pulse" not in action.text() for action in menu.actions())
    for i in range(5):
        window.select_tab(i)
        assert window.pages.currentIndex() == i
    for i in (0, 2, 1, 3, 4):
        window.tab_buttons[i].setChecked(True)
        assert window.pages.currentIndex() == i
        assert [tab.isChecked() for tab in window.tab_buttons] == [j == i for j in range(5)]
    window.set_theme("dark", persist=False)
    window.set_theme("light", persist=False)


def test_staging_launcher_rejects_production_fallback_and_private_keys():
    import importlib.util
    from pathlib import Path

    import pytest

    spec = importlib.util.spec_from_file_location(
        "staging_launcher", Path(__file__).parents[1] / "scripts/run_staging.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    validate = module.validate

    config = {
        "environment": "staging",
        "supabase_url": "https://stage-example.supabase.co",
        "supabase_publishable_key": "sb_publishable_fixturepublickey",
        "managed_origin": "https://stage-example.onrender.com",
        "connector_origin": "https://stage-connectors.onrender.com",
    }
    assert validate(config) == config
    for change in (
        {"supabase_url": "https://cpelagtufyocepnqcqqd.supabase.co"},
        {"supabase_url": "https://auth.aedrova.com"},
        {"managed_origin": "https://aedrova.com"},
        {"connector_origin": "https://aedrova-connectors.onrender.com"},
        {"supabase_publishable_key": "sb_secret_fixture"},
        {"environment": "production"},
        {"private_secret": "not-allowed"},
    ):
        with pytest.raises(ValueError):
            validate(config | change)


def test_reopening_account_leaves_old_creation_confirmation_before_network(
    qtbot, tmp_path, monkeypatch
):
    from test_connected import setup

    window, _ = setup(qtbot, tmp_path)
    account = window.account_dialog
    account.pages.setCurrentIndex(2)
    account.onboarding_steps.setCurrentIndex(4)
    monkeypatch.setattr(account, "refresh", lambda: None)
    window.show_account()
    assert account.pages.currentIndex() == 4
    window.show_account("manage")
    assert account.pages.currentIndex() == 1


def test_the_shipped_sign_in_address_is_the_production_custom_domain():
    import json
    from pathlib import Path

    path = Path(__file__).parents[1] / "src/aedrova/desktop/assets/public-config.json"
    assert json.loads(path.read_text())["supabase_url"] == "https://auth.aedrova.com"
