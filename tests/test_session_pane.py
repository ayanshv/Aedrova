from test_connected import setup

from aedrova.agents.session_context import ContextItem, SessionContext
from aedrova.desktop.session_pane import SessionPane


def items():
    return [
        ContextItem("message", "m1", "c1", "Maya", "Checkout moves to keys", 1.0),
        ContextItem("decision", "p1", "c1", "Decision · Maya", "Use idempotency keys", 2.0),
    ]


def test_pane_hidden_until_a_session_opens(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    assert window.session_pane.isHidden()
    window.session_pane.open("s1", "Fix retries", SessionContext("c1", items()), "payments")
    assert not window.session_pane.isHidden()
    assert window.session_pane.tab == "context"


def test_context_tab_lists_items_with_remove_buttons(qtbot):
    pane = SessionPane()
    qtbot.addWidget(pane)
    pane.open("s1", "Fix retries", SessionContext("c1", items()), "payments")
    assert [r.ref for r in pane.rows()] == ["m1", "p1"]
    assert pane.footer.text() == "2 items · 7 words"


def test_remove_button_removes_the_item_and_updates_the_footer(qtbot):
    pane = SessionPane()
    qtbot.addWidget(pane)
    context = SessionContext("c1", items())
    pane.open("s1", "Fix retries", context, "payments")
    pane.rows()[0].remove.click()
    assert [i.ref for i in context.items] == ["p1"]
    assert pane.footer.text().startswith("1 item")


def test_following_switch_off_stops_adding_messages(qtbot):
    pane = SessionPane()
    qtbot.addWidget(pane)
    context = SessionContext("c1", items())
    pane.open("s1", "Fix retries", context, "payments")
    with qtbot.waitSignal(pane.following_toggled) as seen:
        pane.follow_switch.click()
    assert seen.args == [False] and context.following is False
    message = {"id": "m9", "channel_id": "c1", "author": "S", "body": "x", "created": 9.0}
    assert pane.on_message(message) is None


def test_following_adds_a_new_message_row(qtbot):
    pane = SessionPane()
    qtbot.addWidget(pane)
    pane.open("s1", "Fix retries", SessionContext("c1", items()), "payments")
    message = {
        "id": "m9",
        "channel_id": "c1",
        "author": "Sam",
        "body": "Survive a refresh?",
        "created": 9.0,
    }
    assert pane.on_message(message) is not None
    assert [r.ref for r in pane.rows()][-1] == "m9"


def test_pane_header_names_the_channel(qtbot):
    pane = SessionPane()
    qtbot.addWidget(pane)
    pane.open("s1", "Fix retries", SessionContext("c1", items()), "payments")
    assert pane.posted_in.text() == "Posted in # payments"


def test_logs_record_the_hand_off_and_followed_messages(qtbot):
    pane = SessionPane()
    qtbot.addWidget(pane)
    pane.open("s1", "Fix", SessionContext("c1", items()), "payments")
    pane.log("Handed to the agent")
    pane.on_message({"id": "m9", "channel_id": "c1", "author": "Sam", "body": "x", "created": 9.0})
    assert pane.log_lines.count() == 2


def test_changes_tab_offers_review_only_when_available(qtbot):
    pane = SessionPane()
    qtbot.addWidget(pane)
    pane.open("s1", "Fix", SessionContext("c1", items()), "payments")
    assert not pane.open_review.isEnabled()
    pane.set_review_available(True)
    with qtbot.waitSignal(pane.review_requested):
        pane.open_review.click()
