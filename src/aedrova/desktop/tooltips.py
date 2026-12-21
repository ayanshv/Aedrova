"""Compact inverted tooltips: a small dark chip on light, a light chip on dark."""

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QAbstractItemView, QApplication, QLabel, QVBoxLayout, QWidget


class Tooltip(QWidget):
    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName("DepthTooltip")
        self.setStyleSheet("QWidget#DepthTooltip { background: transparent; border: none; }")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 5, 9, 5)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setWordWrap(True)
        self.text.setMaximumWidth(340)
        layout.addWidget(self.text)

    def paintEvent(self, event):  # noqa: N802
        theme = getattr(self, "theme", None)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.text if theme else "#202124"))
        painter.drawRoundedRect(QRectF(self.rect()), 6, 6)


class Tooltips(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.tip = Tooltip()
        self.owner = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        from aedrova.desktop.appfilters import install

        install(self)  # the system's own tooltips take over while the browser is open
        app.aboutToQuit.connect(self.tip.close)

    def hide(self):
        self.timer.stop()
        self.tip.hide()
        self.owner = None

    def show_text(self, watched, text, theme, position):
        self.owner = watched
        self.tip.theme = theme
        self.tip.setFont(watched.font())
        self.tip.text.setStyleSheet(
            f"background: transparent; border: none; color: {theme.bg};"
            "font-size: 12px; font-weight: 500; padding: 0;"
        )
        self.tip.text.setText(text)
        metrics = self.tip.text.fontMetrics()
        width = max((metrics.horizontalAdvance(line) for line in text.splitlines()), default=80)
        self.tip.text.setFixedWidth(min(340, max(80, width + 14)))
        self.tip.layout().activate()
        self.tip.adjustSize()
        screen = QApplication.screenAt(position) or watched.screen()
        bounds = screen.availableGeometry()
        point = position + QPoint(-8, 12)
        x = max(bounds.left(), min(point.x(), bounds.right() - self.tip.width() + 1))
        y = point.y()
        if y + self.tip.height() > bounds.bottom():
            y = position.y() - self.tip.height() - 4
        if watched.property("anchorTooltip"):
            center = watched.mapToGlobal(watched.rect().center())
            x = center.x() - self.tip.width() // 2
            x = max(bounds.left(), min(x, bounds.right() - self.tip.width() + 1))
            # Keep the draft and its controls readable together.
            parent = watched.parentWidget()
            anchor = parent if parent and parent.objectName() == "Composer" else watched
            y = anchor.mapToGlobal(anchor.rect().topLeft()).y() - self.tip.height() - 2
            if y < bounds.top():
                y = anchor.mapToGlobal(anchor.rect().bottomLeft()).y() + 1
                if y + self.tip.height() > bounds.bottom():
                    y = watched.mapToGlobal(watched.rect().topLeft()).y() - self.tip.height()
        self.tip.move(x, max(bounds.top(), y))
        self.tip.show()
        self.timer.start(
            max(1500, watched.toolTipDuration()) if watched.toolTipDuration() > 0 else 7000
        )

    def eventFilter(self, watched, event):  # noqa: N802
        kind = event.type()
        if kind == QEvent.Type.ToolTip and isinstance(watched, QWidget):
            text = watched.toolTip()
            view = watched.parentWidget()
            if isinstance(view, QAbstractItemView) and watched is view.viewport():
                text = view.indexAt(event.pos()).data(Qt.ItemDataRole.ToolTipRole) or text
            if not text:
                self.hide()
                return False
            owner = watched
            while owner is not None and not hasattr(owner, "theme"):
                owner = owner.parentWidget()
            if owner is None:
                return False
            self.show_text(watched, text, owner.theme, event.globalPos())
            event.accept()
            return True
        if self.owner is not None and (
            kind
            in (
                QEvent.Type.MouseButtonPress,
                QEvent.Type.KeyPress,
                QEvent.Type.Wheel,
                QEvent.Type.WindowDeactivate,
            )
            or watched is self.owner
            and kind in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.Destroy)
        ):
            self.hide()
        return False


def install_tooltips():
    app = QApplication.instance()
    if not hasattr(app, "aedrova_tooltips"):
        app.aedrova_tooltips = Tooltips(app)
    return app.aedrova_tooltips
