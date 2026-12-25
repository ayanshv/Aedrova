"""“Build on this” points the Build tab at one message; there is no separate hand-off."""

from test_connected import setup


def ready(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages), timeout=8000)
    return window


LONG = "Make the signup form remember the plan a visitor picked. " * 6


def test_the_message_bar_offers_build_on_this_and_no_hand_off(qtbot, tmp_path):
    view = ready(qtbot, tmp_path).messages
    assert view.build_on_button.text() == "Build on this"
    assert not hasattr(view, "hand_off_button") and not hasattr(view, "hand_off_menu")


def test_build_on_this_opens_build_with_the_message_and_sends_nothing(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    sent = []
    monkeypatch.setattr(window, "start_agent_request", lambda *a, **k: sent.append(a) or True)
    message = window.channel.messages[0]
    message.body = LONG
    window.messages.hover_message = message.id
    window.messages.build_on_button.click()
    assert window.mode_switch.mode == "build"
    assert window.build_page.reference.text().startswith("Building on ")
    assert not window.build_page.reference_row.isHidden()
    assert not sent


def test_the_next_build_carries_the_whole_message_once(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    sent = []
    monkeypatch.setattr(
        window,
        "start_agent_request",
        lambda text, composer=None, pinned=(): sent.append((text, pinned)) or True,
    )
    message = window.channel.messages[0]
    message.body = LONG
    window.build_on(message.id)
    window.build_page.submit("add this")
    window.build_page.submit("and then that")
    (first, pinned), (_, later) = sent
    assert first.startswith("@") and first.endswith("add this")
    assert [(i.ref, i.preview) for i in pinned] == [(message.id, LONG.strip())]
    assert later == () and window.build_page.reference_row.isHidden()


def test_a_reference_can_be_removed(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.build_on(window.channel.messages[0].id)
    window.build_page.reference_remove.click()
    assert window.build_page.reference_row.isHidden() and window.build_page.pinned == ()


def test_a_new_request_never_inherits_an_old_reference(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.pending_pinned = ("left over",)
    window.start_agent_request("@Aedrova hello")
    assert window.pending_pinned == ()


def test_build_on_this_works_from_a_thread_too(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.thread_messages.action_requested.emit("build-on", window.channel.messages[0].id)
    assert window.mode_switch.mode == "build" and window.build_page.pinned


def test_recent_builds_starts_closed_and_opens_on_click(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.set_mode("build")
    page = window.build_page
    assert page.sessions_heading.text() == "Recent builds" and page.recent.isHidden()
    page.sessions_heading.click()
    assert not page.recent.isHidden() and page.sessions_heading.isChecked()
    page.sessions_heading.click()
    assert page.recent.isHidden()


def test_the_model_picker_is_only_on_the_build_composer(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.show()
    for composer in (window.composer, window.thread_composer):
        assert composer.models.isHidden() and composer.models.chip.isHidden()
        assert composer.models.selection() is None  # a mention lets Auto choose
    window.set_mode("build")
    assert not window.build_composer.models.isHidden()
