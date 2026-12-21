"""Floating conversation identity and a frosted scroll fade for workspace Buds."""

from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap, QRegion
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
        self.frost = None
        self.frost_key = None
        chat.feed.verticalScrollBar().valueChanged.connect(self.update)
        chat.feed.verticalScrollBar().rangeChanged.connect(self.update)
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
            # The Bud's drawing sits slightly left of its box; line the card up with the drawing.
            chip.move((self.width() - chip.width()) // 2 - 7, avatar.bottom() - 34)
        chip.show()
        chip.raise_()
        chat.avatar.raise_()  # over the top of the name chip

    def frosted(self):
        """The conversation behind the header, softened: what has scrolled under it, blurred."""
        content = self.chat.feed.widget()
        scroll = self.chat.feed.verticalScrollBar().value()
        key = (scroll, self.width(), self.height(), content.height(), self.chat.rows.count())
        if key == self.frost_key:
            return self.frost
        ratio = self.devicePixelRatioF()
        source = QPixmap(int(self.width() * ratio), int(self.height() * ratio))
        source.setDevicePixelRatio(ratio)
        source.fill(Qt.transparent)
        content.render(source, QPoint(0, 0), QRegion(QRect(0, scroll, self.width(), self.height())))
        # Shrinking and growing back with smoothing is a soft, cheap blur.
        small = source.scaled(
            max(1, source.width() // 7),
            max(1, source.height() // 7),
            Qt.IgnoreAspectRatio,
            Qt.SmoothTransformation,
        )
        self.frost = small.scaled(source.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self.frost.setDevicePixelRatio(ratio)
        self.frost_key = key
        return self.frost

    def paintEvent(self, event):
        color = QColor(tokens_for_chat(self.chat)["canvas"])
        painter = QPainter(self)
        # A veil hides the sharp text under the header...
        veil = QLinearGradient(0, 0, 0, self.height())
        cover = QColor(color)
        veil.setColorAt(0, cover)
        cover.setAlpha(236)
        veil.setColorAt(0.34, cover)
        cover.setAlpha(0)
        veil.setColorAt(0.9, cover)
        painter.fillRect(self.rect(), veil)
        # ...and a blurred ghost of it shows through, strongest at the very top.
        ghost = QPixmap(self.size() * self.devicePixelRatioF())
        ghost.setDevicePixelRatio(self.devicePixelRatioF())
        ghost.fill(Qt.transparent)
        layer = QPainter(ghost)
        layer.drawPixmap(0, 0, self.frosted())
        layer.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        mask = QLinearGradient(0, 0, 0, self.height())
        mask.setColorAt(0, QColor(0, 0, 0, 150))
        mask.setColorAt(0.45, QColor(0, 0, 0, 110))
        mask.setColorAt(0.8, QColor(0, 0, 0, 0))
        layer.fillRect(self.rect(), mask)
        layer.end()
        painter.drawPixmap(0, 0, ghost)
        painter.end()

    def wheelEvent(self, event):
        self.chat.feed.verticalScrollBar().event(event)
