"""A Bud's channel answer carries its Google file cards, drawn under the answer's text."""

import pytest
from PySide6.QtCore import QPoint

from aedrova.desktop.connected import message_tree
from aedrova.desktop.conversation import MESSAGE_ROLE, MessageView
from aedrova.desktop.google_cards import GoogleFileCard
from aedrova.desktop.state import Message

DOC = {
    "app": "docs",
    "kind": "new",
    "title": "Hello",
    "url": "https://docs.google.com/document/d/abc/edit",
    "file_id": "abc",
}


def reply(identifier="r1", cards=(DOC,), body="I made it."):
    return Message(identifier, "Pebble", "P", "12:00", body, agent=True, cards=list(cards))


def plain(identifier, body="hello"):
    return Message(identifier, "Ayansh", "A", "12:00", body)


@pytest.fixture
def make(qtbot):
    calls = []

    def build(messages, *, loader=None, height=520):
        view = MessageView()
        qtbot.addWidget(view)
        view.resize(720, height)
        view.card_loader = loader or (lambda file_id, slide: calls.append(file_id))
        view.show()
        view.show_messages(messages)
        return view

    build.calls = calls
    return build


def height_of(view, row):
    return view.visualRect(view.model().index(row)).height()


def test_a_reply_with_a_card_shows_it_below_its_text_and_clear_of_the_next_message(make):
    view = make([plain("a"), reply(), plain("b")])
    [card] = view.findChildren(GoogleFileCard)
    mine, after = view.visualRect(view.model().index(1)), view.visualRect(view.model().index(2))
    spot = card.mapTo(view.viewport(), QPoint(0, 0))
    assert mine.top() < spot.y() and spot.y() + card.height() <= mine.bottom()
    assert mine.bottom() < after.top() + 1


def test_a_reply_without_cards_is_exactly_as_tall_as_before(make):
    view = make([plain("a"), reply(cards=[]), reply("r2", cards=[DOC])])
    assert not view.model().index(1).data(MESSAGE_ROLE).cards
    taller = height_of(view, 2) - height_of(view, 1)
    assert taller > 150  # the card's room, and only for the row that has one
    assert len(view.findChildren(GoogleFileCard)) == 1


def test_only_a_google_address_ever_opens(make, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    view = make([reply()])
    [card] = view.findChildren(GoogleFileCard)
    card.open_requested.emit("https://evil.test/document/d/abc")
    card.open_requested.emit("http://docs.google.com/document/d/abc")
    assert opened == []
    card.open_requested.emit(DOC["url"])
    assert opened == [DOC["url"]]


def test_rows_from_the_database_drop_bad_cards_and_old_servers_have_none():
    base = {
        "created_at": "2026-12-15T12:00:00+00:00",
        "sender_id": "agent:Pebble",
        "agent_name": "Pebble",
        "parent_id": None,
        "body": "Done",
    }
    bad = {**DOC, "url": "https://evil.test/x"}
    rows = [
        {**base, "id": "a", "cards": [DOC, bad, "nonsense", *[DOC] * 6]},
        {**base, "id": "b"},  # an older server: no cards column at all
        {**base, "id": "c", "cards": "not a list"},
    ]
    by_id = {m.id: m for m in message_tree(rows, "me")}
    assert by_id["a"].cards == [DOC] * 4  # at most four, and only Google addresses
    assert by_id["b"].cards == [] and by_id["c"].cards == []


def test_scrolling_away_and_back_does_not_fetch_the_preview_twice(make, qtbot):
    messages = [reply()] + [plain(f"m{i}", "filler line " * 12) for i in range(40)]
    view = make(messages, height=300)
    qtbot.waitUntil(lambda: len(make.calls) >= 1, timeout=5000)
    bar = view.verticalScrollBar()
    for position in (bar.maximum(), 0, bar.maximum(), 0):
        bar.setValue(position)
        qtbot.wait(40)
    view.show_messages(messages, force=True)  # a refresh that rebuilds the list
    bar.setValue(0)
    qtbot.wait(150)
    assert make.calls == ["abc"]  # the same card came back; its preview was not asked for again
    assert len(view.findChildren(GoogleFileCard)) == 1


def test_the_chat_gives_both_message_lists_a_preview_loader(qtbot, tmp_path, monkeypatch):
    from test_connected import setup

    seen = []

    class Tasks:
        def preview_image(self, workspace, file_id, slide):
            seen.append((workspace, file_id, slide))

    monkeypatch.setattr("aedrova.dots.client.client", lambda service: Tasks())
    monkeypatch.setattr("aedrova.dots.tasks.TaskClient", lambda api: api)
    window, _service = setup(qtbot, tmp_path)
    window.collaboration.sync({"channels": [{"id": "c"}], "chat": {"workspace_id": "w"}})
    for view in (window.messages, window.thread_messages):
        assert view.card_loader("abc", 2) is None
    assert seen == [("w", "abc", 2)] * 2
