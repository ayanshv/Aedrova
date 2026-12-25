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


def test_header_menu_names_the_open_workspace_page(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    assert window.top_tabs.more.text().startswith("Workspace")
    window.select_tab(2)
    assert window.top_tabs.more.text().startswith("Work")
    assert window.top_tabs.more.isChecked()
    window.select_tab(0)
    assert window.top_tabs.more.text().startswith("Workspace")


def test_selected_mode_tab_is_a_pill_not_a_square(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.set_theme("dark", persist=False)
    window.resize(1500, 900)
    window.show()
    window.set_mode("build")
    qtbot.wait(100)
    tab = window.mode_switch.buttons["build"]
    shot = tab.grab().toImage()
    ratio = shot.devicePixelRatio()
    # A rounded tab leaves its corner unpainted, so the corner differs from its own outline.
    corner = shot.pixelColor(0, 0)
    top_edge = shot.pixelColor(int(tab.width() * ratio / 2), 0)
    assert corner != top_edge


def _in_sidebar(window, widget):
    from PySide6.QtCore import QPoint

    top_left = widget.mapTo(window.sidebar, QPoint(0, 0))
    return top_left.x(), top_left.y(), widget.width(), widget.height()


def _shown(window):
    window.resize(1948, 1130)
    window.show()


def test_mode_switch_matches_the_mock(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    _shown(window)
    qtbot.wait(100)
    assert _in_sidebar(window, window.mode_switch) == (16, 51, 232, 36)
    for tab in window.mode_switch.buttons.values():
        assert (tab.width(), tab.height()) == (113, 32)


def test_sidebar_rows_have_an_even_airy_pitch(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages), timeout=8000)
    _shown(window)
    qtbot.wait(150)
    rows = [
        window.nav_search_row,
        window.nav_threads_button,
        window.nav_meetings_button,
        window.nav_bud_button,
    ]
    tops = [_in_sidebar(window, row)[1] for row in rows]
    assert {row.height() for row in rows} == {38}
    assert {b - a for a, b in zip(tops, tops[1:], strict=False)} == {38}
    listing = window.channel_list
    assert listing.visualItemRect(listing.item(0)).height() == 38
    assert listing.item(0).text().startswith("# ") and "#  " not in listing.item(0).text()


def test_dark_composer_has_as_much_depth_as_light(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    composers = [window.composer, window.build_composer]
    window.set_theme("light", persist=False)
    qtbot.wait(50)
    light = [c.graphicsEffect().color().alpha() for c in composers]
    window.set_theme("dark", persist=False)
    qtbot.wait(50)
    dark = [c.graphicsEffect().color().alpha() for c in composers]
    # Black on near-black needs far more ink than black on white to read as the same lift.
    assert all(d >= 4 * pale for d, pale in zip(dark, light, strict=True)), (light, dark)


def test_one_bud_sits_with_the_other_sidebar_rows(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    _shown(window)
    qtbot.wait(100)
    bud = window.ai_team_section.personal_chat
    assert window.sidebar.layout().indexOf(bud) == (
        window.sidebar.layout().indexOf(window.nav_meetings_button) + 1
    )
    assert bud.isVisible()
    assert window.ai_team_section.isHidden()  # no "Buds" heading, "+" or workspace shelf


def test_build_page_has_no_buds_list(qtbot, tmp_path):
    from PySide6.QtWidgets import QLabel

    window, _ = setup(qtbot, tmp_path)
    window.set_mode("build")
    texts = [w.text() for w in window.build_page.findChildren(QLabel)]
    assert "Buds" not in texts and not any("No Buds yet" in t for t in texts)


def test_sign_in_button_is_full_height_and_rounded(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.show_account()
    button_ = window.account_dialog.email_submit
    qtbot.wait(100)
    button_.ensurePolished()
    assert button_.minimumSizeHint().height() >= 44


def test_agent_rows_have_room_to_breathe(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    runs = [{"id": str(n), "state": "completed", "task": f"task {n}", "updated": n} for n in (1, 2)]
    _shown(window)
    window.agent_runs.sync(runs)
    qtbot.wait(100)

    rows = window.agent_runs.findChildren(QPushButton, "AgentRunRow")
    first, second = sorted(rows, key=lambda r: r.y())
    assert first.height() == 38 and second.y() - first.y() == 38  # as channels
