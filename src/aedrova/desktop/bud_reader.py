"""Read a saved reply alongside the conversation without sending it elsewhere."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
)

from aedrova.desktop.bud_conversation import Answer, tokens_for_chat


class ReplyReader(QFrame):
    def __init__(self, chat, text):
        super().__init__(chat)
        self.setObjectName("ReplyReader")
        t = tokens_for_chat(chat)
        self.setStyleSheet(f"""
            #ReplyReader {{background:{t["side"]};border-left:1px solid {t["line"]};}}
            #ReplySheet {{background:{t["canvas"]};border:1px solid {t["line"]};
                border-radius:12px;}}
            #ReplyReader QScrollArea {{background:transparent;border:none;}}
            #ReplyReader QLabel {{font-weight:600;}}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        top = QHBoxLayout()
        layout.addLayout(top)
        title = QLabel("Reply from " + chat.bud["name"])
        title.setTextFormat(Qt.PlainText)
        title.setWordWrap(True)
        top.addWidget(title, 1)
        copy = QPushButton("Copy")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(text))
        top.addWidget(copy)
        close = QPushButton("×")
        close.setAccessibleName("Close reply preview")
        close.setFixedSize(32, 32)
        close.setProperty("part", "small")
        close.clicked.connect(chat.close_reader)
        top.addWidget(close)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.viewport().setAutoFillBackground(False)
        layout.addWidget(scroll)
        sheet = QFrame()
        sheet.setObjectName("ReplySheet")
        page = QVBoxLayout(sheet)
        page.setContentsMargins(24, 28, 24, 28)
        self.answer = Answer(chat, text)
        page.addWidget(self.answer)
        page.addStretch()
        scroll.setWidget(sheet)
