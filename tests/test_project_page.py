"""The Project tab offers a new project, and connecting still goes through Project settings."""

from PySide6.QtWidgets import QPushButton
from test_connected import setup

from aedrova.desktop.projects import binding, save_binding


def tab(window):
    window._render_pages()
    window.select_tab(1)
    return window.pages.widget(1)


def named(page, name):
    return next(b for b in page.findChildren(QPushButton) if b.accessibleName() == name)


def test_start_a_new_project_is_offered_and_nothing_is_shared_until_saved(
    qtbot, tmp_path, monkeypatch
):
    window, _ = setup(qtbot, tmp_path)
    folder = tmp_path / "fresh"
    folder.mkdir()

    class Created:
        project_path = str(folder)

        def __init__(self, parent):
            pass

        def exec(self):
            return 1

    monkeypatch.setattr("aedrova.desktop.new_project.NewProjectDialog", Created)

    named(tab(window), "Start a new project").click()
    qtbot.waitUntil(lambda: getattr(window, "project_dialog", None) is not None)

    assert window.project_dialog.folder.text() == str(folder)
    assert not binding(window).get("folder")  # the person still has to save the connection


def test_switching_folder_does_not_keep_the_old_repository(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    save_binding(window, {"folder": str(tmp_path / "old"), "repository": "team/old"})
    other = str(tmp_path / "other")
    monkeypatch.setattr("aedrova.desktop.project_page.choose_project", lambda *_: other)

    page = tab(window)
    assert {"Open project in IDE", "Project settings", "Start a new project"} <= {
        b.accessibleName() for b in page.findChildren(QPushButton)
    }
    named(page, "Choose a folder").click()
    qtbot.waitUntil(lambda: getattr(window, "project_dialog", None) is not None)

    assert window.project_dialog.folder.text() == other
    assert window.project_dialog.repository.text() == ""
    assert binding(window)["repository"] == "team/old"


def test_cancelling_the_folder_picker_opens_nothing(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    picked = []
    monkeypatch.setattr(
        "aedrova.desktop.project_page.choose_project", lambda *_: picked.append(1) or ""
    )

    named(tab(window), "Choose a folder").click()
    qtbot.waitUntil(lambda: bool(picked))

    assert getattr(window, "project_dialog", None) is None


def test_the_column_stays_centred_and_stops_growing_when_wide(qtbot, tmp_path):
    from aedrova.desktop.tab_layout import COLUMN_WIDTH, SIDE

    window, _ = setup(qtbot, tmp_path)
    window.show()
    page = tab(window)
    for width in (560, 1200):
        page.setFixedSize(width, 600)
        qtbot.wait(30)
        content = page.widget()
        group = named(page, "Choose a folder").parentWidget()
        left = group.mapTo(content, group.rect().topLeft()).x()
        assert abs(left - (content.width() - left - group.width())) <= 1  # centred
        if width == 560:
            assert 0 <= left - SIDE <= 1
        else:
            assert group.width() == COLUMN_WIDTH


def test_all_four_tabs_share_one_column(qtbot, tmp_path):
    from PySide6.QtWidgets import QLabel

    window, _ = setup(qtbot, tmp_path)
    window.resize(1440, 900)
    window.show()
    window._render_pages()
    places = []
    for index, title in enumerate(("Project", "Work", "Files", "People"), 1):
        window.select_tab(index)
        qtbot.wait(60)
        page = window.pages.widget(index)
        heading = next(w for w in page.findChildren(QLabel) if w.text() == title and w.isVisible())
        places.append(heading.mapTo(page, heading.rect().topLeft()))
    assert max(p.x() for p in places) - min(p.x() for p in places) <= 1
    assert max(p.y() for p in places) - min(p.y() for p in places) <= 1
