"""The conversation loader sits on the workspace background, and typing waits for it."""

from PySide6.QtGui import QColor
from test_connected import setup

from aedrova.desktop.loading import Skeleton


def test_composer_is_locked_until_the_conversation_has_loaded(qtbot, tmp_path):
    window, service = setup(qtbot, tmp_path)
    connected = window.connected
    channel = window.channel_id
    qtbot.waitUntil(lambda: channel in connected.cache and not window.composer.locked)
    connected.timer.stop()
    connected.cache.pop(channel)
    connected.opened_channels.discard(channel)
    connected.last_view = None
    window._load_channel()
    skeleton = connected._loading_skeleton
    assert skeleton.isVisible()
    assert window.composer.locked
    before = list(window.channel.messages)
    window.send_message("typed too early")
    assert list(window.channel.messages) == before
    assert not any("typed too early" in str(item) for item in connected.queue)
    qtbot.waitUntil(lambda: not connected.account.busy)
    connected.refresh()
    qtbot.waitUntil(lambda: channel in connected.cache and not window.composer.locked)
    assert not skeleton.isVisible()


def test_loader_background_matches_the_workspace_behind_it(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.set_reduced_motion(True)
    window.resize(1200, 800)
    window.show()
    stack = window.message_stack
    skeleton = Skeleton(stack, "feed")
    qtbot.wait(100)
    # A spot at the right edge, where the loader draws no bars.
    point = stack.mapTo(window, stack.rect().topRight())
    x, y = point.x() - 6, point.y() + stack.height() // 2
    image = window.grab().toImage()
    ratio = image.devicePixelRatio()
    x, y = int(x * ratio), int(y * ratio)
    behind = QColor(image.pixel(x, y))
    skeleton.show()
    skeleton.raise_()
    over = QColor(window.grab().toImage().pixel(x, y))
    for part in ("red", "green", "blue"):
        assert abs(getattr(behind, part)() - getattr(over, part)()) <= 3, (behind, over)


def test_a_reload_after_an_error_keeps_the_composer_open_for_a_retry(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    connected = window.connected
    qtbot.waitUntil(lambda: window.channel_id in connected.cache)
    connected.timer.stop()
    connected.cache.clear()
    window._load_channel()
    assert not window.composer.locked


def test_locking_the_composer_does_not_push_focus_into_search(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.show()
    qtbot.wait(100)
    # The first load happens while the window is opening: the popup must stay closed.
    assert not window.search_button.menu.isVisible()
    editor = window.composer.editor
    editor.setFocus()
    window.connected.timer.stop()
    window.connected.hold_conversation(True)
    assert editor.hasFocus() and editor.isReadOnly()
    assert not window.composer.send.isEnabled() and not window.composer.mention.isEnabled()
    qtbot.keyClicks(editor, "early")
    assert editor.toPlainText() == ""
    window.connected.hold_conversation(False)
    assert not editor.isReadOnly() and window.composer.mention.isEnabled()
    qtbot.keyClicks(editor, "now")
    assert editor.toPlainText() == "now" and window.composer.send.isEnabled()


def waiting_on_first_messages(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    connected = window.connected
    channel = window.channel_id
    qtbot.waitUntil(lambda: channel in connected.cache and not window.composer.locked)
    connected.timer.stop()
    connected.cache.pop(channel)
    connected.opened_channels.discard(channel)
    connected.last_view = None
    window._load_channel()
    assert window.composer.locked and connected._loading_skeleton.isVisible()
    return window, connected


def test_a_failed_first_load_gives_the_composer_back_with_the_loader(qtbot, tmp_path):
    window, connected = waiting_on_first_messages(qtbot, tmp_path)
    connected.failed()
    assert not connected._loading_skeleton.isVisible()
    assert not window.composer.locked
    assert window.composer.editor.placeholderText() != "Loading conversation…"


def test_an_interrupted_load_keeps_the_loader_and_the_lock_together(qtbot, tmp_path):
    window, connected = waiting_on_first_messages(qtbot, tmp_path)
    runs = []
    connected.account.run = lambda operation, done, **kw: runs.append(done)
    connected.queue.clear()
    connected.retry_at = 0
    connected.refresh()
    assert runs, "refresh did not start a sync"
    runs[-1](None)  # a channel switch interrupted the sync
    assert connected._loading_skeleton.isVisible() == window.composer.locked
    assert window.composer.locked


def test_a_channel_change_while_loading_does_not_show_a_usable_looking_composer(qtbot, tmp_path):
    window, connected = waiting_on_first_messages(qtbot, tmp_path)
    window._load_channel()  # a second render while still waiting
    assert window.composer.editor.placeholderText() == "Loading conversation…"
    connected.opened_channels.add(window.channel_id)
    connected.hold_conversation(False)
    assert window.composer.editor.placeholderText().startswith("Message ")
