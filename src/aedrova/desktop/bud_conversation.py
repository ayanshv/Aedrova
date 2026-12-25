"""Private Bud presentation. Only public, validated HTTPS references are interactive."""

import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QIcon,
    QPainter,
    QPen,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from aedrova.desktop.conversation import markdown_document, space_agent_response
from aedrova.desktop.personal_bud import portrait
from aedrova.security.credentials import credential_rules

HUES = dict(
    Kip="#437ff0", Nimbus="#cc9cf1", Lux="#ffcf3c", Pico="#ceda8c", Dash="#9cdeed", Milo="#ff9480"
)


def safe_url(value):
    if not isinstance(value, str) or len(value) > 1600 or re.search(r"[\\\s\x00-\x1f]", value):
        return ""
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        if (
            parts.scheme != "https"
            or parts.username is not None
            or parts.port not in (None, 443)
            or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}", host)
            or host.endswith((".local", ".internal", ".localhost"))
            or credential_rules(value.encode())
            or not QUrl(value, QUrl.StrictMode).isValid()
        ):
            return ""
        if (
            host == "news.ycombinator.com"
            and parts.path == "/item"
            and re.fullmatch(r"id=\d+", parts.query)
            and not parts.fragment
        ):
            return value
        if parts.query or parts.fragment:
            return ""
        return value
    except (ValueError, UnicodeError):
        return ""


def blend(base, tint, ratio):
    a, b = QColor(base), QColor(tint)
    return QColor(
        *(
            round(x * (1 - ratio) + y * ratio)
            for x, y in zip(a.getRgb()[:3], b.getRgb()[:3], strict=True)
        )
    ).name()


@lru_cache(maxsize=1)
def chat_font():
    from PySide6.QtGui import QFontDatabase

    path = Path(__file__).parent / "assets/fonts/Inter.ttf"
    families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(path)))
    return families[0] if families else "sans-serif"


def bubble_ink(hue):
    """Use the higher contrast foreground without changing the Bud's own colour."""
    color = QColor(hue)
    channels = (color.redF(), color.greenF(), color.blueF())
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    luminance = sum(c * w for c, w in zip(linear, (0.2126, 0.7152, 0.0722), strict=True))
    return "#000000" if luminance > 0.179 else "#FFFFFF"


def team_hue(bud):
    """A workspace Bud's own colour, or a calm default when it has none."""
    from aedrova.desktop.bud_art import BASE_COLORS, LEGACY_DEFAULT, LOOKS, appearance

    value = str(bud.get("color") or "")
    if not value or value.upper() == LEGACY_DEFAULT:
        return BASE_COLORS[LOOKS.index(appearance(bud))]
    colour = QColor(value)
    return colour.name() if colour.isValid() else "#437ff0"


def avatar(bud, size):
    """The Bud's portrait: a personal Bud's character, or a workspace Bud's sprite."""
    if bud.get("portrait"):
        return icon(bud, size)
    from aedrova.desktop.bud_art import appearance, sprite

    label = caption("", "portrait")
    label.setPixmap(QIcon(sprite(appearance(bud), str(bud.get("color", "")))).pixmap(size, size))
    label.setFixedSize(size, size)
    label.setAccessibleName(bud["name"])
    return label


def tokens_for_chat(chat):
    from aedrova.desktop.bud_shell import tokens

    return tokens(getattr(getattr(chat.host, "theme", None), "name", "light") == "dark")


def style(chat):
    from aedrova.desktop.theme import LIGHT

    theme = getattr(chat.host, "theme", None) or LIGHT
    dark = theme.name == "dark"
    portrait_face = chat.bud.get("portrait")
    hue = HUES[portrait_face[0]] if portrait_face else team_hue(chat.bud)
    t = tokens_for_chat(chat)
    # Reference palette: white / #212121 canvas, #F9F9F9 / #171717 cards, hairline borders.
    ink, muted, bg, surface, line = t["text"], t["muted"], t["canvas"], t["side"], t["line"]
    active = blend(hue, "#ffffff" if dark else "#121729", 0.32 if dark else 0.55)
    bubble = hue
    composer_line = line if dark else "#EFF0F0"
    soft = blend(bg, hue, 0.46 if not dark else 0.32)
    foreground = bubble_ink(hue)
    font_family = chat_font()
    reply = "#303030" if dark else "#F3F3F3"
    chat.setObjectName("PersonalConversation")
    chat.setStyleSheet(f"""
      QLabel, QPushButton, QPlainTextEdit, QTextBrowser {{font-family:"{font_family}";}}
      QDialog#PersonalConversation {{background:{bg};color:{ink};}}
      QLabel, QCheckBox {{background:transparent;color:{ink};font-size:14px;}}
      QLabel[part="quiet"] {{color:{muted};font-size:12px;}}
      QLabel[failed="true"] {{color:#C2412D;}}
      QPushButton[part="hover"] {{background:{surface};border:1px solid {line};
        border-radius:8px;padding:2px 9px;font-size:12px;}}
      QLabel[part="byline"] {{color:{active};font-weight:600;font-size:14px;}}
      QLabel[part="name"] {{font-size:19px;font-weight:650;}}
      QPushButton[part="viewlink"] {{background:transparent;border:none;color:{ink};
        font-size:15px;font-weight:400;text-decoration:underline;text-align:left;
        padding:6px 0 8px 0;}}
      QLabel[part="chipname"] {{font-size:18px;font-weight:400;color:{muted};}}
      QPushButton[part="identity"] QLabel[part="quiet"] {{font-size:14px;color:{muted};}}
      QLabel[part="bubble"] {{background:{bubble};color:{foreground};border-radius:16px;
        padding:12px 18px;font-size:15px;}}
      QFrame#Composer {{background:{bg};
        border:1px solid {composer_line};border-radius:16px;}}
      QFrame#Sources {{background:{surface};border:1px solid {line};border-radius:16px;}}
      QFrame#ReplyBubble {{background:{reply};border:none;border-radius:16px;}}
      QPushButton[part="identity"] {{background:{bg};border:none;font-size:16px;
        font-weight:500;text-align:center;padding:4px 10px;border-radius:16px;}}
      QPushButton[part="circle"] {{background:{bg};color:{ink};border:1px solid {line};
        text-align:center;padding:0;border-radius:16px;}}
      QPushButton[part="circle"]:hover {{background:{surface};}}
      QLabel[part="reaction"] {{background:{reply};border:2px solid {bg};border-radius:16px;
        font-size:20px;padding:0;}}
      QPushButton[part="identity"]:hover {{background:{surface};}}
      QPushButton#BudSend {{background:{bubble};border:none;border-radius:16px;
        padding:0;color:{foreground};}}
      QPushButton#BudSend:disabled {{background:{soft};color:{muted};}}
      QCheckBox {{font-size:12px;color:{muted};}}
      QPushButton[part="small"] {{background:transparent;color:{ink};border:0;padding:4px;}}
      QPushButton[part="small"]:hover {{background:{line};}}
      QPushButton#Plus {{font-size:24px;font-weight:400;padding:0;text-align:center;}}
      QPlainTextEdit#ComposerEditor, QTextEdit#ComposerEditor {{padding:2px 0;font-size:15px;}}
      QScrollArea#AgentStream QScrollBar:vertical {{background:transparent;width:5px;}}
      QScrollArea#AgentStream QScrollBar::handle:vertical {{background:{line};
        border-radius:2px;min-height:30px;}}
      QPushButton#Plus::menu-indicator {{image:none;width:0;}}
      QPushButton#Latest {{border-radius:16px;background:{bg};border:1px solid {line};
        padding:0;font-size:20px;color:{ink};}}
      QFrame#AgentCardPanel {{background:{reply};border:none;border-radius:16px;}}
      QFrame#AgentCardPanel QPushButton {{background:{bg};border:none;border-radius:12px;}}
      QFrame#AgentCardPanel QPushButton:hover {{background:{line};}}
      QFrame#AgentCardPanel QPushButton:disabled {{color:{muted};}}
      QScrollArea#AgentStream, QWidget#BudPaper, QTextBrowser, QPlainTextEdit#ComposerEditor,
      QTextEdit#ComposerEditor {{
        color:{ink};background:transparent;border:none;font-size:15px;}}
      QPushButton {{background:{surface};color:{ink}; border-radius:12px; border:1px solid {line};
        font-size:13px;font-weight:500;padding:6px 12px;}}
      QPushButton:hover,QPushButton:focus {{border-color:{active};}}
      QPushButton[part="activity"] {{color:{active};background:transparent;border:none;
        text-align:left;
        padding:4px;}}
      QPushButton[part="source"] {{background:transparent;border:none;
        text-align:left;
        padding:0;color:{ink};}}


      QComboBox {{color:{ink};background:{surface};border:1px solid {line};border-radius:8px;
        padding:5px;}}
    """)
    chat.accent = active
    chat.send_colors = (hue, soft, active)


def separator(stamp, previous):
    """A centred day heading when the day changes; just the time after a 30 minute pause."""
    now = datetime.now().astimezone()
    if previous is None or previous.date() != stamp.date():
        days = (now.date() - stamp.date()).days
        day = "Today" if days == 0 else "Yesterday" if days == 1 else stamp.strftime("%b %d")
        text = day
    elif (stamp - previous).total_seconds() >= 1800:
        text = stamp.strftime("%I:%M %p").lstrip("0")
    else:
        return None
    label = caption(text, "quiet")
    label.setContentsMargins(0, 14, 0, 8)
    label.setAccessibleName("Conversation date " + text)
    return label


def new_divider():
    """A quiet rule marking replies that arrived since the chat was last open."""
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 8, 0, 4)
    for side in (0, 1):
        if side:
            line.addWidget(caption("New", "byline"))
        rule = QFrame()
        rule.setFrameShape(QFrame.HLine)
        rule.setStyleSheet("color:rgba(128,128,128,70)")
        line.addWidget(rule, 1)
    row.setAccessibleName("New messages")
    return row


def mark_key(window, bud_id):
    from hashlib import sha256

    user = window.current_user()
    scope = (str(user.id) if user else "") + ":" + window.workspace_id + ":" + str(bud_id)
    return "budLastSeen/" + sha256(scope.encode()).hexdigest()


def read_mark(window, bud_id):
    """ISO time of the newest reply seen last time, or ''."""
    try:
        return str(window.settings.value(mark_key(window, bud_id), "") or "")
    except Exception:  # noqa: BLE001 - an unreadable mark only hides the divider
        return ""


def write_mark(window, bud_id, history):
    stamps = [
        r["created_at"] for r in history if r.get("role") == "assistant" and r.get("created_at")
    ]
    if stamps:
        window.settings.setValue(mark_key(window, bud_id), max(stamps))


def caption(text, part):
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setText(text)
    label.setProperty("part", part)
    return label


def icon(bud, size, state="idle"):
    label = caption("", "portrait")
    label.setPixmap(portrait(*bud["portrait"], state).pixmap(size, size))
    label.setFixedSize(size, size)
    label.setAccessibleName(bud["name"])
    return label


class Answer(QTextBrowser):
    def __init__(self, chat, text):
        super().__init__()
        self.chat = chat
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.anchorClicked.connect(self.open_public)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.set_message(text)

    def open_public(self, url):
        if safe_url(url.toString()):
            QDesktopServices.openUrl(url)

    def set_message(self, text):
        font = self.font()
        font.setFamily(chat_font())
        font.setPixelSize(15)
        doc = markdown_document(text, base_font=font)
        doc.setParent(self)
        doc.setDocumentMargin(0)
        doc.setIndentWidth(24)
        space_agent_response(doc)
        block = doc.begin()
        spans = []
        while block.isValid():
            fmt = block.blockFormat()
            fmt.setTopMargin(0 if block == doc.begin() or block.textList() else 5)
            fmt.setBottomMargin(0 if block == doc.lastBlock() else 3)
            fmt.setLineHeight(111, 1)
            QTextCursor(block).setBlockFormat(fmt)
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid() and frag.charFormat().isAnchor():
                    spans.append((frag.position(), frag.length(), frag.charFormat()))
                it += 1
            block = block.next()
        cursor = QTextCursor(doc)
        for start, length, fmt in spans:
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.KeepAnchor)
            if not safe_url(fmt.anchorHref()):
                fmt = QTextCharFormat()
            else:
                fmt.setFontUnderline(True)
                fmt.setForeground(QColor(self.chat.accent))
            cursor.setCharFormat(fmt)
        self.natural_width = int(doc.idealWidth()) + 4
        self.setDocument(doc)
        doc.documentLayout().documentSizeChanged.connect(self.fit)
        self.fit()

    def fit(self, *_):
        self.setFixedHeight(
            int(self.document().size().height())
            + 6
            + (
                self.horizontalScrollBar().sizeHint().height()
                if self.horizontalScrollBar().isVisible()
                else 0
            )
        )


def document_parts(text):
    """(title, excerpt) when a reply is a written document, else None.

    A document opens with, or contains, a markdown heading. The excerpt is the real start of
    the content under it, so the bubble stays short without saying anything the reply didn't.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    heading = next((i for i, line in enumerate(lines) if re.match(r"#{1,3}\s+\S", line)), None)
    if heading is None or len(text) <= 120:
        return None
    clean = re.compile(r"[#*_`>]+|^[-+]\s+|^\d+[.)]\s+")
    title = clean.sub("", lines[heading]).strip()
    words = [clean.sub("", line).strip() for line in lines[heading + 1 :]]
    excerpt = " ".join(w.rstrip(".") + "." if w and w[-1] not in ".?!:…" else w for w in words if w)
    if len(excerpt) > 150:
        excerpt = excerpt[:150].rsplit(" ", 1)[0].rstrip(".,;:") + "…"
    return title, excerpt


def view_label(title):
    short = title if len(title) <= 34 else title[:33].rstrip() + "…"
    first = short.split(" ")[0]
    lowered = (
        short[:1].lower() + short[1:] if first[:1].isupper() and first[1:].islower() else short
    )
    return "View " + lowered


class Message(QWidget):
    def __init__(self, chat, row):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(10)
        if row["role"] == "user":
            layout.addStretch()
            body = caption(row["body"], "bubble")
            body.setMinimumHeight(42)
            body.setIndent(0)
            body.setWordWrap(True)
            body.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            body.ensurePolished()
            self.user_body = body
            if row.get("reaction"):
                self.badge = caption(row["reaction"], "reaction")
                self.badge.setParent(self)
                self.badge.setAlignment(Qt.AlignCenter)
                self.badge.setFixedSize(38, 38)
                self.badge.setAccessibleName(chat.bud["name"] + " reacted " + row["reaction"])
                self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
                layout.setContentsMargins(4, 24, 4, 0)
            body.setFixedWidth(
                min(
                    int(chat.width() * 0.72),
                    max(64, body.fontMetrics().horizontalAdvance(row["body"][:300]) + 34),
                )
            )
            body.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
            stack = QVBoxLayout()
            stack.setSpacing(6)
            stack.addWidget(body, 0, Qt.AlignRight)
            self.receipt = caption("", "quiet")
            self.receipt.setAccessibleName("Delivery status")
            self.receipt.setContentsMargins(0, 0, 12, 0)
            self.receipt.hide()
            stack.addWidget(self.receipt, 0, Qt.AlignRight)
            layout.addLayout(stack)
            if hasattr(self, "badge"):
                self.badge.raise_()
            if row.get("pending") and not chat.host.reduced_motion:
                self.fly_in(chat, body)
            return
        self.chat = chat
        self.parts = QVBoxLayout()
        self.parts.setSpacing(8)
        layout.addLayout(self.parts)
        layout.addStretch()
        self.intro = None
        self.frame, self.answer = self.bubble()
        self.full_text = row["body"]
        self.view_link = QPushButton("", self.frame)
        self.view_link.setProperty("part", "viewlink")
        self.view_link.setFlat(True)
        underlined = self.view_link.font()
        underlined.setUnderline(True)
        self.view_link.setFont(underlined)
        self.view_link.setCursor(Qt.PointingHandCursor)
        self.view_link.setAutoDefault(False)
        self.view_link.clicked.connect(lambda: chat.show_reader(self.full_text))
        self.frame.layout().addWidget(self.view_link, 0, Qt.AlignLeft)
        self.view_link.hide()
        self.set_message(row["body"])
        # Hover actions float over the edge without changing the row width.
        self.copy = QPushButton("Copy")
        self.copy.setProperty("part", "hover")
        self.copy.setAccessibleName("Copy message")
        self.copy.setAutoDefault(False)
        self.copy.setCursor(Qt.PointingHandCursor)
        self.copy.setFixedHeight(22)
        self.copy.clicked.connect(self.copy_text)
        self.copy.hide()
        self.copy.setParent(self)
        # Reply quotes this message into the composer. It is plain text, not a thread.
        self.reply = QPushButton("Reply")
        self.reply.setProperty("part", "hover")
        self.reply.setAccessibleName("Reply to this message")
        self.reply.setAutoDefault(False)
        self.reply.setCursor(Qt.PointingHandCursor)
        self.reply.setFixedHeight(22)
        self.reply.clicked.connect(
            lambda: chat.quote_reply(
                self.full_text if self.view_link.isVisible() else self.answer.toPlainText()
            )
        )
        self.reply.hide()
        self.reply.setParent(self)
        self.setMouseTracking(True)
        if row.get("id") and not chat.bud.get("personal"):
            self.open_reply = QPushButton("Open", self)
            self.open_reply.setProperty("part", "hover")
            self.open_reply.setToolTip("Read alongside chat")
            self.open_reply.setAccessibleName(self.open_reply.toolTip())
            self.open_reply.setAutoDefault(False)
            self.open_reply.setFixedHeight(22)
            self.open_reply.clicked.connect(lambda: chat.show_reader(row["body"]))
            self.open_reply.hide()

    def fly_in(self, chat, body):
        """Carry the sent text from the composer into its place in the timeline.

        A real, short move of a snapshot: the message is already saved or saving, so this is
        only motion, never a claim about delivery. Falls back to a quick fade."""
        source = getattr(chat, "fly_from", None)
        chat.fly_from = None
        effect = QGraphicsOpacityEffect(body)
        effect.setOpacity(0.0)
        body.setGraphicsEffect(effect)

        def land():
            if isValid(body):
                body.setGraphicsEffect(None)

        if source is None:
            fade = QPropertyAnimation(effect, b"opacity", effect)
            fade.setDuration(175)
            fade.setStartValue(0.0)
            fade.setEndValue(1.0)
            fade.setEasingCurve(QEasingCurve.OutCubic)
            fade.finished.connect(land)
            fade.start()
            return
        ghost = QLabel(chat)
        ghost.setAttribute(Qt.WA_TransparentForMouseEvents)
        ghost.setAccessibleName("Sending message")
        ghost.setStyleSheet(body.styleSheet())
        ghost.setProperty("part", "bubble")
        ghost.setText(body.text())
        ghost.setFixedSize(body.size())
        ghost.move(source.x(), source.y() + max(0, (source.height() - body.height()) // 2))
        ghost.show()
        ghost.raise_()
        state = {}

        def cleanup(*_):
            if "anim" in state and isValid(state["anim"]):
                state["anim"].stop()
            if isValid(ghost):
                ghost.deleteLater()

        def start():
            if not isValid(body) or not isValid(ghost):
                cleanup()
                return
            target = body.mapTo(chat, QPoint(0, 0))
            move = QPropertyAnimation(ghost, b"pos", ghost)
            move.setDuration(240)
            move.setStartValue(ghost.pos())
            move.setEndValue(target)
            move.setEasingCurve(QEasingCurve.OutCubic)

            def done():
                land()
                cleanup()

            move.finished.connect(done)
            state["anim"] = move
            move.start()

        body.destroyed.connect(cleanup)
        QTimer.singleShot(90, ghost, start)

    def copy_text(self):
        from PySide6.QtGui import QGuiApplication

        text = self.answer.toPlainText()
        if self.view_link.isVisible():
            text = self.full_text
        elif self.intro and self.intro[0].isVisible():
            text = self.intro[1].toPlainText() + "\n\n" + text
        QGuiApplication.clipboard().setText(text)
        self.copy.setText("Copied")
        QTimer.singleShot(1400, self.copy, lambda: self.copy.setText("Copy"))

    def enterEvent(self, event):
        if hasattr(self, "copy"):
            self.copy.adjustSize()
            self.reply.adjustSize()
            self.reply.move(self.width() - self.reply.width() - 4, 0)
            self.copy.move(self.reply.x() - self.copy.width() - 4, 0)
            if hasattr(self, "open_reply"):
                self.open_reply.adjustSize()
                self.open_reply.move(self.copy.x() - self.open_reply.width() - 4, 0)
                self.open_reply.show()
            self.copy.show()
            self.reply.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if hasattr(self, "copy") and not (self.copy.hasFocus() or self.reply.hasFocus()):
            self.copy.hide()
            self.reply.hide()
            if hasattr(self, "open_reply"):
                self.open_reply.hide()
        super().leaveEvent(event)

    def bubble(self):
        frame = QFrame()
        frame.setMinimumHeight(42)
        frame.setObjectName("ReplyBubble")
        column = QVBoxLayout(frame)
        column.setContentsMargins(17, 10, 17, 4)
        answer = Answer(self.chat, "")
        column.addWidget(answer)
        self.parts.insertWidget(0, frame, 0, Qt.AlignLeft)
        return frame, answer

    def fit_reply(self):
        limit = max(64, int(self.width() * 0.875))
        natural = self.answer.natural_width if not self.answer.isHidden() else 0
        if self.view_link.isVisible():
            natural = max(
                natural, self.view_link.fontMetrics().horizontalAdvance(self.view_link.text())
            )
        self.frame.setFixedWidth(min(max(64, natural + 36), limit))
        if self.intro:
            frame, answer = self.intro
            frame.setFixedWidth(min(max(64, answer.natural_width + 36), limit))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "frame"):
            self.fit_reply()
        if hasattr(self, "user_body"):
            body = self.user_body
            ideal = max(
                64,
                max(
                    (
                        body.fontMetrics().horizontalAdvance(line)
                        for line in body.text()[:400].split("\n")
                    ),
                    default=0,
                )
                + 40,
            )
            body.setFixedWidth(min(ideal, int(self.width() * 0.87)))
            if hasattr(self, "badge"):
                self.badge.move(self.width() - body.width() - 20, 0)

    def set_message(self, text):
        self.full_text = text
        parts = None if self.chat.bud.get("personal") else document_parts(text)
        if parts is not None:
            title, excerpt = parts
            if self.intro:
                self.intro[0].hide()
            self.answer.setVisible(bool(excerpt))
            if excerpt:
                self.answer.set_message(excerpt)
            self.view_link.setText(view_label(title))
            self.view_link.setAccessibleName("Read " + title + " beside the chat")
            self.view_link.show()
            self.fit_reply()
            return
        self.answer.show()
        self.view_link.hide()
        self.set_message_text(text)

    def set_message_text(self, text):
        # Keep a short opening thought with its follow-up in one stored turn.
        first, _, rest = text.partition("\n\n")
        separate = (
            bool(rest.strip())
            and not re.match(r"^[-*] |^\d+[.)] ", rest.lstrip())
            and 0 < len(first) <= 130
            and first.endswith((".", "?", "!", "…"))
            and not re.search(r"[\n`#*>\[\]|_]", first)
            and not re.match(r"^(- |\d+[.)] )", first)
        )
        if separate:
            if self.intro is None:
                self.intro = self.bubble()
            frame, answer = self.intro
            if answer.toPlainText() != first:
                answer.set_message(first)
            frame.show()
        elif self.intro:
            self.intro[0].hide()
        self.answer.set_message(rest if separate else text)
        self.fit_reply()


def favicon(event):
    host = urlsplit(event["id"]).hostname if event["id"].startswith("https://") else ""
    asset = {
        "api.github.com": "github.ico",
        "github.com": "github.ico",
        "api.openalex.org": "openalex.png",
        "openalex.org": "openalex.png",
        "hn.algolia.com": "hn.ico",
        "news.ycombinator.com": "hn.ico",
    }.get(host)
    return QIcon(str(Path(__file__).parent / "assets" / "buds" / asset)) if asset else QIcon()


def site_icon(logo):
    label = caption("", "site")
    label.setFixedSize(20, 20)
    label.setAlignment(Qt.AlignCenter)
    label.setStyleSheet("background:white;border-radius:4px")
    label.setPixmap(logo.pixmap(16, 16))
    return label


class Activity(QFrame):
    def __init__(self, chat):
        super().__init__()
        self.setObjectName("Sources")
        self.items = {}
        self.chat = chat
        column = QVBoxLayout(self)
        column.setContentsMargins(14, 10, 14, 10)
        self.toggle = QPushButton()
        self.toggle.setProperty("part", "activity")
        self.toggle.setCheckable(True)
        self.toggle.setChecked(False)
        self.list = QWidget()
        self.lines = QVBoxLayout(self.list)
        self.lines.setContentsMargins(5, 1, 4, 3)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QWidget {background:transparent;}")
        self.scroll.setWidget(self.list)
        self.scroll.hide()
        self.toggle.toggled.connect(self.scroll.setVisible)
        self.toggle.toggled.connect(self.update_heading)
        heading = QHBoxLayout()
        self.logos = QHBoxLayout()
        self.logos.setSpacing(3)
        heading.addLayout(self.logos)
        heading.addWidget(self.toggle)
        heading.addStretch()
        column.addLayout(heading)
        column.addWidget(self.scroll)
        self.hide()

    def update_source(self, event):
        key = event["id"]
        url = safe_url(event.get("url"))
        status = event["status"]
        if key in self.items:
            label, previous = self.items[key]
            if (
                previous in ("Completed", "Unavailable", "Stopped", "Cited", "Opened")
                or previous == status
            ):
                return
        else:
            line = QHBoxLayout()
            host = urlsplit(url).hostname if url else event["name"]
            title = event.get("title")
            text = host + ("  ·  " + title if title else "")
            link = QPushButton(
                self.fontMetrics().elidedText(text, Qt.ElideRight, 300).replace("&", "&&")
            )
            if event.get("title"):
                link.setToolTip(event["title"])
            logo = favicon(event)
            if not logo.isNull():
                line.addWidget(site_icon(logo))
                if self.logos.count() < 3:
                    mark = site_icon(logo)
                    mark.setToolTip(host)
                    self.logos.addWidget(mark)
            link.setProperty("part", "source")
            if url:
                link.setToolTip((event.get("title") or "") + "\n" + url)
                link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
            else:
                link.setEnabled(False)
            line.addWidget(link)
            line.addStretch()
            label = caption("", "quiet")
            line.addWidget(label)
            self.lines.addLayout(line)
        label.setText(status + "  ·  " + datetime.now().strftime("%H:%M"))
        self.items[key] = (label, status)
        self.scroll.setFixedHeight(min(132, len(self.items) * 30 + 6))
        self.update_heading()
        self.show()

    def update_heading(self):
        arrow = "▾" if self.toggle.isChecked() else "▸"
        count = len(self.items)
        self.toggle.setText(f"{count} web {'source' if count == 1 else 'sources'}   {arrow}")

    def finish(self, status):
        for key in list(self.items):
            self.update_source(dict(id=key, status=status, name="Search"))


class Thinking(QFrame):
    def __init__(self, chat):
        super().__init__()
        self.setObjectName("ReplyBubble")
        self.setFixedHeight(40)
        self.setAccessibleName(chat.bud["name"] + " is typing")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 14, 8)
        row.setSpacing(5)
        row.addWidget(avatar(chat.bud, 22))
        self.line = caption("", "quiet")
        row.addWidget(self.line)
        self.dots = [caption("●", "quiet") for _ in range(3)]
        for dot in self.dots:
            row.addWidget(dot)
        self.phase = 0
        self.tick()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.setInterval(260)
        self.animate = not chat.host.reduced_motion
        self.hide()

    def begin(self, text):
        greeting = re.fullmatch(r"(hey|hi|hello|yo|hiya|hey there)[!.? ]*", text.strip(), re.I)
        self.line.setStyleSheet("")
        self.line.setText("👋" if greeting else "")
        self.line.setVisible(bool(greeting))
        self.show()

    def source(self, event):
        icon = favicon(event)
        if not icon.isNull():
            self.line.setStyleSheet("background:white;border-radius:4px;padding:1px")
            self.line.setPixmap(icon.pixmap(16, 16))
        else:
            self.line.setText("◎")
        self.line.setToolTip(event["name"])
        self.line.show()

    def tick(self):
        for i, dot in enumerate(self.dots):
            alpha = (185, 125, 78)[(i - self.phase) % 3]
            dot.setStyleSheet(f"color:rgba(145,145,145,{alpha});font-size:13px")
        self.phase += 1

    def showEvent(self, event):
        if self.animate:
            self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()


class SendButton(QPushButton):
    """Keep arrow and circle on the same center, independent of OS font metrics."""

    def __init__(self, chat):
        super().__init__()
        self.colors = chat.send_colors
        self.setFixedSize(32, 32)

    def paintEvent(self, event):
        hue, soft, active = self.colors
        paint = QPainter(self)
        paint.setRenderHint(QPainter.Antialiasing)
        paint.translate(QRectF(self.rect()).center())
        paint.setPen(Qt.NoPen)
        fill = QColor(hue if self.isEnabled() else soft)
        paint.setBrush(fill.darker(110) if self.isDown() else fill)
        paint.drawEllipse(QPointF(), 16, 16)
        paint.setPen(
            QPen(
                QColor("#101116" if self.isEnabled() else active),
                1.8,
                Qt.SolidLine,
                Qt.RoundCap,
                Qt.RoundJoin,
            )
        )
        paint.drawLine(QPointF(0, 6), QPointF(0, -6))
        paint.drawLine(QPointF(-5.5, -0.5), QPointF(0, -6))
        paint.drawLine(QPointF(0, -6), QPointF(5.5, -0.5))
        if self.hasFocus() and self.isEnabled():
            paint.setBrush(Qt.NoBrush)
            paint.setPen(QPen(QColor("#101116"), 1))
            paint.drawEllipse(QPointF(), 14, 14)
        paint.end()


class Input(QFrame):
    submitted = Signal(str)

    def __init__(self, chat):
        from aedrova.desktop.conversation import MessageEditor
        from aedrova.desktop.icons import assign

        super().__init__(chat)
        self.setObjectName("Composer")
        line = QHBoxLayout(self)
        line.setContentsMargins(11, 9, 9, 9)
        line.setSpacing(10)
        self.editor = MessageEditor()
        self.editor.setObjectName("ComposerEditor")
        self.editor.setStyleSheet(
            "QPlainTextEdit, QPlainTextEdit:focus { padding:2px 0px; border:none;"
            " background:transparent; }"
        )
        self.editor.setAccessibleName("Private message")
        self.editor.setPlaceholderText("Message " + chat.bud["name"] + "…")
        self.editor.setFixedHeight(32)
        self.setMinimumHeight(52)
        self.editor.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.editor.setAcceptDrops(False)
        self.context = context = QPushButton("+")
        context.setObjectName("Plus")
        context.setProperty("part", "small")
        context.setCheckable(True)
        context.setAccessibleName("Workspace context and connected apps")
        context.setToolTip(context.accessibleName())
        context.toggled.connect(chat.workspace_context.setVisible)
        context.toggled.connect(chat.source.setVisible)
        context.toggled.connect(lambda checked: context.setText("−" if checked else "+"))
        context.setFixedSize(30, 30)
        line.addWidget(context)
        line.addWidget(self.editor, 1)
        self.web = QPushButton()
        self.web.setProperty("part", "small")
        self.web.setFixedSize(30, 30)
        self.web.setAccessibleName("Research public sources")
        self.web.setToolTip(self.web.accessibleName())
        self.web.clicked.connect(chat.public_search)
        assign(self.web, "globe")
        line.addWidget(self.web)
        self.send = SendButton(chat)
        self.send.setAccessibleName("Send message")
        self.send.setObjectName("BudSend")
        self.send.setEnabled(False)
        line.addWidget(self.send, 0, Qt.AlignVCenter)
        self.editor.textChanged.connect(self.changed)
        self.send.clicked.connect(self.submit)
        self.editor.submitted.connect(self.submit)
        for child in (self.web, self.send, context):
            child.setAutoDefault(False)

    def changed(self):
        self.send.setEnabled(bool(self.editor.toPlainText().strip()))
        count = self.editor.document().lineCount()
        self.editor.setFixedHeight(min(120, 32 + max(0, count - 1) * 20))

    def submit(self):
        self.submitted.emit(self.editor.toPlainText().strip())

    def clear_submission(self, text):
        if self.editor.toPlainText().strip() == text:
            self.clear()

    def clear(self):
        self.editor.clear()
