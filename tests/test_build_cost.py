"""Design row 8: repainting the working spot must not re-measure the whole message each frame."""

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication

from aedrova.desktop.agent_stream import AgentStream


class LayoutRequests(QObject):
    def __init__(self):
        super().__init__()
        self.count = 0

    def eventFilter(self, watched, event):  # noqa: N802
        self.count += event.type() == QEvent.Type.LayoutRequest
        return False


def inline_stream(qtbot):
    stream = AgentStream()
    qtbot.addWidget(stream)
    stream.make_inline()
    stream.resize(600, 400)
    stream.show()
    stream.set_status("Aedrova", "Preparing an independent copy")
    stream.content_height(600)
    qtbot.wait(60)
    return stream


def test_asking_again_for_an_unchanged_height_disturbs_nothing(qtbot):
    stream = inline_stream(qtbot)
    first = stream.content_height(600)
    qtbot.wait(40)
    seen = LayoutRequests()
    QApplication.instance().installEventFilter(seen)
    try:
        for _ in range(20):
            assert stream.content_height(600) == first
            qtbot.wait(1)
    finally:
        QApplication.instance().removeEventFilter(seen)

    assert seen.count == 0


def test_a_new_step_changes_the_height_at_once(qtbot):
    stream = inline_stream(qtbot)
    before = stream.content_height(600)

    for line in ("Checking workspace access", "Plan ready", "Running: swift build"):
        stream.add_event(line)
    qtbot.wait(40)  # as the list does: after the change has been laid out

    assert stream.content_height(600) > before


def test_longer_text_and_a_narrower_width_are_measured_again(qtbot):
    stream = inline_stream(qtbot)
    stream.set_reply("Short.")
    qtbot.wait(40)
    short = stream.content_height(600)

    stream.set_reply("A much longer answer that has to wrap over several lines. " * 12)
    qtbot.wait(40)
    long = stream.content_height(600)
    narrow = stream.content_height(300)

    assert long > short and narrow > long


def test_hiding_something_shrinks_it(qtbot):
    stream = inline_stream(qtbot)
    for line in ("Checking workspace access", "Plan ready"):
        stream.add_event(line)
    tall = stream.content_height(600)

    stream.status_row.checklist.hide()

    assert stream.content_height(600) < tall


def test_live_checklist_and_wrapped_updates_fit_inside_inline_viewport(qtbot):
    stream = inline_stream(qtbot)
    stream.set_status("Aedrova", "Writing a response…")
    stream.add_narration("The agent is preparing an update that wraps onto several lines. " * 5)
    width = 320
    stream.resize(width, stream.height())
    stream.content_height(width)
    qtbot.wait(60)
    stream.content_height(width)  # same post-layout measurement as the conversation view

    checklist = stream.status_row.checklist
    step = checklist.parts[("step", "respond")]["label"]
    update = stream.rows[-1].label
    viewport = stream.viewport()
    for label in (step, update):
        assert label.height() >= label.heightForWidth(label.width()) > 0
        assert viewport.rect().contains(label.mapTo(viewport, label.rect().bottomLeft()))
