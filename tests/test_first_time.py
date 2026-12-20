"""Design row 7: a findable sidebar, empty screens with a spot, and rare first-time moments."""

import pytest
from PySide6.QtWidgets import QApplication
from test_connected import setup

from aedrova.desktop import empty_state, first_time
from aedrova.desktop.brand import BrandMark
from aedrova.desktop.empty_state import EmptySpot
from aedrova.desktop.execution import execution_queue
from aedrova.desktop.onboarding_art import Confetti


@pytest.fixture(autouse=True)
def fresh(qapp):
    before = QApplication.instance().property("reduceMotion")
    QApplication.instance().setProperty("reduceMotion", False)
    empty_state.SEEN.clear()
    yield
    QApplication.instance().setProperty("reduceMotion", before)


def shown(qtbot, tmp_path):
    window, service = setup(qtbot, tmp_path)
    window.set_reduced_motion(False)
    window.resize(1300, 820)
    window.show()
    qtbot.wait(60)
    return window, service


# -- sidebar ------------------------------------------------------------------------
def test_one_bud_control_offers_personal_and_workspace_setup(qtbot, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(
        "aedrova.desktop.dots.open_dots", lambda window, *, new=False: opened.append(new)
    )
    window, _ = shown(qtbot, tmp_path)
    section = window.ai_team_section
    section.sync([], "w")

    assert section.add_button.isVisible() and not section.habitat.isVisible()
    assert section.personal_chat.isHidden() and section.legacy.isHidden()
    section.add_button.click()
    assert section.add_menu.isVisible()
    personal, shared = section.add_menu.actions()
    assert (personal.text(), shared.text()) == ("Personal Bud", "Workspace Bud")
    shared.trigger()
    section.add_menu.close()
    assert opened == [True]


def test_workspace_tools_follow_conversations(qtbot, tmp_path):
    window, _ = shown(qtbot, tmp_path)
    toggle = window.workspace_tools_toggle

    assert toggle.objectName() == "SidebarRow" and not toggle.icon().isNull()
    assert toggle.parentWidget() is window.workspace_quick_actions

    def top(widget):
        return widget.mapTo(window, widget.rect().topLeft()).y()

    assert top(window.build_history) < top(window.ai_team_section) < top(window.channel_list)
    assert top(window.channel_list) < top(toggle)
    assert window.invite_teammates_button.isHidden()  # now in the workspace menu
    assert window.workspace_settings_button.isHidden()
    toggle.click()
    assert window.workspace_tools.isVisible()


# -- empty screens ------------------------------------------------------------------
def test_an_empty_channel_keeps_the_logo_and_its_line(qtbot, tmp_path):
    window, service = shown(qtbot, tmp_path)
    service.message_page = lambda *a, **k: []
    window.connected.cache.clear()
    window._load_channel()
    window.connected.cache["c"] = {}
    window.connected.render_local_messages()
    mark = window.empty_mark

    assert mark.isVisible() and mark.width() == 76 and isinstance(mark, BrandMark)
    assert window.empty_heading.text() == "Every good idea starts\nwith a conversation."
    assert window.empty_heading.property("role") == "heading"
    assert window.empty_line.text() == "Start the conversation. Send your first message."
    qtbot.waitUntil(lambda: mark.graphicsEffect() is None, timeout=3000)  # eased in

    window.message_stack.setCurrentIndex(0)
    window.message_stack.setCurrentIndex(1)
    assert mark.graphicsEffect() is None  # never replays


def test_reduced_motion_shows_the_spot_at_rest(qtbot):
    QApplication.instance().setProperty("reduceMotion", True)
    spot = EmptySpot("anything")
    qtbot.addWidget(spot)
    spot.show()

    assert spot.time == 0 and spot.graphicsEffect() is None


def test_no_builds_and_no_files_show_the_spot(qtbot, tmp_path, monkeypatch):
    window, _ = shown(qtbot, tmp_path)
    execution_queue(window).timer.stop()
    found = {"messages": []}
    monkeypatch.setattr(
        window.collaboration, "inventory", lambda query, section, channel, done: done(found)
    )
    window._render_pages()
    window.select_tab(2)
    qtbot.waitUntil(lambda: bool(window.pages.widget(2).findChildren(EmptySpot)))
    window.select_tab(3)
    panel = window.pages.widget(3)
    qtbot.waitUntil(lambda: panel.empty_spot.isVisible())

    panel.search.setText("nothing like this")
    panel.load()
    assert not panel.empty_spot.isVisible()  # a search with no match is not a first time


# -- first-time moments -------------------------------------------------------------
def confetti(widget):
    return widget.findChildren(Confetti)


def test_the_first_build_celebrates_once(qtbot, tmp_path):
    window, _ = shown(qtbot, tmp_path)

    assert first_time.celebrate(window, "build")
    assert confetti(window.centralWidget())
    assert not first_time.celebrate(window, "build")
    assert window.settings.value("celebrated/build", type=bool)


def test_nothing_is_spent_while_the_window_is_hidden(qtbot, tmp_path):
    window, _ = shown(qtbot, tmp_path)
    window.hide()

    assert not first_time.celebrate(window, "build")
    assert not window.settings.value("celebrated/build", False, type=bool)


def test_reduced_motion_means_no_confetti(qtbot, tmp_path):
    window, _ = shown(qtbot, tmp_path)
    window.set_reduced_motion(True)

    assert not first_time.celebrate(window, "build")
    assert not confetti(window.centralWidget())


def test_someone_who_already_built_is_not_congratulated(qtbot, tmp_path):
    window, _ = shown(qtbot, tmp_path)
    queue = execution_queue(window)
    queue.timer.stop()
    old, _ = queue.ledger.enqueue("u", "w", "Earlier work", {})
    queue.ledger.update(old, "completed")
    current, _ = queue.ledger.enqueue("u", "w", "This one", {})

    first_time.build_finished(window, queue, current, "w")

    assert not confetti(window.centralWidget())


def test_a_genuinely_first_build_is(qtbot, tmp_path):
    window, _ = shown(qtbot, tmp_path)
    queue = execution_queue(window)
    queue.timer.stop()
    current, _ = queue.ledger.enqueue("u", "w", "This one", {})

    first_time.build_finished(window, queue, current, "w")

    assert confetti(window.centralWidget())


def test_the_first_bud_celebrates_over_its_own_dialog(qtbot, tmp_path):
    from PySide6.QtWidgets import QDialog

    window, _ = shown(qtbot, tmp_path)
    dialog = QDialog(window)
    dialog.resize(600, 500)
    dialog.show()

    first_time.bud_saved(window, dialog, was_first=True)

    assert confetti(dialog) and not confetti(window.centralWidget())


def test_a_later_bud_does_not(qtbot, tmp_path):
    window, _ = shown(qtbot, tmp_path)

    first_time.bud_saved(window, window, was_first=False)

    assert not confetti(window)


# -- tour ---------------------------------------------------------------------------
def test_starting_the_tour_closes_the_search_list(qtbot, tmp_path):
    window, _ = shown(qtbot, tmp_path)
    window.search_button.activate()
    assert window.search_button.menu.isVisible()

    window.replay_tour()

    assert not window.search_button.menu.isVisible()
