"""Design row 3: one thing moves while the agent works, ticks draw, a finished build arrives."""

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from aedrova.desktop import motion
from aedrova.desktop.agent_components import DeliveryCard, FourDots, StepChecklist, StepIcon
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


def test_only_the_current_step_breathes(qtbot):
    steps = working(qtbot, "Preparing an independent copy", "Running: swift build")
    step = steps.parts[("step", "copy")]["icon"]
    command = steps.parts[("command", "copy", 0)]["icon"]

    assert step.state == "running" and step.pulse and not command.pulse
    before = step.breath
    qtbot.wait(200)

    assert step.breath != before and command.breath == 0 and command.angle == 0


def test_reduced_motion_holds_the_pulse_still(qtbot):
    QApplication.instance().setProperty("reduceMotion", True)
    steps = working(qtbot, "Preparing an independent copy")

    assert not steps.timer.isActive() and steps.rows[0].breath == 0
    assert not steps.grab().isNull()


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


def test_the_four_dots_rest_while_a_step_is_pulsing(qtbot):
    stream = AgentStream()
    qtbot.addWidget(stream)
    stream.show()
    stream.set_status("Aedrova", "Preparing an independent copy")
    row = stream.status_row

    qtbot.waitUntil(lambda: row.checklist.isVisible())
    assert row.checklist.current() is not None and not row.dots.timer.isActive()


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
