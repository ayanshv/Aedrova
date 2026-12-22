import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QPushButton

from aedrova.desktop.agent_runs import ordered, short_task
from aedrova.desktop.window import AedrovaWindow


def run(id, state, updated, task="Task"):
    return {"id": id, "state": state, "updated": updated, "task": task}


def test_waiting_runs_come_first_and_only_two_finished_runs_show():
    rows = [
        run("a", "completed", 1),
        run("b", "running", 5),
        run("c", "paused", 2),
        run("d", "failed", 4),
        run("e", "completed", 3),
    ]
    assert [r["id"] for r in ordered(rows)] == ["c", "b", "d", "e"]


def test_long_tasks_are_cut_with_an_ellipsis():
    assert short_task("x" * 80).endswith("\u2026")
    assert len(short_task("x" * 80)) == 60  # the row itself elides to its width


@pytest.fixture
def window(qtbot, tmp_path):
    QApplication.instance().setStyle("Fusion")
    settings = QSettings(str(tmp_path / "a.ini"), QSettings.Format.IniFormat)
    widget = AedrovaWindow(settings=settings)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.waitExposed(widget)
    return widget


def test_the_section_shows_runs_with_one_word_of_status_and_hides_when_empty(window):
    window.agent_runs.sync([])
    assert window.agent_runs.isHidden()
    window.agent_runs.sync([run("1", "paused", 2, "Fix billing"), run("2", "running", 1)])
    rows = window.agent_runs.findChildren(QPushButton, "AgentRunRow")
    assert [r.accessibleName() for r in rows] == ["Fix billing. Needs you.", "Task. Working."]
    assert window.agent_runs.isVisibleTo(window)


def test_workspace_actions_moved_into_the_workspace_menu(window):
    assert window.invite_teammates_button.isHidden()
    assert window.workspace_settings_button.isHidden()
    assert window.invite_teammates_button.text().strip() == "Share join code"


def _sidebar_window(qtbot, tmp_path, width=1280, height=800):
    from PySide6.QtCore import QSettings

    from aedrova.desktop.window import AedrovaWindow

    window = AedrovaWindow(settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(window)
    window.resize(width, height)
    window.show()
    qtbot.wait(60)
    return window


def test_two_similar_agent_tasks_stay_distinguishable(qtbot, tmp_path):
    from aedrova.desktop.agent_runs import ElidedLabel

    window = _sidebar_window(qtbot, tmp_path, height=960)
    rows = [
        {
            "id": "1",
            "state": "paused",
            "task": "Review the onboarding flow and fix the empty state",
            "updated": 2,
        },
        {
            "id": "2",
            "state": "running",
            "task": "Review the onboarding flow and add analytics",
            "updated": 1,
        },
    ]
    window.agent_runs.limit = None
    window.agent_runs.sync(rows)
    qtbot.wait(60)
    shown = [label.text() for label in window.agent_runs.findChildren(ElidedLabel)]
    assert len(shown) == 2 and shown[0] != shown[1]
    assert shown[0].endswith("empty state") and shown[1].endswith("add analytics")


def test_agent_rows_never_overlap_the_lists_below_at_the_smallest_window(qtbot, tmp_path):
    window = _sidebar_window(qtbot, tmp_path, 900, 650)
    rows = [{"id": str(n), "state": "running", "task": f"Task {n}", "updated": n} for n in range(5)]
    window.agent_runs.refit()
    window.agent_runs.sync(rows)
    qtbot.wait(60)
    agents = window.agent_runs
    if agents.isVisible():
        bottom = agents.mapTo(window.sidebar, agents.rect().bottomLeft()).y()
        assert bottom <= window.sidebar.height()
        assert agents.height() >= agents.minimumSizeHint().height()
    assert window.sidebar.layout().minimumSize().height() <= window.sidebar.height() + 40


def test_empty_direct_messages_say_so(qtbot, tmp_path):
    window = _sidebar_window(qtbot, tmp_path)
    window.dm_list.clear()
    qtbot.wait(30)
    assert window.dm_empty.isVisible()
    window.dm_list.addItem("Maya Chen")
    qtbot.wait(30)
    assert not window.dm_empty.isVisible()
