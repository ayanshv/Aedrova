"""Attachment cards above the composer; nothing is published until the person presses Send.

Images wait as rounded square previews. Long text and other files wait as a compact card: an
icon tile, the title and a quiet line under it. A long-text card can go back to the text field.
"""

import re
import tempfile
from pathlib import Path

from PySide6.QtCore import Property, QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

LIMIT = 10
IMAGE_SIZE = 240
TITLE_WIDTH = 168
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}


def scratch_folder():
    """A private folder for files the composer makes from pasted text or images."""
    folder = getattr(scratch_folder, "path", None)
    if folder is None or not folder.exists():
        folder = Path(tempfile.mkdtemp(prefix="aedrova-draft-"))
        scratch_folder.path = folder
    return folder


def unique(name):
    folder = scratch_folder()
    stem, suffix = Path(name).stem, Path(name).suffix
    path = folder / name
    number = 2
    while path.exists():
        path = folder / f"{stem}-{number}{suffix}"
        number += 1
    return path


def markdown_file(text):
    """Write long text to a Markdown file named after its first line."""
    first = next((line for line in text.splitlines() if line.strip()), "")
    slug = re.sub(r"[^a-z0-9]+", "-", first.lstrip("# ").casefold()).strip("-")[:40]
    path = unique((slug or "pasted-text") + ".md")
    path.write_text(text, encoding="utf-8")
    return path


def image_file(image):
    path = unique("pasted-image.png")
    image.save(str(path), "PNG")
    return path


def first_line(text):
    return next((line.strip() for line in text.splitlines() if line.strip()), "Pasted text")


class ElidedLabel(QLabel):
    """One line cut short with an ellipsis, cut again whenever the stylesheet sets the font."""

    def __init__(self, text, width, parent=None):
        super().__init__(parent)
        self.full_text = text
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFixedWidth(width)
        self.setToolTip(text)
        self.cut()

    def cut(self):
        metrics = QFontMetrics(self.font())
        self.setText(metrics.elidedText(self.full_text, Qt.TextElideMode.ElideRight, self.width()))

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self.cut()


class RemoveButton(QPushButton):
    """A round remove button: a centred cross, and a circle behind it on hover or focus.

    Painted by hand so the circle is truly round and the cross sits in its exact centre; the
    stylesheet sets the colours through the rest, fill and mark properties.
    """

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("AttachmentRemove")
        self.setFixedSize(24, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setToolTip("Remove attachment")
        self.setAccessibleName("Remove attachment")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self._rest = QColor(0, 0, 0, 0)
        self._fill = QColor(0, 0, 0, 24)
        self._mark = QColor("#6B6B6B")

    def _get_rest(self):
        return self._rest

    def _set_rest(self, color):
        self._rest = QColor(color)
        self.update()

    def _get_fill(self):
        return self._fill

    def _set_fill(self, color):
        self._fill = QColor(color)
        self.update()

    def _get_mark(self):
        return self._mark

    def _set_mark(self, color):
        self._mark = QColor(color)
        self.update()

    rest = Property(QColor, _get_rest, _set_rest)
    fill = Property(QColor, _get_fill, _set_fill)
    mark = Property(QColor, _get_mark, _set_mark)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lit = self.underMouse() or self.hasFocus() or self.isDown()
        circle = self._fill if lit else self._rest
        centre = QRectF(self.rect()).center()
        side = min(self.width(), self.height())
        if circle.alpha():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(circle)
            painter.drawEllipse(centre, side / 2, side / 2)
        pen = QPen(self._mark, 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        arm = 4.0
        painter.drawLine(centre + QPointF(-arm, -arm), centre + QPointF(arm, arm))
        painter.drawLine(centre + QPointF(arm, -arm), centre + QPointF(-arm, arm))


class ImageCard(QFrame):
    """A rounded square preview with the image fitted inside."""

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.setObjectName("AttachmentImageCard")
        self.path = Path(path)
        self.setFixedSize(IMAGE_SIZE, IMAGE_SIZE)
        self.setAccessibleName("Image attachment " + self.path.name)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        preview = QLabel(self)
        preview.setObjectName("AttachmentImagePreview")
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = QPixmap(str(path))
        if not image.isNull():
            ratio = max(1.0, self.devicePixelRatioF())
            side = int((IMAGE_SIZE - 24) * ratio)
            image = image.scaled(
                side,
                side,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            image.setDevicePixelRatio(ratio)
            preview.setPixmap(image)
        layout.addWidget(preview)
        self.remove = RemoveButton(self)
        self.remove.move(IMAGE_SIZE - self.remove.width() - 8, 8)
        self.remove.raise_()


class FileCard(QFrame):
    """An icon tile, a bold title cut short, and one quiet line under it."""

    revealed = Signal(str)

    def __init__(self, path, *, text=None, parent=None):
        super().__init__(parent)
        self.setObjectName("AttachmentTextCard")
        self.path = Path(path)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 12, 10, 12)
        row.setSpacing(14)
        tile = QLabel(self)
        tile.setObjectName("AttachmentTile")
        tile.setFixedSize(52, 52)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from aedrova.desktop.icons import icon

        tile.setPixmap(icon("scan", "#F2F2F2").pixmap(QSize(22, 22)))
        row.addWidget(tile)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.setContentsMargins(0, 2, 0, 2)
        title = first_line(text) if text is not None else self.path.name
        self.title = ElidedLabel(title, TITLE_WIDTH, self)
        self.title.setObjectName("AttachmentTitle")
        words.addWidget(self.title)
        if text is not None:
            self.reveal = QPushButton("Show in text field ›", self)
            self.reveal.setObjectName("AttachmentReveal")
            self.reveal.setCursor(Qt.CursorShape.PointingHandCursor)
            self.reveal.setAccessibleName("Show the text in the text field")
            self.reveal.clicked.connect(lambda: self.revealed.emit(text))
            words.addWidget(self.reveal, alignment=Qt.AlignmentFlag.AlignLeft)
        else:
            self.reveal = None
            kind = QLabel(self.path.suffix.lstrip(".").upper() or "File", self)
            kind.setObjectName("AttachmentKind")
            words.addWidget(kind)
        row.addLayout(words)
        self.remove = RemoveButton(self)
        row.addWidget(self.remove, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.setFixedSize(12 + 52 + 14 + TITLE_WIDTH + 14 + 24 + 10, 76)


def attachment_row(composer):
    """The row of cards above the text field, made the first time something is attached."""
    row = getattr(composer, "attachment_row", None)
    if row is not None:
        return row
    scroll = QScrollArea(composer)
    scroll.setObjectName("AttachmentScroll")
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    row = QWidget()
    row.setObjectName("AttachmentRow")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    layout.addStretch()
    scroll.setWidget(row)
    scroll.hide()
    composer.attachment_row = row
    composer.attachment_scroll = scroll
    composer.layout().insertWidget(max(0, composer.layout().indexOf(composer.editor)), scroll)
    return row


def fit_row(composer):
    cards = [card for card, _ in getattr(composer, "attachment_drafts", [])]
    scroll = composer.attachment_scroll
    scroll.setVisible(bool(cards))
    tallest = max((card.height() for card in cards), default=0)
    # Room under the cards for a horizontal scroll bar when the row is wider than the composer.
    scroll.setFixedHeight(tallest + 10 if cards else 0)
    composer.attachment_row.adjustSize()


def stage(composer, path, publish, *, text=None):
    """Add a card for one file. Returns the card, or None when the row is full."""
    drafts = getattr(composer, "attachment_drafts", [])
    if len(drafts) >= LIMIT:
        return None
    row = attachment_row(composer)
    path = Path(path)
    if text is None and path.suffix.lower() in IMAGE_SUFFIXES and not QPixmap(str(path)).isNull():
        card = ImageCard(path, row)
    else:
        card = FileCard(path, text=text, parent=row)
    entry = (card, publish)
    drafts.append(entry)
    composer.attachment_drafts = drafts

    def discard():
        if entry in drafts:
            drafts.remove(entry)
        card.hide()
        card.deleteLater()
        fit_row(composer)
        composer._changed()

    card.discard = discard
    card.remove.clicked.connect(discard)
    layout = row.layout()
    layout.insertWidget(layout.count() - 1, card, alignment=Qt.AlignmentFlag.AlignTop)
    fit_row(composer)
    composer._changed()
    return card


def clear(composer):
    for card, _ in getattr(composer, "attachment_drafts", []):
        card.hide()
        card.deleteLater()
    composer.attachment_drafts = []
    if getattr(composer, "attachment_row", None) is not None:
        fit_row(composer)
