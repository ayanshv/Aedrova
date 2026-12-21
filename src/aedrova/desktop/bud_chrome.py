"""Floating conversation identity and scroll fade for workspace Buds."""

from PySide6.QtCore import QEvent
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QFrame

from aedrova.desktop.bud_conversation import tokens_for_chat


class ConversationTop(QFrame):
    def __init__(self, chat, header):
        viewport = chat.feed.viewport()
        super().__init__(viewport)
        self.chat = chat
        self.setLayout(header)
        header.setContentsMargins(0, 0, 0, 10)
        header.setSpacing(0)
        self.setObjectName("BudTop")
        self.setAutoFillBackground(False)
        viewport.installEventFilter(self)
        self.place()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize:
            self.place()
        return super().eventFilter(watched, event)

    def place(self):
        width = self.parentWidget().width()
        compact = width < 520
        chat = self.chat
        direction = chat.identity_layout.Direction
        chat.identity_layout.setDirection(
            direction.LeftToRight if compact else direction.TopToBottom
        )
        size = 38 if compact else 124
        chat.avatar.setFixedSize(size, size)
        height = 62 if compact else 200
        self.setGeometry(0, 0, width, height)
        # The first message starts under the name chip, as in the reference.
        chat.rows.setContentsMargins(0, height - (0 if compact else 84), 0, 4)
        self.raise_()
        self.layout().activate()
        chip = chat.name_button
        chip.setParent(self)
        avatar = chat.avatar.geometry()
        if compact:
            chip.move(avatar.right() + 10, avatar.center().y() - chip.height() // 2)
        else:
            # The name tucks 34px under the Bud's feet, as in the reference.
            chip.move(avatar.center().x() - chip.width() // 2, avatar.bottom() - 34)
        chip.show()
        chip.raise_()
        chat.avatar.raise_()  # over the top of the name chip

    def paintEvent(self, event):
        color = QColor(tokens_for_chat(self.chat)["canvas"])
        fade = QLinearGradient(0, 0, 0, self.height())
        fade.setColorAt(0, color)
        color.setAlpha(240)
        fade.setColorAt(0.32, color)
        color.setAlpha(0)
        fade.setColorAt(0.92, color)
        painter = QPainter(self)
        painter.fillRect(self.rect(), fade)
        painter.end()

    def wheelEvent(self, event):
        self.chat.feed.verticalScrollBar().event(event)
