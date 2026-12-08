"""After setup, the new Bud arrives in the conversation and introduces itself to everyone."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget
from test_connected import setup

from aedrova.desktop.bud_handoff import play_handoff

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


def test_missing_server_function_shows_nothing(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path, reply=None)
    play_handoff(window, ROW, "Ayansh")
    qtbot.waitUntil(lambda: bool(posted))
    qtbot.wait(50)
    assert intros(window) == []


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


def test_reduced_motion_skips_the_glide(qtbot, tmp_path):
    window, posted = ready(qtbot, tmp_path)
    QApplication.instance().setProperty("reduceMotion", True)
    try:
        play_handoff(window, ROW, "Ayansh")
        assert window.findChild(QWidget, "BudHandoff") is None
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
