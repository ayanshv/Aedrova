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
    assert short_task("x" * 40).endswith("\u2026")
    assert len(short_task("x" * 40)) == 21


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
