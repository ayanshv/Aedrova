"""Editing a sent message in the composer, and unsending one after a small confirm."""

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication

from aedrova.desktop.conversation import Composer, MessageView
from aedrova.desktop.state import Message
from aedrova.desktop.window import AedrovaWindow


def local(qtbot, tmp_path):
    window = AedrovaWindow(settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(window)
    window.show()
    return window


def test_edit_happens_in_the_composer_and_keeps_the_draft(qtbot, tmp_path):
    window = local(qtbot, tmp_path)
    window.send_message("Original words")
    message = window.channel.messages[-1]
    composer = window.composer
    composer.editor.setPlainText("A half-written draft")
    window.collaboration.action("edit", message.id)
    assert composer.editing == message.id
    assert composer.editor.toPlainText() == "Original words"
    assert composer.edit_banner.isVisibleTo(composer)
    assert composer.send.accessibleName() == "Save edited message"
    composer.editor.setPlainText("Better words")
    composer._submit()
    assert message.body == "Better words" and message.edited
    assert composer.editing is None
    assert not composer.edit_banner.isVisibleTo(composer)
    assert composer.send.accessibleName() != "Save edited message"
    assert composer.editor.toPlainText() == "A half-written draft"


def test_escape_cancels_an_edit_without_changing_the_message(qtbot, tmp_path):
    window = local(qtbot, tmp_path)
    window.send_message("Keep me")
    message = window.channel.messages[-1]
    composer = window.composer
    window.collaboration.action("edit", message.id)
    composer.editor.setPlainText("Never saved")
    composer.editor.setFocus()
    qtbot.keyClick(composer.editor, Qt.Key.Key_Escape)
    assert composer.editing is None
    assert message.body == "Keep me" and not message.edited
    assert composer.editor.toPlainText() == ""


def test_saving_unchanged_text_just_closes_the_edit(qtbot, tmp_path):
    window = local(qtbot, tmp_path)
    window.send_message("Same")
    message = window.channel.messages[-1]
    window.collaboration.action("edit", message.id)
    window.composer._submit()
    assert window.composer.editing is None and not message.edited


def test_up_arrow_in_an_empty_composer_edits_your_last_message(qtbot, tmp_path):
    window = local(qtbot, tmp_path)
    window.send_message("First")
    window.send_message("Latest")
    latest = window.channel.messages[-1]
    composer = window.composer
    composer.editor.setFocus()
    qtbot.keyClick(composer.editor, Qt.Key.Key_Up)
    assert composer.editing == latest.id
    assert composer.editor.toPlainText() == "Latest"


def test_up_arrow_with_text_moves_the_cursor_instead(qtbot, tmp_path):
    window = local(qtbot, tmp_path)
    window.send_message("Mine")
    composer = window.composer
    composer.editor.setPlainText("typing")
    composer.editor.setFocus()
    qtbot.keyClick(composer.editor, Qt.Key.Key_Up)
    assert composer.editing is None


def test_composer_blocks_attachments_while_editing(qtbot):
    composer = Composer()
    qtbot.addWidget(composer)
    composer.begin_edit("m", "Short")
    composer.editor.setPlainText("x" * 12000)
    assert not getattr(composer, "attachment_drafts", [])
    assert not composer.send.isEnabled()


def hover(view, qtbot, message_id):
    index = next(
        view.model().index(row, 0)
        for row in range(view.model().rowCount())
        if view.model().messages[row].id == message_id
    )
    point = view.visualRect(index).center()
    qtbot.mouseMove(view.viewport(), point)
    QApplication.processEvents()


def test_hover_bar_offers_edit_and_unsend_only_on_your_messages(qtbot):
    view = MessageView()
    qtbot.addWidget(view)
    view.resize(700, 400)
    mine = Message("m", "You", "Y", "09:00", "Mine", mine=True)
    theirs = Message("t", "Maya", "M", "09:01", "Theirs")
    view.show_messages([mine, theirs])
    view.show()
    QApplication.processEvents()
    hover(view, qtbot, "m")
    assert view.edit_button.isVisibleTo(view.reaction_bar)
    assert view.unsend_button.isVisibleTo(view.reaction_bar)
    hover(view, qtbot, "t")
    assert not view.edit_button.isVisibleTo(view.reaction_bar)
    assert not view.unsend_button.isVisibleTo(view.reaction_bar)


def test_unsend_asks_first_and_only_unsends_on_confirm(qtbot):
    view = MessageView()
    qtbot.addWidget(view)
    view.resize(700, 400)
    view.show_messages([Message("m", "You", "Y", "09:00", "Mine", mine=True)])
    view.show()
    unsent = []
    view.unsend_requested.connect(unsent.append)
    view.confirm_unsend("m")
    popover = view.unsend_popover
    assert popover.isVisible()
    popover.cancel.click()
    assert unsent == [] and not popover.isVisible()
    view.confirm_unsend("m")
    view.unsend_popover.confirm.click()
    assert unsent == ["m"]


def test_unsend_is_not_offered_for_someone_elses_message(qtbot):
    view = MessageView()
    qtbot.addWidget(view)
    view.show_messages([Message("t", "Maya", "M", "09:01", "Theirs")])
    view.confirm_unsend("t")
    assert getattr(view, "unsend_popover", None) is None or not view.unsend_popover.isVisible()


def test_connected_edit_sends_the_new_text(qtbot, tmp_path):
    from test_connected import row, setup

    window, service = setup(qtbot, tmp_path)
    window.connected.cache["c"] = {"m": {**row(), "body": "Old"}}
    window.connected.render_local_messages()
    calls = []
    service.rpc = lambda name, data: calls.append((name, data)) or {}
    window.collaboration.save_edit("m", "New")
    qtbot.waitUntil(lambda: bool(calls))
    assert calls[0] == (
        "chat_action",
        {"p_action": "edit", "p_data": {"message": "m", "body": "New"}},
    )


def test_send_animation_outliving_its_composer_does_not_crash(qtbot):
    from shiboken6 import delete

    composer = Composer()
    qtbot.addWidget(composer)
    area = composer.label_area
    delete(composer.editor)
    assert area() is None
