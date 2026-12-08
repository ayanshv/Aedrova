"""Design row 6: the everyday dialogs share one frame, and short tasks are Mac sheets."""

import sys

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton
from test_connected import setup

from aedrova.desktop import motion
from aedrova.desktop.agent_permissions import FullAccessDialog
from aedrova.desktop.brand import BrandLockup
from aedrova.desktop.builds import BuildDialog
from aedrova.desktop.channel_create import CreateChannelDialog
from aedrova.desktop.design_system import FlowActions
from aedrova.desktop.dialogs import CreateDialog, button
from aedrova.desktop.execution import RunHistory, execution_queue
from aedrova.desktop.github_setup import GitHubSetup
from aedrova.desktop.new_project import NewProjectDialog
from aedrova.desktop.review import ReviewDialog
from aedrova.desktop.team_invite import TeamInviteDialog

SHEETS = ("channel", "workspace", "project", "invite", "access")
FRAMED = (*SHEETS, "build", "history", "review", "github")


@pytest.fixture
def make(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(GitHubSetup, "detect", lambda self: None)
    monkeypatch.setattr(TeamInviteDialog, "load_code", lambda self: None)
    monkeypatch.setattr(ReviewDialog, "refresh", lambda self: None)
    window, _ = setup(qtbot, tmp_path)
    window.show()
    queue = execution_queue(window)
    queue.timer.stop()
    studio = BuildDialog(window, "Add hints")
    qtbot.addWidget(studio)
    makers = {
        "channel": lambda: CreateChannelDialog(window),
        "workspace": lambda: CreateDialog(window, workspace=True, create=lambda *a: None),
        "project": lambda: NewProjectDialog(window),
        "invite": lambda: TeamInviteDialog(window, "w", window.connected),
        "access": lambda: FullAccessDialog(window),
        "build": lambda: studio,
        "history": lambda: RunHistory(queue),
        "review": lambda: ReviewDialog(studio),
        "github": lambda: GitHubSetup(window),
    }

    def build(name):
        dialog = makers[name]()
        qtbot.addWidget(dialog)
        return dialog

    build.window = window
    return build


def texts(dialog, role):
    return [x for x in dialog.findChildren(QLabel) if x.property("role") == role]


@pytest.mark.parametrize("name", FRAMED)
def test_each_has_one_heading_the_same_margins_and_no_logo(make, name):
    dialog = make(name)
    layout = getattr(dialog, "content_layout", None) or dialog.layout()
    margins = layout.contentsMargins()

    assert len(texts(dialog, "heading")) == 1
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (28, 28, 28, 28)
    assert not dialog.findChildren(BrandLockup)


@pytest.mark.parametrize("name", FRAMED)
def test_actions_sit_bottom_right_with_the_main_one_last(qtbot, make, name):
    dialog = make(name)
    dialog.show()
    qtbot.wait(30)
    rows = dialog.findChildren(FlowActions)
    assert rows, "no shared action row"
    for row in rows:
        shown = [row.itemAt(i).widget() for i in range(row.count())]
        shown = [w for w in shown if w.isVisible()]
        if not shown:
            continue
        right = max(
            w.geometry().right() for w in shown if w.geometry().top() == shown[-1].geometry().top()
        )
        assert abs(right - row.geometry().right()) <= 2
        assert all(w.minimumHeight() >= 36 for w in shown)
        mains = [i for i, w in enumerate(shown) if w.property("role") == "primary"]
        assert not mains or mains == [len(shown) - 1]


def test_a_narrow_action_row_wraps_without_clipping(qtbot):
    from PySide6.QtWidgets import QWidget

    host = QWidget()
    qtbot.addWidget(host)
    row = FlowActions(align_right=True)
    controls = [button(f"A fairly long action {n}") for n in range(3)]
    host.setLayout(row)
    for control in controls:
        row.addWidget(control)
    host.resize(260, 200)
    host.show()

    # The layout settles a moment after showing, longer on a busy machine.
    def settled():
        return (
            len({c.y() for c in controls}) == 3
            and all(c.x() >= 0 and c.geometry().right() <= host.width() for c in controls)
            and all(abs(c.geometry().right() - row.geometry().right()) <= 2 for c in controls)
        )

    qtbot.waitUntil(settled, timeout=5000)


@pytest.mark.parametrize("name", SHEETS)
def test_short_tasks_are_sheets_on_a_mac(qtbot, make, monkeypatch, name):
    monkeypatch.setattr(sys, "platform", "darwin")
    arrivals = []
    monkeypatch.setattr(motion, "appear_window", lambda w, *a, **k: arrivals.append(w))
    dialog = make(name)
    dialog.show()

    assert dialog.windowModality() == Qt.WindowModality.WindowModal
    assert dialog not in arrivals  # the Mac animates its own sheets
    assert any(b.isVisible() for b in dialog.findChildren(QPushButton))  # a way out
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible()


@pytest.mark.parametrize("name", ("build", "history", "review"))
def test_longer_work_stays_a_movable_window(make, monkeypatch, name):
    monkeypatch.setattr(sys, "platform", "darwin")
    dialog = make(name)

    assert dialog.windowModality() == Qt.WindowModality.NonModal


def test_windows_keeps_ordinary_dialogs(make, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")

    assert make("project").windowModality() == Qt.WindowModality.NonModal


def test_no_sheet_is_attached_to_a_window_nobody_can_see(make, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    make.window.hide()

    assert make("project").windowModality() == Qt.WindowModality.NonModal


def test_profile_lines_up_with_the_same_margins(make):
    from aedrova.desktop.profile import ProfileDialog

    dialog = ProfileDialog(make.window, make.window.account_dialog)
    margins = dialog.layout().contentsMargins()
    inner = dialog.steps[0].layout().contentsMargins()

    assert (margins.left(), margins.top()) == (28, 28)
    assert (inner.left(), inner.top()) == (0, 0)  # no second indent


def test_a_sheet_still_opens_when_its_parent_hides_qts_window_method(qtbot):
    """ReviewDialog keeps the app window in an attribute called `window`, which shadows Qt's."""
    import sys

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog

    from aedrova.desktop.dialog_frame import sheet

    parent = QDialog()
    parent.window = object()  # not callable, like the app window it really holds
    qtbot.addWidget(parent)
    parent.show()
    child = QDialog(parent)
    sheet(child)  # must not raise
    if sys.platform == "darwin":
        assert child.windowModality() == Qt.WindowModality.WindowModal
