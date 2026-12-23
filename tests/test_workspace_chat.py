import pytest
from PySide6.QtCore import QSettings, Qt

from aedrova.desktop.controls import AppMenu
from aedrova.desktop.window import AedrovaWindow


def test_threads_open_the_selected_discussion(qtbot, tmp_path, monkeypatch):
    window = AedrovaWindow(settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(window)
    window.show()
    roots = [root for root in window.channel.messages if root.replies]
    monkeypatch.setattr(AppMenu, "exec", lambda menu, point: menu.actions()[0])
    window.thread_picker.click()
    assert window.thread_id == roots[-1].id
    assert window.thread_panel.isVisible()


def test_tools_yield_to_thread_and_restore_on_close(qtbot, tmp_path):
    window = AedrovaWindow(settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window.show()
    assert window.primary_navigation.isVisible()
    assert window.thread_index.count() == sum(bool(m.replies) for m in window.channel.messages)
    window.thread_index.itemActivated.emit(window.thread_index.item(0))
    assert window.thread_panel.isVisible()
    assert window.primary_navigation.isHidden()
    window.close_thread()
    assert window.primary_navigation.isVisible()
    window.resize(900, 680)
    assert window.primary_navigation.isHidden()
    assert window.thread_picker.isVisible()
    window.tools_toggle.click()
    assert window.primary_navigation.isVisible()
    window.tab_buttons[3].click()
    assert window.pages.currentIndex() == 3
    window.tab_buttons[0].click()
    assert window.pages.currentWidget() is window.chat_page


@pytest.mark.parametrize("on_right", [True, False])
def test_outgoing_text_and_links_follow_bubble_on_resize(qtbot, monkeypatch, on_right):
    from PySide6.QtCore import QPoint

    from aedrova.desktop import conversation
    from aedrova.desktop.conversation import MessageView

    monkeypatch.setattr(conversation, "OWN_ON_RIGHT", on_right)
    from aedrova.desktop.state import Message

    for threaded in (False, True):
        view = MessageView(allow_threads=not threaded)
        qtbot.addWidget(view)
        mine = Message("mine", "You", "Y", "10:00", "[Preview](https://example.org)", mine=True)
        peer = Message("peer", "Teammate", "T", "10:01", "Reply")
        view.show_messages([mine, peer])
        view.show()
        for width in (780, 380):
            view.resize(width, 400)
            view.doItemsLayout()
            for row, message in enumerate((mine, peer)):
                index = view.model().index(row, 0)
                rect = view.visualRect(index)
                doc = view.delegate.document(message, rect.width() - 94)
                left = view.delegate.body_x(index, rect, doc)
                point = QPoint(left + 4, rect.y() + view.delegate.body_offset(index) + 9)
                assert view.text_hit(point)[0] == index
                if message.mine and on_right:
                    assert left > width // 2
                    assert view.web_link_under(point)
                    assert view.text_hit(QPoint(78, point.y())) is None
                elif message.mine:
                    assert left == rect.x() + 70  # a team chat reads down the left
                    assert view.web_link_under(point)
                else:
                    assert left == rect.x() + 70


def test_the_composer_grows_to_show_every_line_of_a_draft_up_to_seven(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    from aedrova.desktop.window import AedrovaWindow

    window = AedrovaWindow(settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(window)
    window.resize(1280, 800)
    window.show()
    editor = window.composer.editor
    for count in (1, 2, 3, 5, 7):
        editor.setPlainText("\n".join(f"line {n}" for n in range(count)))
        qtbot.wait(60)
        assert editor.verticalScrollBar().maximum() == 0, f"{count} lines scroll"
    editor.setPlainText("\n".join("x" for _ in range(20)))
    qtbot.wait(60)
    assert editor.verticalScrollBar().maximum() > 0  # beyond seven lines it scrolls
    assert editor.height() < 160


def test_a_notice_never_moves_the_composer(qtbot, tmp_path):
    from PySide6.QtCore import QPoint, QSettings

    from aedrova.desktop.window import AedrovaWindow

    window = AedrovaWindow(settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(window)
    window.resize(1280, 800)
    window.show()
    window.connected = type("Connected", (), {"active": True})()
    window._reset_notice()
    qtbot.wait(40)
    resting = window.composer.mapTo(window, QPoint(0, 0))
    window.notify("Message sent.")
    qtbot.wait(40)
    assert window.composer.mapTo(window, QPoint(0, 0)) == resting
    window._reset_notice()
    qtbot.wait(40)
    assert window.composer.mapTo(window, QPoint(0, 0)) == resting


def test_the_send_control_dictates_while_empty_and_sends_once_there_is_text(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    window = AedrovaWindow(settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(window)
    window.resize(1280, 800)
    window.show()
    composer = window.composer
    assert hasattr(composer, "dictation")
    started = []
    composer.dictation.start = lambda: started.append(True)
    sent = []
    composer.submitted.connect(sent.append)
    composer.editor.clear()
    qtbot.wait(30)
    assert composer.send.isEnabled() and composer.send.accessibleName() == "Dictate a message"
    assert composer.send.property("iconName") == "waveform"
    assert composer.dictation.mic.isHidden()  # one control, not two
    composer.send.click()
    assert started and not sent
    composer.editor.setPlainText("hello")
    qtbot.wait(30)
    assert composer.send.accessibleName() == "Send message"
    assert composer.send.property("iconName") == "send"
    composer.send.click()
    assert sent == ["hello"]
    composer.editor.clear()
    qtbot.wait(30)
    qtbot.keyClick(composer.editor, Qt.Key.Key_Return)
    assert len(started) == 1  # Return in an empty editor never starts dictation


def test_synthetic_teammates_can_be_added_to_the_demo_and_are_labelled_samples(qtbot, tmp_path):
    window = AedrovaWindow(settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(window)
    window.resize(1280, 800)
    window.show()
    added = window.store.receive_samples(
        window.workspace_id, window.channel_id, ["Short one.", "A longer reply " * 12, "ok"]
    )
    assert len(added) == 3
    assert all("(sample)" in message.author and not message.mine for message in added)
