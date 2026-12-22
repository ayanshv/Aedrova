"""Handing a message to the agent or a Bud carries the channel's context with it."""

from test_connected import setup

from aedrova.agents.session_context import SessionContext


def ready(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages), timeout=8000)
    return window


def test_hand_off_to_agent_builds_context_from_the_message_channel(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    sent = []
    monkeypatch.setattr(
        window, "start_agent_request", lambda text, composer=None: sent.append(text) or True
    )
    anchor = window.channel.messages[0]
    session = window.hand_off(anchor.id, "agent")
    context = window.session_contexts[session]
    assert isinstance(context, SessionContext)
    assert context.channel_id == window.channel_id
    assert anchor.id in {i.ref for i in context.items}
    assert window.pending_pinned == context.items
    assert sent and "@" in sent[0]


def test_hand_off_to_bud_uses_the_own_bud_mention(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    sent = []
    monkeypatch.setattr(
        window, "start_agent_request", lambda text, composer=None: sent.append(text) or True
    )
    window.account_dialog.snapshot["dots"] = [
        {"workspace_id": window.workspace_id, "name": "Pip"}
    ]
    window.hand_off(window.channel.messages[0].id, "bud")
    assert sent and sent[0].startswith("@Pip")


def test_hand_off_signed_out_notifies_and_returns_none(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    notes = []
    monkeypatch.setattr(window, "notify", notes.append)
    monkeypatch.setattr(window.connected, "active", False)
    assert window.hand_off(window.channel.messages[0].id, "agent") is None
    assert notes and "demo mode" in notes[0]


def test_hover_bar_shows_hand_off_in_channels_but_not_dms(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    view = window.messages
    assert view.hand_off_button.accessibleName() == "Hand to Agent"
    window.channel.direct = True
    view.hover_message = window.channel.messages[0].id
    view.update_hand_off_action(window.channel.messages[0])
    assert view.hand_off_button.isHidden()


def test_new_channel_message_reaches_a_following_session(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.hand_off import sync_following
    from aedrova.desktop.state import Message

    window = ready(qtbot, tmp_path)
    monkeypatch.setattr(window, "start_agent_request", lambda text, composer=None: True)
    session = window.hand_off(window.channel.messages[0].id, "agent")
    before = len(window.session_contexts[session].items)
    window.channel.messages.append(Message("new1", "Sam", "S", "now", "Does the key survive a refresh?"))
    sync_following(window)
    assert len(window.session_contexts[session].items) == before + 1
    window.session_pane.follow_switch.click()
    window.channel.messages.append(Message("new2", "Sam", "S", "now", "And on logout?"))
    sync_following(window)
    assert len(window.session_contexts[session].items) == before + 1


def test_hand_to_bud_picks_the_bud_that_belongs_to_the_signed_in_user(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    sent = []
    monkeypatch.setattr(
        window, "start_agent_request", lambda text, composer=None: sent.append(text) or True
    )
    me = str(window.current_user().id)
    window.account_dialog.snapshot["dots"] = [
        {"workspace_id": window.workspace_id, "name": "Other", "user_id": "someone-else"},
        {"workspace_id": window.workspace_id, "name": "Mine", "user_id": me},
    ]
    window.hand_off(window.channel.messages[0].id, "bud")
    assert sent[0].startswith("@Mine")


def test_session_context_is_used_once_not_by_the_next_unrelated_run(qtbot, tmp_path):
    from aedrova.desktop.hand_off import take_pinned

    window, _ = setup(qtbot, tmp_path)
    window.pending_pinned = ("item",)
    assert take_pinned(window) == ("item",)
    assert take_pinned(window) == ()
