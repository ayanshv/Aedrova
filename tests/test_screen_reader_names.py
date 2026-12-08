"""Design row 8: lists and read-only boxes say what they are to a screen reader."""

import pytest
from test_connected import setup

from aedrova.desktop.collaboration import ChatPanel
from aedrova.desktop.execution import RunHistory, execution_queue


def test_build_history_names_its_list_and_details(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    queue = execution_queue(window)
    queue.timer.stop()
    dialog = RunHistory(queue)
    qtbot.addWidget(dialog)

    assert dialog.list.accessibleName() == "Your builds"
    assert dialog.details.accessibleName() == "Build details"


@pytest.mark.parametrize(
    "section,name",
    [
        ("files", "Shared files"),
        ("people", "People"),
        ("search", "Search results"),
        ("saved", "Saved messages"),
        ("activity", "Activity"),
    ],
)
def test_each_list_of_results_is_named(qtbot, tmp_path, section, name):
    window, _ = setup(qtbot, tmp_path)
    panel = ChatPanel(window.collaboration, section)
    qtbot.addWidget(panel)

    assert panel.results.accessibleName() == name
