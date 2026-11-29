"""Design row 2: the Conversation screen."""

import pytest
from PySide6.QtCore import QEasingCurve
from PySide6.QtWidgets import QApplication
from test_connected import row, setup

from aedrova.desktop.agent_components import ChoiceCard

LONG = (
    "Keep the answer hidden until the student has tried two hints, then show the full "
    "working with each step explained in plain words"
)


@pytest.fixture(autouse=True)
def full_motion(qapp):
    before = QApplication.instance().property("reduceMotion")
    QApplication.instance().setProperty("reduceMotion", False)
    yield
    QApplication.instance().setProperty("reduceMotion", before)


def shown(qtbot, tmp_path, count=1):
    window, _ = setup(qtbot, tmp_path)
    window.resize(1440, 900)
    window.show()
    window.set_reduced_motion(False)
    window.connected.cache["c"] = {
        f"m{n}": {**row(f"m{n}"), "sequence": n + 1} for n in range(count)
    }
    window.connected.render_local_messages()
    qtbot.wait(300)
    return window


def bottom_of_last(view):
    return view.visualRect(view.model().index(view.model().rowCount() - 1)).bottom()


def test_a_short_conversation_sits_just_above_the_composer(qtbot, tmp_path):
    window = shown(qtbot, tmp_path, count=2)
    view = window.messages

    gap = view.viewport().height() - bottom_of_last(view)

    assert 0 <= gap <= 24
    assert view.viewportMargins().top() > 200  # the spare space is above the messages


def test_a_long_conversation_has_no_added_space_and_still_scrolls(qtbot, tmp_path):
    window = shown(qtbot, tmp_path, count=60)
    view = window.messages

    assert view.viewportMargins().top() == 0
    assert view.verticalScrollBar().maximum() > 0
    assert 0 <= view.viewport().height() - bottom_of_last(view) <= 24


def test_an_empty_channel_says_where_you_are(qtbot, tmp_path):
    window = shown(qtbot, tmp_path, count=0)
    window._load_channel()
    window.connected.cache["c"] = {}
    window.connected.render_local_messages()

    assert window.message_stack.currentIndex() == 1
    assert window.empty_heading.text() == "This is the start of #general"
    assert "@Aedrova" in window.empty_line.text()


def test_answer_buttons_fit_their_words_and_long_answers_stay_whole(qtbot):
    card = ChoiceCard(("Yes, go ahead", LONG))
    qtbot.addWidget(card)
    card.resize(1200, 300)
    card.show()
    qtbot.wait(50)
    short, long = card.buttons

    assert short.width() < 240 and long.width() <= card.MAX_WIDTH
    assert long.height() > short.height()  # wraps instead of being cut off
    assert long.accessibleName() == LONG
    assert card.input.parentWidget().width() <= card.MAX_WIDTH
    picked = []
    card.chosen.connect(lambda text, free: picked.append((text, free)))
    long.click()
    assert picked == [(LONG, False)]


def test_a_teammates_message_arrives_with_a_short_rise(qtbot, tmp_path):
    window = shown(qtbot, tmp_path, count=2)
    view = window.messages
    assert not view.send_animations  # opening a channel never animates

    window.connected.cache["c"]["new"] = {**row("new"), "sequence": 99}
    window.connected.render_local_messages()

    animation = view.send_animations["new"]
    assert animation.duration() == 180
    assert animation.easingCurve().type() == QEasingCurve.Type.BezierSpline


def test_the_composer_has_one_filled_control(qtbot, tmp_path):
    window = shown(qtbot, tmp_path)
    sheet = window.styleSheet()

    assert "QFrame#Composer QComboBox#AgentPermissions, QFrame#Composer QPushButton#AskAgent" in (
        sheet
    )
    assert window.composer.mention.objectName() == "AskAgent"
    assert window.composer.send.property("role") == "primary"
