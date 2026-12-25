"""A private mode preference scoped to one account, workspace and Bud on this device."""

from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPoint, QSettings, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop.bud_conversation import blend
from aedrova.desktop.bud_modes import MODES
from aedrova.desktop.bud_tiles import Choice, symbol
from aedrova.security.credentials import credential_rules


class Menu(QFrame):
    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor(self.edge), 1))
            painter.setBrush(QColor(self.fill))
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 18, 18)


class ModeButton(QPushButton):
    def __init__(self, chat):
        super().__init__(chat)
        self.chat = chat
        self.dark = getattr(getattr(chat.host, "theme", None), "name", "") == "dark"
        self.prefs = QSettings("Aedrova", "PersonalBud")
        self.key = f"mode/{chat.user}/{chat.workspace}/{chat.bud['id']}"
        saved = self.prefs.value(self.key, "general")
        self.mode = saved if isinstance(saved, str) and saved in MODES else "general"
        if saved != self.mode:
            self.prefs.setValue(self.key, self.mode)
        self.color = QColor(MODES[self.mode].color)
        self.setAutoDefault(False)
        self.setFixedHeight(34)
        self.setCursor(Qt.PointingHandCursor)
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(330)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(self.tint)
        self.motion.finished.connect(self.refresh)
        self.clicked.connect(self.open_menu)
        self.popup = None
        self.refresh()

    def tint(self, color):
        self.color = color
        t = self.motion.currentValue()
        if t is not None and self.motion.state() == QVariantAnimation.State.Running:
            progress = self.motion.easingCurve().valueForProgress(self.motion.currentTime() / 330)
            self.setFixedWidth(
                round(self.start_width + (self.target_width - self.start_width) * progress)
            )
        self.update()

    def refresh(self):
        spec = MODES[self.mode]
        self.setAccessibleName("Specialty · " + spec.title)
        self.setToolTip(spec.summary)
        self.target_width = self.fontMetrics().horizontalAdvance(spec.title) + 63
        if self.motion.state() != QVariantAnimation.State.Running:
            self.setFixedWidth(self.target_width)
        self.update()

    def choose(self, key):
        if self.popup:
            self.popup.hide()
        if key not in MODES or not self.chat.current():
            return
        self.mode = key
        self.prefs.setValue(self.key, key)
        self.prefs.sync()
        self.motion.stop()
        self.start_width = self.width()
        self.target_width = self.fontMetrics().horizontalAdvance(MODES[key].title) + 63
        target = QColor(MODES[key].color)
        if self.chat.host.reduced_motion:
            self.tint(target)
        else:
            self.motion.setStartValue(self.color)
            self.motion.setEndValue(target)
            self.motion.start()
        self.refresh()
        self.chat.mode_changed()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            color = self.color.name()
            bg = "#191919" if self.dark else "#ffffff"
            ink = QColor(color if self.dark else blend(color, "#121520", 0.53))
            p.setBrush(QColor(blend(bg, color, 0.23 if self.underMouse() else 0.14)))
            p.setPen(QPen(ink if self.hasFocus() else QColor(blend(bg, color, 0.32)), 1))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 16, 16)
            p.setPen(ink)
            spec = MODES[self.mode]
            title = p.fontMetrics().elidedText(spec.title, Qt.ElideRight, max(1, self.width() - 48))
            p.save()
            p.translate(19, 17)
            p.scale(0.87, 0.87)
            symbol(p, spec.icon, ink)
            p.restore()
            p.drawText(self.rect().adjusted(31, 0, -21, 0), Qt.AlignCenter, title)
            p.drawText(self.rect().adjusted(self.width() - 26, 0, -6, -2), Qt.AlignCenter, "⌄")
            if self.motion.state() == QVariantAnimation.State.Running:
                t = self.motion.currentTime() / self.motion.duration()
                p.setPen(QPen(ink, 2, Qt.SolidLine, Qt.RoundCap))
                x = round(17 + (self.width() - 42) * t)
                p.drawLine(x, 31, x + 8, 31)

    def open_menu(self):
        if self.popup:
            self.popup.deleteLater()
        panel = self.popup = Menu(self, Qt.Popup | Qt.FramelessWindowHint)
        panel.setAttribute(Qt.WA_TranslucentBackground)
        panel.setObjectName("ModeMenu")

        panel.fill = "#1c1c1f" if self.dark else "#ffffff"
        panel.edge = "#393644" if self.dark else "#ede8ef"
        stack = QVBoxLayout(panel)
        stack.setContentsMargins(8, 8, 8, 9)
        stack.setSpacing(1)
        self.options = {}
        self.hint = QLabel(MODES[self.mode].summary)
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setFixedSize(302, 33)
        sub = "#afafb6" if self.dark else "#666670"
        self.hint.setStyleSheet(f"color:{sub};font-size:12px;border-top:1px solid {panel.edge}")
        for index, key in enumerate(MODES):
            row = Choice(key, self, index)
            self.options[key] = row
            stack.addWidget(row)
        stack.addSpacing(4)
        stack.addWidget(self.hint)
        panel.adjustSize()
        pos = self.mapToGlobal(QPoint(0, self.height() + 6))
        screen = self.screen().availableGeometry()
        panel.move(
            max(screen.left(), min(pos.x(), screen.right() - panel.width())),
            max(screen.top(), min(pos.y(), screen.bottom() - panel.height())),
        )
        panel.show()
        self.options[self.mode].setFocus()


def add_document(chat):
    path, _ = QFileDialog.getOpenFileName(
        chat, "Add text to your private draft", "", "Text (*.txt *.md *.csv)"
    )
    if not path or not chat.current():
        return
    try:
        file = Path(path)
        if not file.is_file() or file.suffix.lower() not in {".txt", ".md", ".csv"}:
            raise ValueError
        with file.open("rb") as stream:
            raw = stream.read(20001)
        text = raw.decode("utf-8-sig")
        draft = chat.composer.editor.toPlainText() + f"\n\nDocument · {file.name}\n" + text
        if (
            len(raw) > 20000
            or len(draft) > 20000
            or not text.strip()
            or "\0" in text
            or credential_rules(draft.encode())
        ):
            raise ValueError
    except (ValueError, OSError):
        chat.status.setText(
            "Choose a small UTF-8 text file without credentials. Draft limit is 20,000 characters."
        )
        return
    chat.composer.editor.setPlainText(draft.strip())
    chat.status.setText(
        "Review before sending. Your AI provider will receive the text in this private chat."
    )


def add_tools(chat, layout):
    row = QHBoxLayout()
    for name, callback in (
        ("Add document", lambda: add_document(chat)),
        ("Review handoff", lambda: review(chat)),
        ("Skills", chat.configure),
    ):
        btn = QPushButton(name)
        btn.setAutoDefault(False)
        btn.clicked.connect(callback)
        row.addWidget(btn)
    chat.tools = QWidget()
    chat.tools.setLayout(row)
    chat.tools.hide()
    layout.addWidget(chat.tools)
    chat.composer.context.toggled.connect(chat.tools.setVisible)


def review(chat):
    from aedrova.desktop.personal_missions import Missions

    if chat.busy or chat.job or not chat.current():
        return
    reply = next((r for r in reversed(chat.history) if r["role"] == "assistant"), None)
    if not reply:
        chat.status.setText("Ask your Bud for a draft first.")
        return
    panel = Missions(chat)
    spec = MODES[chat.mode_for_reply(reply)]
    panel.draft.setPlainText(spec.deliverable + "\n\n" + reply["body"])
    panel.draft.setFocus()
    panel.exec()
    panel.deleteLater()
