from PySide6.QtCore import QSettings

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


def test_outgoing_text_and_links_follow_bubble_on_resize(qtbot):
    from PySide6.QtCore import QPoint

    from aedrova.desktop.conversation import MessageView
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
                if message.mine:
                    assert left > width // 2
                    assert view.web_link_under(point)
                    assert view.text_hit(QPoint(78, point.y())) is None
                else:
                    assert left == rect.x() + 74
