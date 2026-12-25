"""The small confirm shown before a sent message is unsent for everyone."""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

TITLE = "Unsend this message?"
DETAIL = "It's removed for everyone in this conversation. This can't be undone."


class UnsendPopover(QFrame):
    """Unsend or Cancel, next to the message. Escape or a click elsewhere cancels."""

    confirmed = Signal(str)

    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("UnsendPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
        self.message_id = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 26, 32, 34)
        layout.setSpacing(4)
        title = QLabel(TITLE)
        title.setObjectName("PanelHeading")
        detail = QLabel(DETAIL)
        detail.setObjectName("UnsendDetail")
        detail.setWordWrap(True)
        detail.setFixedWidth(248)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.cancel = QPushButton("Cancel")
        self.cancel.setObjectName("UnsendCancel")
        self.confirm = QPushButton("Unsend")
        self.confirm.setObjectName("UnsendConfirm")
        self.confirm.setAccessibleName("Unsend message for everyone")
        for control in (self.cancel, self.confirm):
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.setFixedHeight(30)
        buttons.addStretch()
        buttons.addWidget(self.cancel)
        buttons.addWidget(self.confirm)
        layout.addWidget(title)
        layout.addWidget(detail)
        layout.addSpacing(12)
        layout.addLayout(buttons)
        self.cancel.clicked.connect(self.close)
        self.confirm.clicked.connect(self.accept)
        self.restyle()

    def accept(self):
        identifier, self.message_id = self.message_id, None
        self.close()
        if identifier:
            self.confirmed.emit(identifier)

    def ask(self, message_id, anchor):
        """Open for one message with its top-right corner at anchor, kept on screen."""
        self.message_id = message_id
        self.restyle()
        self.adjustSize()
        x = anchor.x() - self.width() + 20
        y = anchor.y() - 14
        screen = self.screen().availableGeometry() if self.screen() else None
        if screen is not None:
            x = max(screen.left(), min(x, screen.right() - self.width()))
            y = max(screen.top(), min(y, screen.bottom() - self.height()))
        self.move(QPoint(x, y))
        self.show()
        self.raise_()
        # Cancel holds focus, so Return never unsends by accident.
        self.cancel.setFocus()

    def paintEvent(self, event):  # noqa: N802
        from aedrova.desktop.popup_depth import paint_depth

        painter = QPainter(self)
        paint_depth(painter, self.rect(), self, hairline_enabled=False)
        painter.end()

    def restyle(self):
        from aedrova.desktop.model_panel import colors

        t = colors(self.parentWidget() or self)
        dark = t.name == "dark"
        danger = "#FF8A92" if dark else "#B4232F"
        danger_bg = "rgba(255, 138, 146, 36)" if dark else "rgba(180, 35, 47, 20)"
        danger_hover = "rgba(255, 138, 146, 60)" if dark else "rgba(180, 35, 47, 34)"
        self.setStyleSheet(f"""
        QFrame#UnsendPanel {{ background: transparent; border: none; }}
        #UnsendPanel QLabel {{ background: transparent; border: none; padding: 0 2px; }}
        #UnsendPanel QLabel#PanelHeading {{ color: {t.text}; font-size: 13px; font-weight: 600; }}
        #UnsendPanel QLabel#UnsendDetail {{ color: {t.muted}; font-size: 12px; }}
        #UnsendPanel QPushButton {{ border: none; border-radius: 8px; padding: 0 14px;
            font-size: 13px; font-weight: 500; text-align: center; }}
        #UnsendPanel QPushButton#UnsendCancel {{ color: {t.text}; background: transparent; }}
        #UnsendPanel QPushButton#UnsendCancel:hover {{ background: {t.hover}; }}
        #UnsendPanel QPushButton#UnsendConfirm {{ color: {danger}; background: {danger_bg}; }}
        #UnsendPanel QPushButton#UnsendConfirm:hover {{ background: {danger_hover}; }}
        #UnsendPanel QPushButton:focus {{ border: 1px solid {t.border}; }}
        """)
