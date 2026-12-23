"""Read a saved reply alongside the conversation without sending it elsewhere."""

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop.bud_conversation import Answer, tokens_for_chat
from aedrova.desktop.icons import icon

CARD_COLUMNS = 3
NARROW = 480  # below this width the cards stack in one column


def document_sections(text):
    """(title, lead, sections) for a reply written as a document, else None.

    Sections are the real bold or markdown sub-headings and the text under each. A reply
    with fewer than two of them reads better as plain text, so it is not turned into cards.
    """
    title, lead, sections = "", [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        top = re.match(r"#{1,2}\s+(.+)", line)
        sub = re.match(r"(?:#{3,4}\s+(.+)|\*\*(.+?)\*\*:?)\s*$", line)
        if top and not title and not sections:
            title = top.group(1).strip("*# ")
        elif sub:
            sections.append([(sub.group(1) or sub.group(2)).strip(), []])
        elif sections:
            sections[-1][1].append(re.sub(r"[*_`]+", "", line))
        else:
            lead.append(re.sub(r"[*_`]+", "", line))
    if len(sections) < 2:
        return None
    return title, lead, [(name, " ".join(body)) for name, body in sections]


class ReplyReader(QFrame):
    def __init__(self, chat, text):
        super().__init__(chat)
        self.setObjectName("ReplyReader")
        self.text = text
        self.bud_name = chat.bud["name"]
        t = tokens_for_chat(chat)
        self.document = document_sections(text)
        self.setStyleSheet(f"""
            #ReplyReader {{background:{t["canvas"]};border-left:1px solid {t["line"]};}}
            #ReplyReader QLabel {{background:transparent;color:{t["text"]};}}
            #ReplyReader QLabel[part="quiet"] {{color:{t["muted"]};}}
            #ReplySheet {{background:{t["canvas"]};border:1px solid {t["line"]};
                border-radius:16px;}}
            #ReplyReader QScrollArea {{background:transparent;border:none;}}
            #ReplyReader QWidget#ReplyBody {{background:transparent;}}
            #ReplyCard {{background:{t["canvas"]};border:1px solid {t["line"]};
                border-radius:12px;}}
            #ReplyTitle {{background:{t["side"]};border:1px solid {t["line"]};
                border-radius:16px;padding:0 18px;font-size:15px;color:{t["text"]};}}
            #ReplyReader QPushButton[part="circle"] {{background:{t["canvas"]};
                border:1px solid {t["line"]};border-radius:16px;padding:0;}}
            #ReplyReader QPushButton[part="circle"]:hover {{background:{t["side"]};}}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(8)
        layout.addLayout(top)
        heading = self.document[0] if self.document and self.document[0] else ""
        name = heading or "Reply from " + chat.bud["name"]
        pill = QLabel(name)
        pill.setObjectName("ReplyTitle")
        pill.setTextFormat(Qt.PlainText)
        pill.setFixedHeight(36)
        pill.setAlignment(Qt.AlignCenter)
        pill.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        top.addWidget(pill, 1)
        ink = t["text"]
        self.copy = self.circle("Copy reply", "copy", ink)
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(text))
        top.addWidget(self.copy)
        self.download = self.circle("Save reply as a file", "download", ink)
        self.download.clicked.connect(self.save_as_file)
        top.addWidget(self.download)
        self.close_button = self.circle("Close reply preview", "close", ink)
        self.close_button.clicked.connect(chat.close_reader)
        top.addWidget(self.close_button)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.viewport().setAutoFillBackground(False)
        layout.addWidget(self.scroll)
        sheet = QFrame()
        sheet.setObjectName("ReplySheet")
        self.page = QVBoxLayout(sheet)
        self.page.setContentsMargins(28, 28, 28, 28)
        self.page.setSpacing(14)
        self.cards = []
        if self.document:
            self.build_document(chat)
        else:
            self.answer = Answer(chat, text)
            self.page.addWidget(self.answer)
        self.page.addStretch()
        self.scroll.setWidget(sheet)

    def file_name(self):
        """A safe file name from the document title, else from the Bud's name."""
        base = (self.document[0] if self.document else "") or "Reply from " + self.bud_name
        slug = re.sub(r"[^\w\- ]+", "", base).strip().replace(" ", "-")
        return (slug or "reply") + ".md"

    def save_as_file(self):
        """Write exactly the reply the Bud wrote, where the person chooses; nothing is sent."""
        path, _ = QFileDialog.getSaveFileName(
            self, "Save reply", self.file_name(), "Markdown (*.md);;Text (*.txt)"
        )
        if not path:
            return False
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.text if self.text.endswith("\n") else self.text + "\n")
        except OSError as error:
            self.download.setToolTip(f"Could not save: {error.strerror or error}")
            return False
        self.download.setToolTip(f"Saved to {path}")
        return True

    @staticmethod
    def circle(description, key, color):
        button = QPushButton()
        button.setProperty("part", "circle")
        button.setFixedSize(36, 36)
        button.setIcon(icon(key, color))
        button.setToolTip(description)
        button.setAccessibleName(description)
        return button

    def build_document(self, chat):
        title, lead, sections = self.document
        self.answer = None
        if title:
            head = QLabel(title)
            head.setTextFormat(Qt.PlainText)
            head.setStyleSheet("font-size:24px;font-weight:500;")
            self.page.addWidget(head)
        for line in lead:
            quiet = QLabel(line)
            quiet.setTextFormat(Qt.PlainText)
            quiet.setWordWrap(True)
            quiet.setStyleSheet("font-size:14px;")
            self.page.addWidget(quiet)
        self.grid_host = QWidget()
        self.grid_host.setObjectName("ReplyBody")
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 8, 0, 0)
        self.grid.setSpacing(12)
        for name, body in sections:
            card = QFrame()
            card.setObjectName("ReplyCard")
            inner = QVBoxLayout(card)
            inner.setContentsMargins(18, 18, 18, 20)
            inner.setSpacing(10)
            heading = QLabel(name)
            heading.setTextFormat(Qt.PlainText)
            heading.setWordWrap(True)
            heading.setStyleSheet("font-size:18px;font-weight:500;")
            inner.addWidget(heading)
            detail = QLabel(body)
            detail.setTextFormat(Qt.PlainText)
            detail.setWordWrap(True)
            detail.setProperty("part", "quiet")
            detail.setStyleSheet("font-size:13px;")
            inner.addWidget(detail)
            card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            self.cards.append(card)
        self.grid_host.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.page.addWidget(self.grid_host)
        self.arrange()

    def arrange(self):
        """Three cards across when the panel is wide, one column when it is narrow."""
        if not self.cards:
            return
        columns = 1 if self.width() < NARROW else min(CARD_COLUMNS, len(self.cards))
        for index, card in enumerate(self.cards):
            self.grid.removeWidget(card)
            self.grid.addWidget(card, index // columns, index % columns)
        for column in range(CARD_COLUMNS):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)
        self.columns = columns
        self.fit_cards()

    def fit_cards(self):
        """Give every card the height its wrapped text needs; a row shares its tallest."""
        if not self.cards:
            return
        columns = self.columns
        spacing = self.grid.horizontalSpacing()
        host = self.scroll.viewport().width() - 2 * self.page.contentsMargins().left()
        width = max(120, (host - spacing * (columns - 1)) // columns)
        heights = [card.layout().heightForWidth(width) for card in self.cards]
        for start in range(0, len(self.cards), columns):
            tallest = max(heights[start : start + columns])
            for card in self.cards[start : start + columns]:
                card.setFixedHeight(tallest)

    def showEvent(self, event):
        super().showEvent(event)
        self.fit_cards() if self.cards else None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wanted = 1 if self.width() < NARROW else min(CARD_COLUMNS, len(self.cards))
        if self.cards and wanted != getattr(self, "columns", wanted):
            self.arrange()
        elif self.cards:
            self.fit_cards()

    def shown_text(self):
        """Everything the panel is showing, as plain text."""
        if self.answer is not None:
            return self.answer.toPlainText()
        return " ".join(label.text() for label in self.scroll.widget().findChildren(QLabel))
