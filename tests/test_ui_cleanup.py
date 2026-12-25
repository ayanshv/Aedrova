"""Small faults found by looking at every screen."""

from PySide6.QtWidgets import QLabel, QPushButton
from test_build_on_this import ready

from aedrova.desktop.workspace_search import WorkspaceSearch

ASK = "Add a signup form that remembers the chosen plan and emails a receipt"


def shown(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.resize(1300, 800)
    window.show()
    return window


def test_the_request_bubble_fits_beside_the_preview_panel(qtbot, tmp_path, monkeypatch):
    window = shown(qtbot, tmp_path)
    window.set_mode("build")
    monkeypatch.setattr(window, "start_agent_request", lambda *a, **k: True)
    page = window.build_page
    page.submit(ASK)
    for width in (1300, 1000, 900):
        window.resize(width, 800)
        qtbot.wait(30)
        area = page.run_area
        right = page.prompt.mapTo(area.viewport(), page.prompt.rect().topRight()).x()
        assert right < area.viewport().width(), width


def test_opening_a_tab_by_mouse_outlines_nothing(qtbot, tmp_path):
    window = shown(qtbot, tmp_path)
    window.activateWindow()
    for index in range(1, window.pages.count()):
        if index == window.build_index:
            continue
        window.select_tab(index)
        qtbot.wait(30)
        focused = window.focusWidget()
        assert not isinstance(focused, QPushButton), (index, focused.accessibleName())


def test_the_build_hint_does_not_offer_a_bud(qtbot, tmp_path):
    window = shown(qtbot, tmp_path)
    words = " ".join(x.text() for x in window.build_page.findChildren(QLabel))
    assert "↵ send" in words and "mention your Bud" not in words


def test_live_cards_follow_the_width_of_the_run(qtbot, tmp_path, monkeypatch):
    window = shown(qtbot, tmp_path)
    window.set_mode("build")

    def start(text, composer=None, pinned=()):
        window.agent_feed.add_narration("Adding the form first, then running every test.")
        window.messages.set_agent_visible(True)
        return True

    monkeypatch.setattr(window, "start_agent_request", start)
    page = window.build_page
    page.submit(ASK)
    for width in (1300, 900, 1400):
        window.resize(width, 800)
        qtbot.wait(40)
        feed = window.agent_feed
        assert feed.widget().width() <= feed.width(), width


def test_the_primary_row_has_no_outline(qtbot, tmp_path):
    window = shown(qtbot, tmp_path)
    for index in (1, 2):
        window.select_tab(index)
        qtbot.wait(30)
        rows = window.pages.currentWidget().findChildren(QPushButton, "InsetRow")
        primary = next(r for r in rows if r.property("primary"))
        image = primary.grab().toImage()
        middle = image.height() // 2
        assert image.pixelColor(0, middle) == image.pixelColor(3, middle), index


def test_search_shows_every_result_that_fits(qtbot, tmp_path):
    window = shown(qtbot, tmp_path)
    search = window.findChild(WorkspaceSearch)
    search.show()
    search.setFocus()
    search.refresh()
    qtbot.wait(50)
    assert search.results.count() >= 2
    assert search.results.verticalScrollBar().maximum() == 0


def test_the_meetings_window_has_one_main_action(qtbot, tmp_path):
    window = shown(qtbot, tmp_path)
    window.open_meeting_hub()
    qtbot.wait(30)
    loud = [
        b.text()
        for b in window.meeting_hub.findChildren(QPushButton)
        if b.property("role") == "primary"
    ]
    assert len(loud) <= 1, loud
    window.meeting_hub.reject()
