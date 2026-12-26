"""Long text becomes a Markdown card and images wait as previews until Send."""

from PySide6.QtCore import QMimeData, Qt, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QHBoxLayout, QLabel

from aedrova.desktop.conversation import MESSAGE_LIMIT, Composer

LONG = "# Aedrova — Agentic workspace\n\n" + "A paragraph of notes. " * 600


def composer_with_outbox(qtbot):
    composer = Composer()
    qtbot.addWidget(composer)
    sent = []
    composer.publisher = lambda path: lambda: sent.append(path)
    return composer, sent


def paste(composer, mime):
    composer.editor.insertFromMimeData(mime)


def text_mime(text):
    mime = QMimeData()
    mime.setText(text)
    return mime


def image_mime(color="#246BFD", size=(400, 300)):
    image = QImage(*size, QImage.Format.Format_ARGB32)
    image.fill(QColor(color))
    mime = QMimeData()
    mime.setImageData(image)
    return mime


def test_pasted_long_text_becomes_a_markdown_card(qtbot):
    composer, sent = composer_with_outbox(qtbot)
    assert len(LONG) > MESSAGE_LIMIT
    composer.editor.setPlainText("Please read this")
    composer.editor.moveCursor(composer.editor.textCursor().MoveOperation.End)
    paste(composer, text_mime(LONG))

    assert composer.editor.toPlainText() == "Please read this"
    [(card, _)] = composer.attachment_drafts
    assert card.objectName() == "AttachmentTextCard"
    assert card.path.suffix == ".md"
    assert card.path.read_text(encoding="utf-8") == LONG
    assert card.title.text().startswith("# Aedrova")
    assert card.title.text().endswith("…")
    assert card.reveal.text() == "Show in text field ›"
    assert composer.send.isEnabled()

    emitted = []
    composer.submitted.connect(emitted.append)
    composer._submit()
    assert sent == [card.path]
    assert emitted == ["Please read this"]
    assert composer.attachment_drafts == []


def test_typing_past_the_limit_moves_the_text_into_a_card(qtbot):
    composer, _ = composer_with_outbox(qtbot)
    composer.editor.setPlainText(LONG)
    assert composer.editor.toPlainText() == ""
    [(card, _)] = composer.attachment_drafts
    assert card.path.read_text(encoding="utf-8") == LONG


def test_long_text_card_can_return_to_the_field_or_be_removed(qtbot):
    composer, sent = composer_with_outbox(qtbot)
    paste(composer, text_mime(LONG))
    [(card, _)] = composer.attachment_drafts
    card.reveal.click()
    assert composer.editor.toPlainText() == LONG
    assert composer.attachment_drafts == []
    assert not composer.send.isEnabled()  # still over the limit, and it stays as text

    composer.editor.clear()
    paste(composer, text_mime(LONG))
    [(card, _)] = composer.attachment_drafts
    card.remove.click()
    assert composer.attachment_drafts == []
    composer._submit()
    assert sent == []


def test_short_paste_stays_plain_text(qtbot):
    composer, _ = composer_with_outbox(qtbot)
    paste(composer, text_mime("hello"))
    assert composer.editor.toPlainText() == "hello"
    assert getattr(composer, "attachment_drafts", []) == []


def test_pasted_image_waits_as_a_preview_until_send(qtbot):
    composer, sent = composer_with_outbox(qtbot)
    paste(composer, image_mime())
    [(card, _)] = composer.attachment_drafts
    assert card.objectName() == "AttachmentImageCard"
    assert card.width() == card.height() == 240
    preview = card.findChild(QLabel, "AttachmentImagePreview")
    assert preview.pixmap().width() <= 240 and preview.pixmap().height() <= 240
    assert card.path.suffix == ".png" and card.path.exists()
    assert sent == []
    assert composer.send.isEnabled()

    composer.editor.setPlainText("Look at this")
    emitted = []
    composer.submitted.connect(emitted.append)
    composer._submit()
    assert sent == [card.path]
    assert emitted == ["Look at this"]


def test_several_attachments_line_up_in_a_row(qtbot, tmp_path):
    composer, sent = composer_with_outbox(qtbot)
    paste(composer, image_mime("#FF0000"))
    paste(composer, image_mime("#00FF00", (200, 500)))
    paste(composer, text_mime(LONG))
    cards = [card for card, _ in composer.attachment_drafts]
    assert len(cards) == 3
    row = composer.attachment_row.layout()
    assert isinstance(row, QHBoxLayout)
    assert [row.itemAt(i).widget() for i in range(len(cards))] == cards
    assert sent == []
    cards[0].remove.click()
    assert len(composer.attachment_drafts) == 2


def test_pasted_and_dropped_files_are_staged_not_sent(qtbot, tmp_path):
    composer, sent = composer_with_outbox(qtbot)
    picture = tmp_path / "shot.png"
    image = QImage(50, 50, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    image.save(str(picture))
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(picture))])
    paste(composer, mime)
    composer.stage_files([str(tmp_path / "missing.txt")])
    notes = tmp_path / "notes.txt"
    notes.write_text("x")
    composer.editor.files_dropped.emit([str(notes)])
    names = [card.path.name for card, _ in composer.attachment_drafts]
    assert names == ["shot.png", "notes.txt"]
    assert composer.attachment_drafts[0][0].objectName() == "AttachmentImageCard"
    assert composer.attachment_drafts[1][0].objectName() == "AttachmentTextCard"
    assert sent == []
