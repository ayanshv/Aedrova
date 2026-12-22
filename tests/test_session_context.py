import pytest

from aedrova.agents.session_context import ContextItem, SessionContext, select_items

MESSAGES = [
    {
        "id": "m1",
        "channel_id": "c1",
        "thread_id": None,
        "author": "Maya",
        "body": "Checkout moves to keys",
        "created": 1.0,
    },
    {
        "id": "m2",
        "channel_id": "c1",
        "thread_id": "m1",
        "author": "Sam",
        "body": "Survive a refresh?",
        "created": 2.0,
    },
    {
        "id": "m3",
        "channel_id": "c1",
        "thread_id": None,
        "author": "Lena",
        "body": "Unrelated lunch plan",
        "created": 3.0,
    },
]
PINS = [
    {
        "id": "p1",
        "channel_id": "c1",
        "kind": "decision",
        "body": "Use idempotency keys",
        "by": "Maya",
    }
]
FILES = [{"id": "f1", "channel_id": "c1", "name": "stripe.log", "size": 42000}]


def test_select_items_takes_anchor_thread_decision_and_files():
    items = select_items("c1", "m1", MESSAGES, PINS, FILES)
    refs = {i.ref for i in items}
    assert refs == {"m1", "m2", "p1", "f1"}
    assert {i.kind for i in items} == {"message", "decision", "file"}


def test_add_from_other_channel_raises_permission_error():
    ctx = SessionContext("c1")
    other = ContextItem("message", "x1", "c2", "Dev", "Other channel", 1.0)
    with pytest.raises(PermissionError):
        ctx.add(other)
    ctx.add(other, manual=True)
    assert [i.ref for i in ctx.items] == ["x1"]


def test_follow_adds_new_channel_message_when_following():
    ctx = SessionContext("c1")
    item = ctx.follow(
        {"id": "m9", "channel_id": "c1", "author": "Sam", "body": "New", "created": 9.0}
    )
    assert item is not None and item.live
    assert [i.ref for i in ctx.items] == ["m9"]


def test_follow_ignores_messages_when_off_or_from_dm():
    ctx = SessionContext("c1", following=False)
    assert (
        ctx.follow({"id": "m9", "channel_id": "c1", "author": "S", "body": "x", "created": 1.0})
        is None
    )
    ctx.following = True
    assert (
        ctx.follow({"id": "m10", "channel_id": "dm1", "author": "S", "body": "x", "created": 1.0})
        is None
    )
    assert ctx.items == ()


def test_remove_is_final_even_if_follow_replays_the_message():
    ctx = SessionContext("c1")
    msg = {"id": "m9", "channel_id": "c1", "author": "S", "body": "x", "created": 1.0}
    ctx.follow(msg)
    ctx.remove("m9")
    assert ctx.items == ()
    assert ctx.follow(msg) is None


def test_words_counts_preview_text():
    ctx = SessionContext("c1", [ContextItem("message", "a", "c1", "A", "one two three", 1.0)])
    assert ctx.words == 3
