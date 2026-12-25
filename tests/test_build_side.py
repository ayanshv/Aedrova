"""On Build, the app and its changes sit to the right of the run."""

from types import SimpleNamespace

from PySide6.QtCore import QObject, Signal
from test_build_on_this import ready
from test_build_run_view import send

from aedrova.desktop.appfilters import registry


class Flow(QObject):
    state = Signal(str, object)
    job = None
    review = None

    def refresh(self):
        pass


def studio(tmp_path):
    flow = Flow()
    (tmp_path / "index.html").write_text("<h1>Signup</h1>")
    return SimpleNamespace(project=tmp_path, delivery_review=lambda: flow)


def running(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    window.resize(1300, 800)
    page = send(window, qtbot, monkeypatch)
    qtbot.wait(50)
    return window, page


def close_preview(window, qtbot):
    """An open page keeps key tracking off for the whole app, so later tests would lose it."""
    window.review_panel.clear_app()
    qtbot.waitUntil(lambda: not registry.suspended)


def test_the_panel_is_beside_the_run_before_anything_is_built(qtbot, tmp_path, monkeypatch):
    window, page = running(qtbot, tmp_path, monkeypatch)
    assert page.side.isVisible() and page.side.empty.isVisible()
    assert page.side.mapTo(page, page.side.rect().topLeft()).x() > page.run_area.width() - 5
    page.new_build.click()
    assert page.side.isHidden()


def test_a_finished_build_previews_in_the_panel(qtbot, tmp_path, monkeypatch):
    window, page = running(qtbot, tmp_path, monkeypatch)
    entry = tmp_path / "index.html"
    window.open_review_panel(studio(tmp_path), app_entry=entry)
    qtbot.wait(50)
    panel, side = window.review_panel, page.side
    assert side.isAncestorOf(panel) and panel.isVisible() and side.empty.isHidden()
    assert window.pages.currentWidget() is page
    assert side.address.text() == "index.html" and side.preview_tab.isChecked()
    side.changes_tab.click()
    assert panel.tabs.currentWidget() is panel.code_tab
    side.preview_tab.click()
    side.phone.click()
    assert panel.preview.maximumWidth() == 390
    side.phone.click()
    assert panel.preview.maximumWidth() > 1000
    close_preview(window, qtbot)


def test_the_chat_gets_its_review_panel_back(qtbot, tmp_path, monkeypatch):
    window, page = running(qtbot, tmp_path, monkeypatch)
    build = studio(tmp_path)
    window.open_review_panel(build)
    window.set_mode("collaborate")
    window.open_review_panel(build)
    qtbot.wait(50)
    assert window.chat_page.isAncestorOf(window.review_panel)
    assert window.review_panel.isVisible()


def test_the_run_is_not_clipped_beside_the_panel(qtbot, tmp_path, monkeypatch):
    window, page = running(qtbot, tmp_path, monkeypatch)
    window.agent_feed.add_approval("Bash", {"command": "npm install zod"})
    qtbot.wait(100)
    feed, column = window.agent_feed, page.run_column
    assert feed.widget().width() <= feed.width() <= column.width()


def test_the_preview_loads_the_built_page(qtbot, tmp_path, monkeypatch):
    window, page = running(qtbot, tmp_path, monkeypatch)
    window.open_review_panel(studio(tmp_path), app_entry=tmp_path / "index.html")
    qtbot.waitUntil(lambda: window.review_panel.preview_view.loaded is not None, timeout=15000)
    assert window.review_panel.preview_view.loaded is True
    close_preview(window, qtbot)


def test_build_cards_are_lifted_by_shadow_not_outlined(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.openai_look import styles

    window, page = running(qtbot, tmp_path, monkeypatch)
    shot = page.grab().toImage()
    ratio = shot.devicePixelRatio()
    corner = page.side.mapTo(page, page.side.rect().bottomLeft())
    at = lambda dy: shot.pixelColor(  # noqa: E731
        int((corner.x() + page.side.width() // 2) * ratio), int((corner.y() + dy) * ratio)
    ).lightness()
    assert at(3) < at(14)  # darkest just under the card, fading out
    assert "border: 1px" not in styles(window.theme).split("QFrame#BuildSide")[1].split("}")[0]
