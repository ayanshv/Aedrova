"""After setup, the new Bud arrives in the conversation and introduces itself to everyone."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget
from test_connected import setup

from aedrova.desktop.bud_handoff import AVATAR_LEFT, AVATAR_SIZE, arc_point, play_handoff

ROW = {
    "id": "bud-1",
    "name": "Orbit",
    "appearance": "finance",
    "color": "#BAD28B",
    "role": "Finance · ",
    "connections": [],
}


def ready(qtbot, tmp_path, reply="reply-1"):
    window, service = setup(qtbot, tmp_path)
    posted = []

    def post(workspace, channel, dot, body, avatar):
        posted.append((workspace, channel, dot, body, avatar))
        return reply

    service.post_bud_introduction = post
    return window, posted


def intros(window):
    return [
        r for r in window.connected.agent_replies.get(("w", "c"), []) if r["agent_name"] == "Orbit"
    ]


def test_introduction_is_posted_and_shown(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)
    play_handoff(window, ROW, "Ayansh")
    qtbot.waitUntil(lambda: bool(intros(window)))
    workspace, channel, dot, body, avatar = posted[0]
    assert (workspace, channel, dot) == ("w", "c", "bud-1")
    assert body.startswith("Hi Ayansh, I'm Orbit, your Finance Bud.")
    assert avatar == {"appearance": "finance", "color": "#BAD28B"}
    assert intros(window)[0]["body"] == body


def test_second_handoff_does_not_duplicate(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)
    play_handoff(window, ROW, "Ayansh")
    qtbot.waitUntil(lambda: bool(intros(window)))
    play_handoff(window, ROW, "Ayansh")
    qtbot.waitUntil(lambda: len(posted) == 2)
    qtbot.wait(50)
    assert len(intros(window)) == 1


def test_without_the_server_function_it_still_introduces_itself_here(qtbot, tmp_path):
    """Until the server can share it, the person who added the Bud still sees it speak."""
    window, posted = ready(qtbot, tmp_path, reply=None)
    play_handoff(window, ROW, "Ayansh")
    qtbot.waitUntil(lambda: bool(intros(window)))
    shown = intros(window)
    assert len(shown) == 1 and shown[0]["body"].startswith("Hi Ayansh, I'm Orbit")
    play_handoff(window, ROW, "Ayansh")
    qtbot.waitUntil(lambda: len(posted) == 2)
    qtbot.wait(50)
    assert len(intros(window)) == 1


def test_a_failed_post_still_introduces_it_here(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)

    def broken(*args):
        raise RuntimeError("offline")

    window.connected.account.service.post_bud_introduction = broken
    play_handoff(window, ROW, "Ayansh")
    qtbot.waitUntil(lambda: bool(intros(window)))


def test_only_connected_tools_are_named(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)
    row = {
        **ROW,
        "connections": [
            {"provider": "stripe", "status": "Connected"},
            {"provider": "notion", "status": "Needs authorization"},
        ],
    }
    play_handoff(window, row, "Ayansh")
    qtbot.waitUntil(lambda: bool(posted))
    body = posted[0][3]
    assert "Stripe" in body and "Notion" not in body


def test_reduced_motion_only_fades_in_at_the_message(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)
    QApplication.instance().setProperty("reduceMotion", True)
    try:
        play_handoff(window, ROW, "Ayansh")
        overlay = window.findChild(QWidget, "BudHandoff")
        assert overlay is not None and overlay.reduced
        assert overlay.start == overlay.end  # no travel, only a fade where it will speak
        assert overlay.animation.duration() <= 500
    finally:
        QApplication.instance().setProperty("reduceMotion", None)


def test_glide_draws_over_the_conversation_then_leaves(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)
    play_handoff(window, ROW, "Ayansh")
    overlay = window.findChild(QWidget, "BudHandoff")
    assert overlay is not None and overlay.testAttribute(
        Qt.WidgetAttribute.WA_TransparentForMouseEvents
    )
    qtbot.waitUntil(lambda: window.findChild(QWidget, "BudHandoff") is None, timeout=3000)


def test_no_open_conversation_opens_the_first_one(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)
    window.channel_id = ""
    play_handoff(window, ROW, "Ayansh")
    qtbot.waitUntil(lambda: bool(posted))
    assert posted[0][1] == window.workspace.channels[0].id


def test_the_bud_travels_on_an_arc_not_a_line():
    from PySide6.QtCore import QPointF

    start, end = QPointF(400, 300), QPointF(45, 600)
    middle = arc_point(start, end, 0.5)
    assert middle.y() < (start.y() + end.y()) / 2  # lifted above the straight path
    assert arc_point(start, end, 0.0) == start and arc_point(start, end, 1.0) == end


def test_it_lands_where_its_message_avatar_is_drawn(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)
    play_handoff(window, ROW, "Ayansh")
    overlay = window.findChild(QWidget, "BudHandoff")
    area = window.messages.viewport()
    left = area.mapTo(window, area.rect().topLeft()).x()
    assert overlay.end.x() == left + AVATAR_LEFT + AVATAR_SIZE / 2


def test_the_glow_and_ripple_use_the_bud_s_own_color(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)
    play_handoff(window, ROW, "Ayansh")
    overlay = window.findChild(QWidget, "BudHandoff")
    assert overlay.color.name().upper() == "#BAD28B"


def test_it_lands_on_the_introduction_s_own_avatar(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)
    window.resize(1000, 800)
    window.show()
    qtbot.wait(100)
    play_handoff(window, ROW, "Ayansh")
    planned = window.findChild(QWidget, "BudHandoff").end
    qtbot.waitUntil(lambda: bool(intros(window)))
    qtbot.wait(100)
    view = window.messages
    model = view.model()
    row = view.visualRect(model.index(model.rowCount() - 1, 0))
    top = view.viewport().mapTo(window, view.viewport().rect().topLeft()).y()
    assert abs(planned.y() - (top + row.top() + 14 + AVATAR_SIZE / 2)) <= 4


def test_the_bud_waits_at_its_spot_until_its_message_arrives(qtbot, tmp_path):
    from PySide6.QtCore import QAbstractAnimation

    from aedrova.desktop.bud_handoff import glide

    window, posted = ready(qtbot, tmp_path)
    arrival = glide(window, ROW)
    arrival.animation.setCurrentTime(arrival.animation.duration() - 50)
    assert arrival.animation.state() == QAbstractAnimation.State.Paused
    arrival.release()
    assert arrival.animation.state() == QAbstractAnimation.State.Running
    qtbot.waitUntil(lambda: window.findChild(QWidget, "BudHandoff") is None, timeout=2000)
