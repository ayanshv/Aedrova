"""Design row 3: one living spot while the agent works, ticks draw, a finished build arrives."""

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from aedrova.desktop import motion
from aedrova.desktop.agent_components import (
    DeliveryCard,
    FourDots,
    StepChecklist,
    StepIcon,
    StepSummary,
)
from aedrova.desktop.agent_stream import AgentStream


@pytest.fixture(autouse=True)
def full_motion(qapp):
    before = QApplication.instance().property("reduceMotion")
    QApplication.instance().setProperty("reduceMotion", False)
    yield
    QApplication.instance().setProperty("reduceMotion", before)


def working(qtbot, *lines):
    steps = StepChecklist()
    qtbot.addWidget(steps)
    for line in lines:
        steps.observe(line)
    steps.show()
    return steps


def row_of(qtbot, *lines):
    """A checklist inside a roomy parent, as it sits in a message."""
    host = QWidget()
    qtbot.addWidget(host)
    layout = QVBoxLayout(host)
    layout.setContentsMargins(60, 20, 20, 20)
    steps = StepChecklist()
    layout.addWidget(steps)
    for line in lines:
        steps.observe(line)
    host.show()
    qtbot.wait(40)
    return host, steps


def centre_in(host, widget):
    return widget.mapTo(host, widget.rect().center())


def test_a_free_spot_sits_over_the_current_step_and_keeps_changing_shape(qtbot):
    host, steps = row_of(qtbot, "Preparing an independent copy", "Running: swift build")
    spot, icon = steps.spot, steps.parts[("step", "copy")]["icon"]

    assert spot.isVisible() and spot.parentWidget() is host  # not clipped by the list
    assert spot.width() > 2 * icon.width()
    assert (spot.geometry().center() - centre_in(host, icon)).manhattanLength() <= 4  # 2 left
    assert spot.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    before, first = spot.time, spot.outline(10).boundingRect()
    qtbot.wait(300)

    assert spot.time > before and spot.outline(10).boundingRect() != first


def test_the_spot_carries_the_logo_colours(qtbot):
    host, steps = row_of(qtbot, "Preparing an independent copy")
    image = steps.spot.grab().toImage()
    hues = set()
    for x in range(0, image.width(), 2):
        for y in range(0, image.height(), 2):
            colour = image.pixelColor(x, y)
            if colour.hsvSaturation() > 60:
                hues.add(colour.hsvHue() // 20 * 20)

    assert min(hues) <= 200 and max(hues) >= 240  # from mint through to violet


def test_the_spot_follows_to_the_next_step_and_goes_when_work_ends(qtbot):
    host, steps = row_of(qtbot, "Preparing an independent copy")

    steps.observe("Checking workspace access")
    current = steps.parts[("step", "access")]["icon"]
    qtbot.waitUntil(
        lambda: (steps.spot.geometry().center() - centre_in(host, current)).manhattanLength() <= 4
    )

    steps.finish()

    assert not steps.spot.isVisible() and not steps.timer.isActive()


def test_hiding_the_list_hides_the_spot(qtbot):
    host, steps = row_of(qtbot, "Preparing an independent copy")

    steps.hide()

    assert not steps.spot.isVisible()


def test_reduced_motion_holds_the_spot_still(qtbot):
    QApplication.instance().setProperty("reduceMotion", True)
    host, steps = row_of(qtbot, "Preparing an independent copy")

    assert steps.spot.isVisible() and not steps.timer.isActive() and steps.spot.time == 0


def test_a_step_that_finishes_draws_its_tick(qtbot):
    steps = working(qtbot, "Preparing an independent copy")
    icon = steps.rows[0]

    steps.observe("Checking workspace access")

    assert icon.state == "done" and icon.drawn < 1
    qtbot.waitUntil(lambda: icon.drawn == 1.0, timeout=1000)
    assert icon.tick.duration() == 200


def test_steps_already_done_when_first_shown_do_not_redraw(qtbot):
    unshown = QWidget()
    qtbot.addWidget(unshown)
    steps = StepChecklist(unshown)
    for line in ("Preparing an independent copy", "Checking workspace access"):
        steps.observe(line)

    assert steps.rows[0].state == "done" and steps.rows[0].drawn == 1.0


def test_the_working_dots_continue_through_auto_selection(qtbot):
    stream = AgentStream()
    qtbot.addWidget(stream)
    stream.show()
    stream.set_status("Aedrova", "Preparing an independent copy")
    row = stream.status_row

    qtbot.waitUntil(lambda: row.checklist.isVisible())
    stream.set_status("Aedrova", "Choosing the best model…")
    assert row.checklist.current()["key"] == "model"
    dots = stream.tail.dots
    assert dots.timer.isActive()
    stream.set_status("Aedrova", "Aedrova Auto chose GPT-6.2 Sol")
    label = row.checklist.parts[("step", "model")]["label"]
    assert label.text() == "Aedrova Auto chose GPT-6.2 Sol"
    assert stream.tail.dots is dots and dots.timer.isActive()


def test_the_four_dots_still_move_when_no_step_is_running(qtbot):
    dots = FourDots()
    qtbot.addWidget(dots)
    dots.show()
    dots.set_resting(True)
    assert not dots.timer.isActive()

    dots.set_resting(False)

    assert dots.timer.isActive()


def test_a_pulse_alone_does_not_change_the_other_spinners(qtbot):
    icon = StepIcon("running")
    qtbot.addWidget(icon)

    assert not icon.pulse  # setup and permission rows keep their ring
    assert not hasattr(icon, "breath")


def test_the_activity_line_holds_still(qtbot):
    from aedrova.desktop.agent_activity import AgentActivity
    from aedrova.desktop.theme import LIGHT

    line = AgentActivity()
    qtbot.addWidget(line)
    line.setText("Nova · Running tests")
    line.show()
    line.configure(LIGHT, False, True)

    assert not hasattr(line, "timer") and not line.grab().isNull()


class Review(QObject):
    state = Signal(str, object)

    def __init__(self):
        super().__init__()
        change = SimpleNamespace(line_counts=lambda: (48, 7))
        self.review = None
        self.loaded = SimpleNamespace(changes=[change] * 3)


def delivery(qtbot):
    host = QWidget()
    layout = QVBoxLayout(host)
    qtbot.addWidget(host)
    review = Review()
    card = DeliveryCard(review)
    layout.addWidget(card)
    host.show()
    return host, review, card


def test_a_finished_build_arrives_and_counts_up_once(qtbot):
    host, review, card = delivery(qtbot)
    final = "3 files changed  +144 −21"

    review.review = review.loaded
    review.state.emit("loaded", review.loaded)

    assert card.counting.duration() == 500
    assert card.headline.text() != final  # on its way up
    assert card.headline.accessibleName() == final  # screen readers hear the real numbers
    assert isinstance(card.graphicsEffect(), motion.RiseEffect)
    qtbot.waitUntil(lambda: card.headline.text() == final, timeout=2000)

    card.reset()  # cancelling a step shows the summary again, without replaying
    assert card.headline.text() == final


def test_a_later_message_is_not_overwritten_by_the_count(qtbot):
    host, review, card = delivery(qtbot)
    review.review = review.loaded
    review.state.emit("loaded", review.loaded)

    card.say("Applying…")
    qtbot.wait(700)

    assert card.headline.text() == "Applying…"


def test_reduced_motion_shows_the_real_numbers_at_once(qtbot):
    QApplication.instance().setProperty("reduceMotion", True)
    host, review, card = delivery(qtbot)
    review.review = review.loaded
    review.state.emit("loaded", review.loaded)

    assert card.headline.text() == "3 files changed  +144 −21"


def test_steps_leave_the_spot_room_to_move(qtbot):
    host, steps = row_of(
        qtbot, "Preparing an independent copy", "Checking workspace access", "Plan ready"
    )
    icons = [p["icon"] for key, p in steps.parts.items() if key[0] == "step"]
    tops = sorted(centre_in(host, icon).y() for icon in icons)
    label = steps.parts[("step", "copy")]["label"]
    gap = label.mapTo(host, label.rect().topLeft()).x() - centre_in(host, icons[0]).x()

    assert min(b - a for a, b in zip(tops, tops[1:], strict=False)) >= 30
    assert gap >= 21


def test_the_finished_summary_stays_compact(qtbot):
    summary = StepSummary(
        [
            {"key": k, "label": k, "state": "done", "commands": []}
            for k in ("copy", "access", "plan")
        ]
    )
    qtbot.addWidget(summary)

    assert summary.list.column.spacing() == 5


def test_the_working_dots_sit_below_the_latest_update_not_in_the_header(qtbot):
    stream = AgentStream()
    qtbot.addWidget(stream)
    stream.show()
    stream.set_status("Aedrova", "Preparing an independent copy")
    row = stream.status_row
    stream.add_narration("Checking the repo")

    assert stream.tail.dots.parent() is stream.tail and stream.tail.isVisible()
    assert stream.layout.indexOf(stream.tail) == stream.layout.count() - 1
    assert row.header.indexOf(stream.tail.dots) == -1

    stream.finish_with_result("Done")

    assert stream.tail is None
