"""Home replaces the old tab switch; the composer keeps its rules."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton
from test_connected import setup


def test_home_swaps_the_page_and_back(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.resize(1360, 860)
    qtbot.waitUntil(lambda: bool(window.channel.messages), timeout=8000)
    window.home_button.click()
    assert window.pages.currentWidget() is window.build_page
    assert window.top_tabs.isHidden()
    window.select_tab(0)
    assert window.pages.currentIndex() == 0
    assert not window.top_tabs.isHidden()


def test_mode_switch_opens_the_sidebar_and_home_is_its_build_side(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    assert not window.mode_switch.isHidden()
    assert window.sidebar.layout().indexOf(window.mode_switch) == 0
    assert window.home_button.accessibleName() == "Home"


def test_approval_choice_lives_on_the_build_page_not_the_channel_composer(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    assert window.composer.permissions.isHidden()
    assert window.thread_composer.permissions.isHidden()
    assert not window.build_composer.permissions.isHidden()


def test_choosing_a_channel_tab_returns_from_home(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.home_button.click()
    window.select_tab(2)
    assert window.pages.currentIndex() == 2


def test_session_rows_appear_after_a_hand_off_and_reopen_the_pane(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages), timeout=8000)
    monkeypatch.setattr(window, "start_agent_request", lambda text, composer=None: True)
    assert window.session_rows.isHidden()
    session = window.hand_off(window.channel.messages[0].id, "agent")
    assert not window.session_rows.isHidden()
    window.session_pane.close_session()
    window.session_rows.findChild(QPushButton, "SessionRow").click()
    assert not window.session_pane.isHidden()
    assert window.session_pane.session_id == session


def test_build_composer_is_the_channel_composer(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    composer = window.build_composer
    assert composer in window.all_composers()
    assert hasattr(composer, "models") and hasattr(composer, "editor")
    sent = []
    composer.submitted.connect(sent.append)
    window.home_button.click()
    composer.editor.setFocus()
    composer.editor.setPlainText("one")
    QTest.keyClick(composer.editor, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert sent == []


def test_home_lists_sessions_with_their_channel(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages), timeout=8000)
    monkeypatch.setattr(window, "start_agent_request", lambda text, composer=None: True)
    window.build_page.refresh()
    assert window.build_page.sessions.count() == 1  # the empty-state line
    window.hand_off(window.channel.messages[0].id, "agent")
    window.build_page.refresh()
    assert window.build_page.sessions.count() == 1
    card = window.build_page.sessions.itemAt(0).widget()
    assert card.objectName() == "SessionCard"


def test_home_search_filters_the_session_grid(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages), timeout=8000)
    monkeypatch.setattr(window, "start_agent_request", lambda text, composer=None: True)
    window.hand_off(window.channel.messages[0].id, "agent")
    page = window.build_page
    page.search.setText("zzz")
    assert page.sessions.itemAt(0).widget().objectName() != "SessionCard"
    page.search.setText("hel")
    assert page.sessions.itemAt(0).widget().objectName() == "SessionCard"
    page.list_button.click()
    assert page.list_button.isChecked() and not page.grid_button.isChecked()


def test_header_menu_names_the_open_workspace_page(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    assert window.top_tabs.more.text().startswith("Workspace")
    window.select_tab(2)
    assert window.top_tabs.more.text().startswith("Work")
    assert window.top_tabs.more.isChecked()
    window.select_tab(0)
    assert window.top_tabs.more.text().startswith("Workspace")
