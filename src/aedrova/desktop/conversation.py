"""Virtualized variable-height messages and keyboard-first composer."""

import re
from collections import OrderedDict
from datetime import datetime
from math import ceil, pi, sin
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import (
    QAbstractListModel,
    QEvent,
    QLocale,
    QPersistentModelIndex,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTime,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from aedrova.desktop import motion
from aedrova.desktop.attachment_previews import preview_height
from aedrova.desktop.controls import AppMenu
from aedrova.desktop.documents import (
    append_document_cards,
    plain_markdown,
    preview_document,
    save_document,
    split_documents,
)
from aedrova.desktop.emojis import QUICK_EMOJI, pick_emoji
from aedrova.desktop.materials import SpringButton, system_font
from aedrova.desktop.response_actions import (
    ACTION_PREFIX,
    SOURCE_PREFIX,
    HoverTip,
    append_response_actions,
    citations,
    closing_question,
    compact_citations,
    reply_action_label,
    reply_anchor_at,
    response_parts,
)
from aedrova.desktop.theme import LIGHT, Theme, link_color

MESSAGE_ROLE = Qt.ItemDataRole.UserRole + 1
MESSAGE_AIR = 4  # under every message
DECISION_HEIGHT = 30  # one quiet line under a decision's text
DAY_HEIGHT = 40  # room above a day's first message for its date line
UNREAD_HEIGHT = 38  # room above the first unread message for the "New messages" line


TEXT_SCALE = 1.0


def set_text_scale(value):
    """Scales every message font. Views must be laid out again after a change."""
    global TEXT_SCALE
    TEXT_SCALE = min(1.6, max(0.8, float(value)))


CLOCK_FORMAT = "system"


def set_clock_format(value):
    """'system', '12h' or '24h': how times of day read in messages."""
    global CLOCK_FORMAT
    CLOCK_FORMAT = value if value in ("system", "12h", "24h") else "system"


OWN_ON_RIGHT = False  # a team chat reads top to bottom, everyone on the left, with an avatar


def own_right(message):
    """True only when your own messages sit in a right-hand bubble."""
    return OWN_ON_RIGHT and message.mine and not message.agent


def font(size=13, bold=False):
    result = system_font(max(9, round(size * TEXT_SCALE)))
    result.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return result


def day_of(message):
    """The calendar date of a stored time, or None when it carries only a clock time."""
    for pattern in ("%Y-%m-%d %H:%M",):
        try:
            return datetime.strptime(message.time, pattern).date()
        except ValueError:
            continue
    return None


def day_name(day, now=None):
    now = now or datetime.now()
    days = (now.date() - day).days
    if days == 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if 1 < days < 7:
        return day.strftime("%A")
    text = f"{day.strftime('%b')} {day.day}"
    return text + (f", {day.year}" if day.year != now.year else "")


def paint_day_line(painter, rect, theme, text):
    """The day, as a small quiet label on the message edge, as in the design."""
    painter.save()
    painter.setFont(font(12))
    painter.setPen(QColor(theme.muted))
    painter.drawText(
        QRectF(rect.x() + 30, rect.y() + 4, rect.width() - 60, DAY_HEIGHT - 8),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        text,
    )
    painter.restore()


def paint_unread_line(painter, rect, theme):
    """Paint a wavy divider above the first missed message."""
    painter.save()
    color = QColor(theme.link)
    hairline = QColor(color)
    hairline.setAlpha(90)
    label = "New messages"
    painter.setFont(font(11, True))
    width = QFontMetrics(font(11, True)).horizontalAdvance(label)
    left, right = rect.x() + 28, rect.right() - 28
    middle = (left + right) / 2
    y = rect.y() + UNREAD_HEIGHT / 2 + 5
    painter.setPen(QPen(hairline, 1))
    for start, end in ((left, middle - width / 2 - 12), (middle + width / 2 + 12, right)):
        if end <= start:
            continue
        path = QPainterPath(QPointF(start, y))
        for offset in range(1, ceil(end - start)):
            path.lineTo(QPointF(start + offset, y + 2 * sin(offset * pi / 5)))
        path.lineTo(QPointF(end, y))
        painter.drawPath(path)
    painter.setPen(color)
    painter.drawText(
        QRectF(middle - width / 2 - 4, y - 11, width + 8, 22), Qt.AlignmentFlag.AlignCenter, label
    )
    painter.restore()


# Extra space on each side of the message list, added to the 28px each row already keeps.
SIDE_ROOM = 0


class ConversationModel(QAbstractListModel):
    def __init__(self, messages=None, parent=None, *, allow_threads=True):
        super().__init__(parent)
        self.messages = list(messages or [])
        self.allow_threads = allow_threads

    def rowCount(self, parent=None):  # noqa: N802
        return 0 if parent is not None and parent.isValid() else len(self.messages)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.messages):
            return None
        message = self.messages[index.row()]
        if role == MESSAGE_ROLE:
            return message
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            decision = "Confirmed decision. " if message.decision else ""
            view = self.parent()
            body = view.display_body(message) if hasattr(view, "display_body") else message.body
            return (
                f"{message.author}, {human_time(message.time)}. {decision}{body}. "
                f"{message.attachment} {len(message.replies)} replies."
            )
        if role == Qt.ItemDataRole.AccessibleDescriptionRole:
            return (
                "Press Return to open the thread, or use the context menu to copy the message."
                if self.allow_threads
                else "Use the context menu to copy the message."
            )
        return None

    def replace(self, messages):
        self.beginResetModel()
        self.messages = list(messages)
        self.endResetModel()

    def append(self, message):
        row = len(self.messages)
        self.beginInsertRows(self.index(-1, -1), row, row)
        self.messages.append(message)
        self.endInsertRows()

    def refresh(self, message_id):
        for row, message in enumerate(self.messages):
            if message.id == message_id:
                index = self.index(row)
                self.dataChanged.emit(index, self.index(min(row + 1, len(self.messages) - 1)), [])
                break


def reaction_chips(message, width, top):
    x, y = 70, top
    result = []
    for reaction in message.reactions:
        text = f"{reaction['emoji']} {reaction['count']}"
        size = max(52, QFontMetrics(font(12)).horizontalAdvance(text) + 22)
        if x + size > width - 20 and x > 70:
            x, y = 70, y + 34
        left = width - 28 - (x - 70) - size if own_right(message) else x
        result.append((QRectF(left, y, size, 28), reaction, text))
        x += size + 6
    return result


_CODE = re.compile(r"(```.*?```|~~~.*?~~~|`[^`\n]*`)", re.S)
_BARE_URL = re.compile(r"(?<![\w/@<\[\"'=])(?<!\]\()(https?://[^\s<>]+)", re.I)
_OPENING = {")": "(", "]": "[", "}": "{"}
_TRAILING = ".,;:!?'\"*_~"


def _link_end(url):
    """Trim sentence punctuation and an unmatched closing bracket from a pasted address."""
    while url:
        last = url[-1]
        if last in _TRAILING or (last in _OPENING and url.count(last) > url.count(_OPENING[last])):
            url = url[:-1]
            continue
        break
    return url


def autolink_urls(text):
    """Wrap bare web addresses as <links>, leaving code, existing links and images alone."""

    def wrap(match):
        url = _link_end(match.group(1))
        if len(url) <= len("https://") or not urlsplit(url).hostname:
            return match.group(0)
        return "<" + url + ">" + match.group(1)[len(url) :]

    pieces = _CODE.split(text)
    for index in range(0, len(pieces), 2):  # odd pieces are code
        pieces[index] = _BARE_URL.sub(wrap, pieces[index])
    return "".join(pieces)


def message_urls(body):
    return list(dict.fromkeys(re.findall(r"https?://[^\s<>\)]+", body)))[:3]


def human_time(raw, now=None, *, clock_only=False):
    """'5:00 AM', 'Yesterday 5:00 AM', 'Mon 5:00 AM' or 'Sep 27, 5:00 AM' from a stored time."""
    moment = None
    for pattern in ("%Y-%m-%d %H:%M", "%H:%M", "%I:%M %p"):
        try:
            moment = datetime.strptime(raw, pattern)
            break
        except ValueError:
            continue
    if moment is None:
        return raw
    if CLOCK_FORMAT == "24h":
        clock = f"{moment.hour:02d}:{moment.minute:02d}"
    elif CLOCK_FORMAT == "12h":
        clock = f"{moment.hour % 12 or 12}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"
    else:
        clock = QLocale.system().toString(
            QTime(moment.hour, moment.minute), QLocale.FormatType.ShortFormat
        )
    if clock_only or "-" not in raw:
        return clock
    now = now or datetime.now()
    days = (now.date() - moment.date()).days
    if days == 0:
        return clock
    if days == 1:
        return "Yesterday " + clock
    if 1 < days < 7:
        return moment.strftime("%a ") + clock
    date = f"{moment.strftime('%b')} {moment.day}"
    if moment.year != now.year:
        date += f" {moment.year}"
    return date + ", " + clock


def agent_words(body):
    """What the agent said, without its choices or the documents it created."""
    return split_documents(response_parts(body)[0])[0]


class SafeDocument(QTextDocument):
    def loadResource(self, resource_type, url):

        return None


def markdown_document(text, *, base_font=None):
    document = SafeDocument()
    if base_font is not None:
        document.setDefaultFont(base_font)
    document.setMarkdown(autolink_urls(text), QTextDocument.MarkdownFeature.MarkdownNoHTML)
    return document


HEADING_SCALE = {1: 1.3, 2: 1.18, 3: 1.06}
HEADING_SPACE = {1: (20, 6), 2: (18, 5), 3: (14, 4)}  # above, below


def response_mono():
    """The code face for inline code, falling back through what each system ships."""
    font = QFont()
    font.setFamilies(["SF Mono", "Menlo", "Consolas", "Monaco", "Courier New"])
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


def space_agent_response(document):
    """Agent replies read as typeset text: a calm heading scale, room to breathe, quiet code."""
    base = document.defaultFont().pointSizeF()
    mono = response_mono()
    palette = QApplication.palette()
    shade = QColor(palette.color(QPalette.ColorRole.Text))
    shade.setAlpha(15)
    block = document.begin()
    last = None
    while block.isValid():
        lists = block.textList()
        if lists is not None:
            shape = lists.format()
            if shape.indent() > 2:
                shape.setIndent(2)
                lists.setFormat(shape)
        layout = block.blockFormat()
        if layout.hasProperty(0x100200) or QTextCursor(block).currentTable() is not None:
            block = block.next()  # code and table cells are typeset by their own blocks
            continue
        list_item = block.textList() is not None
        level = layout.headingLevel()
        top_margin, bottom_margin = 4, 10
        if level:
            top_margin, bottom_margin = HEADING_SPACE.get(level, (14, 4))
            layout.setHeadingLevel(0)
        elif list_item:
            nested = block.textList().format().indent() > 1
            top_margin, bottom_margin = 0, 2 if nested else 5
            if nested:
                layout.setLeftMargin(-16)  # a sub-list tucks in under its parent item
        if block.blockNumber() == 0:
            top_margin = 0
        layout.setTopMargin(top_margin)
        layout.setBottomMargin(bottom_margin)
        layout.setLineHeight(150, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        layout.setNonBreakableLines(False)
        cursor = QTextCursor(block)
        cursor.setBlockFormat(layout)
        if level:
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            cursor.movePosition(
                QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor
            )
            heading = QTextCharFormat()
            heading.setFontWeight(QFont.Weight.DemiBold)
            if base > 0:
                heading.setFontPointSize(base * HEADING_SCALE.get(level, 1.0))
            cursor.mergeCharFormat(heading)
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            if fragment.isValid() and fragment.charFormat().fontFixedPitch():
                cursor = QTextCursor(document)
                cursor.setPosition(fragment.position())
                cursor.setPosition(
                    fragment.position() + fragment.length(), QTextCursor.MoveMode.KeepAnchor
                )
                code = QTextCharFormat()
                code.setFontFamilies(mono.families())
                if base > 0:
                    code.setFontPointSize(base * 0.92)
                code.setBackground(shade)
                cursor.mergeCharFormat(code)
            iterator += 1
        last = block
        block = block.next()
    if last is not None:
        layout = last.blockFormat()
        layout.setBottomMargin(0)
        QTextCursor(last).setBlockFormat(layout)


def markdown_html(
    text,
    *,
    base_font=None,
    agent=False,
    options=None,
    rating="",
    file_summary=None,
    show_choices=True,
    copied=False,
    documents=(),
):
    document = markdown_document(text, base_font=base_font)
    action_images = set()
    if options is not None:
        palette = QApplication.palette()
        dark = palette.color(QPalette.ColorRole.Window).lightness() < 128
        action_images = append_response_actions(
            document,
            options,
            rating,
            choice_color=link_color(dark),
            action_color=palette.color(QPalette.ColorRole.PlaceholderText).name(),
            file_summary=file_summary,
            card_background=palette.color(QPalette.ColorRole.AlternateBase).name(),
            show_choices=show_choices,
            copied=copied,
            documents=documents,
        )
    elif agent:
        compact_citations(document, color=QApplication.palette().link().color().name())
        if documents:
            append_document_cards(
                QTextCursor(document),
                documents,
                prefix=ACTION_PREFIX,
                link_color=QApplication.palette().link().color().name(),
                background=QApplication.palette().color(QPalette.ColorRole.AlternateBase).name(),
            )
    if agent:
        space_agent_response(document)

    def keep_action_image(match):
        source = re.search(r'\bsrc="([^"]+)"', match.group())
        return match.group() if source and source[1] in action_images else ""

    return re.sub(r"<img\b[^>]*>", keep_action_image, document.toHtml(), flags=re.IGNORECASE)


def choice_card_height(count):
    return count * 45 + 52 + 8


class MessageDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.theme = LIGHT
        self.documents = OrderedDict()
        self.reveal = {}  # messages whose reply actions are inked: hovered, selected or rated

    def document(self, message, width):
        if own_right(message):
            width = min(width, int((width + 94) * 0.72))
        width = max(80, min(880, width))
        display = self.view.display_body(message)
        hint = self.view.translation_hint(message)
        rating = self.view.reply_feedback.get(message.id, "")
        copied = message.id in self.view.reply_copied
        summary = self.view.build_summaries.get(message.id, (None, None, None))[1]
        key = (
            message.id,
            display,
            hint,
            width,
            self.theme.name,
            message.agent,
            message.mine,
            rating,
            summary,
            copied,
            self.reveal.get(message.id, False),
        )
        if key not in self.documents:
            document = SafeDocument()
            document.setDefaultFont(font(14))
            document.setDefaultStyleSheet(
                "a { color: " + self.theme.link + "; } pre { white-space: pre-wrap; }"
            )
            document.setDocumentMargin(0)
            wrap = document.defaultTextOption()
            wrap.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            document.setDefaultTextOption(wrap)
            text = re.sub(
                r"<@(?:dot:|ai:)?([a-f0-9-]{36})\|([^>\n]{1,80})>",
                lambda m: "@" + m[2],
                display,
            )
            voice_only = message.attachment.lower().endswith(".wav") and message.body.startswith(
                "Shared a file:"
            )
            if voice_only:
                text = ""
                hint = ""
            if hint:
                text += "\n\n_" + hint + "_"
            if message.agent:
                from aedrova.desktop.response_document import compose_agent_document

                compose_agent_document(document, autolink_urls(text), font(14))
            else:
                document.setMarkdown(
                    autolink_urls(text), QTextDocument.MarkdownFeature.MarkdownNoHTML
                )
            if message.agent:
                append_response_actions(
                    document,
                    response_parts(message.body)[1],
                    rating,
                    choice_color=link_color(self.theme.name == "dark"),
                    action_color=(
                        self.theme.secondary
                        if self.reveal.get(message.id) or rating or copied
                        else self.theme.bg
                    ),
                    file_summary=summary,
                    card_background=self.theme.surface,
                    show_choices=False,  # the newest reply offers buttons instead
                    copied=copied,
                    documents=split_documents(response_parts(message.body)[0])[1],
                )
                space_agent_response(document)
            block = document.begin()
            anchor_ranges = []
            while block.isValid():
                if not message.agent:
                    block_format = block.blockFormat()
                    block_format.setLineHeight(
                        135, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value
                    )
                    block_format.setTopMargin(1)
                    block_format.setBottomMargin(2)
                    block_format.setNonBreakableLines(False)
                    QTextCursor(block).setBlockFormat(block_format)
                fragments = block.begin()
                while not fragments.atEnd():
                    fragment = fragments.fragment()
                    if fragment.isValid() and fragment.charFormat().isAnchor():
                        action = fragment.charFormat().anchorHref()
                        color = self.theme.link
                        if action.startswith(ACTION_PREFIX):
                            if not action.startswith(
                                (ACTION_PREFIX + "choice-", ACTION_PREFIX + "document-")
                            ):
                                color = self.theme.muted
                            elif self.theme.name == "dark":
                                color = link_color(True)
                        web = urlsplit(action).scheme in ("http", "https")
                        anchor_ranges.append((fragment.position(), fragment.length(), color, web))
                    fragments += 1
                block = block.next()
            for start, length, color, web in anchor_ranges:
                cursor = QTextCursor(document)
                cursor.setPosition(start)
                cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
                style = cursor.charFormat()
                style.setForeground(QColor(color))
                if web:
                    style.setFontUnderline(True)  # an address reads as a link, as in any messenger
                cursor.mergeCharFormat(style)
            document.setTextWidth(width)
            self.documents[key] = document
            if len(self.documents) > 512:
                self.documents.popitem(last=False)
        self.documents.move_to_end(key)
        return self.documents[key]

    def day_text(self, index):
        """The date line above this message, when it is the first of its day."""
        message = index.data(MESSAGE_ROLE)
        day = day_of(message) if message else None
        if day is None:
            return ""
        if index.row():
            previous = index.model().index(index.row() - 1, 0).data(MESSAGE_ROLE)
            if previous and day_of(previous) == day:
                return ""
        return day_name(day)

    def day_extra(self, index):
        return DAY_HEIGHT if self.day_text(index) else 0

    def unread_extra(self, index):
        message = index.data(MESSAGE_ROLE)
        return UNREAD_HEIGHT if message and message.id == getattr(self.view, "unread_id", "") else 0

    def grouped(self, index):
        """Group nearby messages by actual sender, without merging their data or actions."""
        if index.row() == 0:
            return False
        message = index.data(MESSAGE_ROLE)
        if message.id == getattr(self.view, "unread_id", ""):
            return False
        previous = index.model().index(index.row() - 1, 0).data(MESSAGE_ROLE)
        if (
            not previous
            or message.unsent
            or previous.unsent
            or message.decision
            or (message.delivery and message.delivery not in {"Sending…", "Retrying…"})
            or message.edited
            or message.saved
            or message.pinned
        ):
            return False
        if message.id == getattr(self.view, "agent_message_id", None) or previous.id == getattr(
            self.view, "agent_message_id", None
        ):
            return False
        if (message.sender_id or message.author) != (previous.sender_id or previous.author):
            return False
        for pattern in ("%Y-%m-%d %H:%M", "%H:%M", "%I:%M %p"):
            try:
                delta = (
                    datetime.strptime(message.time, pattern)
                    - datetime.strptime(previous.time, pattern)
                ).total_seconds()
                return 0 <= delta <= 300
            except ValueError:
                continue
        return False

    def body_x(self, index, rect, document):
        """Use the same origin for painting, links, selection and send animations."""
        message = index.data(MESSAGE_ROLE)
        if own_right(message):
            return rect.x() + rect.width() - 40 - ceil(document.idealWidth())
        return rect.x() + 70

    def body_offset(self, index):
        base = 5 if self.grouped(index) else 12 + QFontMetrics(font(14, True)).height() + 6
        message = index.data(MESSAGE_ROLE)
        return (
            base
            + self.unread_extra(index)
            + self.day_extra(index)
            + (9 if own_right(message) else 0)
        )

    def sizeHint(self, option, index):  # noqa: N802
        message = index.data(MESSAGE_ROLE)
        width = self.view.viewport().width()
        if message.id == getattr(self.view, "agent_message_id", None):
            return QSize(width, self.view.agent_feed.content_height(width))
        document = self.document(message, width - 94)
        extra = (
            (DECISION_HEIGHT if message.decision else 0)
            + (preview_height(message.attachment) if message.attachment else 0)
            + (26 if message.replies and self.view.allow_threads else 0)
        )
        if own_right(message):
            extra += 4
        chips = reaction_chips(message, width, 0)
        reaction_height = int(chips[-1][0].bottom()) + 8 if chips else 0
        options = self.view.interactive_choices(message)
        if options:
            extra += choice_card_height(len(options))
        return QSize(
            width,
            self.body_offset(index)
            + ceil(document.size().height())
            + extra
            + MESSAGE_AIR
            + reaction_height,
        )

    def paint(self, painter: QPainter, option, index):
        message = index.data(MESSAGE_ROLE)
        if message.id == getattr(self.view, "agent_message_id", None):
            return
        t = self.theme
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = option.rect
        painter.setClipRect(rect)
        day = self.day_extra(index)
        if day:
            paint_day_line(painter, rect, t, self.day_text(index))
            rect = rect.adjusted(0, day, 0, 0)
        extra = self.unread_extra(index)
        if extra:
            paint_unread_line(painter, rect, t)
            rect = rect.adjusted(0, extra, 0, 0)
        offset = self.body_offset(index) - extra - day
        animation = self.view.send_animations.get(message.id)
        if animation is not None:  # a rise into place, never a scale: text stays sharp
            progress = float(animation.currentValue() or 0)
            painter.translate(0, round(animation.rise * (1 - progress)))
            painter.setOpacity(progress)
        selected = option.state & QStyle.StateFlag.State_Selected
        hovered = option.state & QStyle.StateFlag.State_MouseOver
        # No block behind a message: its edges showed as hard lines across the background.
        if selected:
            painter.fillRect(
                QRectF(rect.x() + 8, rect.y() + 12, 2, rect.height() - 24), QColor(t.accent)
            )
        if selected and option.state & QStyle.StateFlag.State_HasFocus:
            painter.setPen(QColor(t.accent))
            focus = QRectF(rect).adjusted(3, 1, -3, -1)
            if t.name == "dark":
                focus = QRectF(rect).adjusted(20, 3, -20, -3)
                focus.setWidth(min(focus.width(), 920))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(focus, 7, 7)
        grouped = self.grouped(index)
        outgoing = own_right(message)
        self.reveal[message.id] = bool(hovered or selected)
        document = self.document(message, rect.width() - 94)
        text_x = self.body_x(index, rect, document)
        x, y = text_x, rect.y() + offset
        if grouped and hovered:
            painter.setPen(QColor(t.secondary))
            painter.setFont(font(10))
            painter.drawText(
                QRectF(rect.x() + 6, rect.y() + 5, 62, 18),
                Qt.AlignmentFlag.AlignCenter,
                human_time(message.time, clock_only=True),
            )
        if not grouped:
            x, y = rect.x() + 28, rect.y() + 14
            if not outgoing:
                photo = getattr(self.view, "avatar_images", {}).get(
                    getattr(self.view, "avatar_paths", {}).get(message.sender_id)
                )
                has_photo = photo is not None and not photo.isNull()
                painter.setPen(Qt.PenStyle.NoPen)
                if not message.agent:
                    painter.setBrush(QColor(t.avatars[message.tone % len(t.avatars)]))
                    painter.drawEllipse(QRectF(x, y, 28, 28))
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(font(11, True))
                if not message.agent and not has_photo:
                    painter.drawText(
                        QRectF(x, y, 28, 28), Qt.AlignmentFlag.AlignCenter, message.initials
                    )
                if message.agent:
                    bud_avatar = self.view.agent_bud_avatar(message)
                    if bud_avatar:
                        from aedrova.desktop.ai_teammates import paint_character

                        paint_character(painter, QRectF(x - 4, rect.y() + 8, 36, 34), bud_avatar)
                    else:
                        circle = QRectF(x, rect.y() + 14, 28, 28)
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(QColor(t.text))
                        painter.drawEllipse(circle)
                        painter.setPen(QColor(t.bg))
                        painter.setFont(font(11, True))
                        painter.drawText(
                            circle,
                            Qt.AlignmentFlag.AlignCenter,
                            (message.author[:1] or "B").upper(),
                        )
                if not message.agent and has_photo:
                    painter.save()
                    clip = QPainterPath()
                    clip.addEllipse(QRectF(x, y, 28, 28))
                    painter.setClipPath(clip)
                    painter.drawPixmap(int(x), int(y), 28, 28, photo)
                    painter.restore()
                x += 42
            painter.setPen(QColor(t.text))
            header_height = QFontMetrics(font(14, True)).height() + 6
            available = max(0, rect.width() - 94)
            badge_width = 0  # a decision shows as its own card below the text
            delivery = message.delivery
            timestamp = delivery or (
                human_time(message.time, clock_only=self.view.allow_threads)
                + (" · edited" if message.edited else "")
                + (" · saved" if message.saved else "")
            )
            time_metrics = QFontMetrics(font(12))
            time_width = min(
                time_metrics.horizontalAdvance(timestamp) + 2,
                max(0, int((available - badge_width) * 0.65)),
            )
            name_width = max(
                0,
                min(
                    QFontMetrics(font(14)).horizontalAdvance(
                        message.author + (" · Agent" if message.agent else "")
                    )
                    + 4,
                    available - time_width - badge_width - 12,
                ),
            )
            if outgoing:
                x = rect.x() + rect.width() - 28 - name_width - time_width - badge_width - 12
            line_flags = Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine
            painter.setFont(font(14))
            painter.drawText(
                QRectF(x, y, name_width, header_height - 6),
                line_flags,
                painter.fontMetrics().elidedText(
                    message.author + (" · Agent" if message.agent else ""),
                    Qt.TextElideMode.ElideRight,
                    int(name_width),
                ),
            )
            painter.setFont(font(12))
            painter.setPen(QColor(t.muted))
            painter.drawText(
                QRectF(x + name_width + 8, y, time_width, header_height - 6),
                line_flags,
                time_metrics.elidedText(timestamp, Qt.TextElideMode.ElideRight, int(time_width)),
            )
            if False:
                bx = x + name_width + time_width + 20
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(t.surface))
                painter.drawRoundedRect(QRectF(bx, y, 66, header_height - 6), 8, 8)
                painter.setPen(QColor(t.muted))
                painter.setFont(font(9, True))
                painter.drawText(
                    QRectF(bx, y, 66, header_height - 6),
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine,
                    "DECISION",
                )
        if outgoing and not document.isEmpty():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(t.hover))
            painter.drawRoundedRect(
                QRectF(
                    text_x - 12,
                    rect.y() + offset - 9,  # leading sits below the text: lift the box to centre it
                    ceil(document.idealWidth()) + 24,
                    document.size().height() + 12,
                ),
                15,
                15,
            )
        painter.save()
        painter.translate(text_x, rect.y() + offset)
        self.view.paint_text_selection(painter, message, document)
        context = QAbstractTextDocumentLayout.PaintContext()
        context.palette.setColor(
            QPalette.ColorRole.Text, QColor(t.text if t.name == "dark" else t.secondary)
        )
        document.documentLayout().draw(painter, context)
        painter.restore()
        x = rect.x() + 70
        bottom = rect.y() + offset + document.size().height() + (4 if outgoing else 0)
        if message.decision:
            line = QRectF(x, bottom + 4, rect.width() - 96, DECISION_HEIGHT - 8)
            painter.setPen(QPen(QColor(t.text), 1.4))
            check = QPainterPath(QPointF(line.x() + 1, line.y() + 10))
            check.lineTo(line.x() + 4, line.y() + 13)
            check.lineTo(line.x() + 9, line.y() + 6)
            painter.drawPath(check)
            painter.setFont(font(13, True))
            painter.setPen(QColor(t.text))
            painter.drawText(
                QRectF(line.x() + 16, line.y(), 70, line.height()),
                Qt.AlignmentFlag.AlignVCenter,
                "Decision",
            )
            painter.setPen(QColor(t.muted))
            painter.setFont(font(13))
            painter.drawText(
                QRectF(line.x() + 84, line.y(), line.width() - 84, line.height()),
                Qt.AlignmentFlag.AlignVCenter,
                f"· confirmed by {message.author}",
            )
            bottom += DECISION_HEIGHT
        if outgoing:
            x = rect.x() + rect.width() - 28 - min(350, rect.width() - 96)
        if message.attachment:
            voice = message.attachment.lower().endswith(".wav")
            playback = getattr(self.view, "voice_playback", {})
            active = playback.get("id") == message.attachment_id
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(t.surface))
            card_width = min(350, rect.width() - 96)
            height = preview_height(message.attachment)
            painter.drawRoundedRect(QRectF(x, bottom + 10, card_width, height - 14), 6, 6)
            tile = QRectF(x + 12, bottom + 20, 30, 24)
            if not voice:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(t.bg))
                painter.drawRoundedRect(tile, 7, 7)
            painter.setPen(QColor(t.muted if not voice else t.accent))
            painter.setFont(font(9, True))
            painter.drawText(
                tile,
                Qt.AlignmentFlag.AlignCenter,
                ("Ⅱ" if active and playback.get("playing") else "▶")
                if voice
                else (Path(message.attachment).suffix.lstrip(".")[:4].upper() or "FILE"),
            )
            painter.setFont(font(12))
            painter.setPen(QColor(t.text))
            if voice:
                from aedrova.desktop.voice_waveform import paint

                duration = playback.get("duration", 0) if active else 0
                named_duration = re.search(r"voice-message-(\d+)s\.wav$", message.attachment)
                seconds = duration // 1000 or (int(named_duration[1]) if named_duration else 0)
                elapsed = playback.get("position", 0) // 1000 if active else seconds
                clock = f"{elapsed // 60:02d}:{elapsed % 60:02d}"
                paint(
                    painter,
                    QRectF(x + 46, bottom + 23, max(1, card_width - 120), 20),
                    t,
                    playback.get("waveform", ()) if active else (),
                    min(1, playback.get("position", 0) / duration) if duration else 0,
                )
                painter.drawText(QRectF(x + card_width - 62, bottom + 23, 52, 18), clock)
            elided = painter.fontMetrics().elidedText(
                (
                    (
                        f"{playback.get('position', 0) // 1000}s / "
                        f"{playback.get('duration', 0) // 1000}s"
                        if active
                        else "Play"
                    )
                    if voice
                    else message.attachment
                ),
                Qt.TextElideMode.ElideRight,
                int(card_width - 60),
            )
            if not voice:
                painter.drawText(QRectF(x + 48, bottom + 23, card_width - 55, 18), elided)
            if height > 58:
                preview = getattr(self.view, "attachment_previews", {}).get(message.attachment_id)
                area = QRectF(x + 12, bottom + 48, card_width - 24, height - 58)
                from PySide6.QtGui import QPixmap

                if isinstance(preview, QPixmap):
                    scaled = preview.scaled(
                        area.size().toSize(),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )

                    painter.fillRect(
                        QRectF(
                            area.x(),
                            area.y() + (area.height() - scaled.height()) / 2,
                            scaled.width(),
                            scaled.height(),
                        ),
                        QColor(t.preview),
                    )
                    painter.drawPixmap(
                        int(area.x()), int(area.y() + (area.height() - scaled.height()) / 2), scaled
                    )
                else:
                    if preview is None:
                        placeholder = QColor(t.secondary)
                        placeholder.setAlpha(30)
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(placeholder)
                        for line, fraction in enumerate((0.88, 0.7, 0.48)):
                            painter.drawRoundedRect(
                                QRectF(area.x(), area.y() + line * 16, area.width() * fraction, 7),
                                3,
                                3,
                            )
                    else:
                        painter.setFont(font(10))
                        painter.drawText(area, Qt.TextFlag.TextWordWrap, preview)
            bottom += height
        if message.replies and self.view.allow_threads:
            painter.setFont(font(11, True))
            painter.setPen(QColor(t.accent))
            count = len(message.replies)
            painter.drawText(
                QRectF(rect.x() + 70, bottom + 7, rect.width() - 102, 20),
                Qt.AlignmentFlag.AlignRight if outgoing else Qt.AlignmentFlag.AlignLeft,
                f"{count} {'reply' if count == 1 else 'replies'}  ›",
            )
        if message.reactions:
            chip_top = bottom + (30 if message.replies and self.view.allow_threads else 8)
            for box, reaction, text in reaction_chips(message, rect.width(), chip_top):
                box.translate(rect.x(), 0)
                pill = QRectF(box).adjusted(0.5, 3.5, -0.5, -3.5)
                painter.setPen(QPen(QColor(t.muted if reaction.get("mine") else t.border), 1))
                painter.setBrush(QColor(t.accent_bg if reaction.get("mine") else t.bg))
                painter.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
                painter.setPen(QColor(t.accent_text if reaction.get("mine") else t.secondary))
                painter.setFont(font(12))
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()


class UnreadJump(QToolButton):
    """A small round up arrow that returns to the first unread message."""

    SIZE = 34

    def __init__(self, view):
        super().__init__(view.viewport())
        self.view = view
        self.setObjectName("UnreadJump")
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Jump to first unread message")
        self.setAccessibleName("Jump to first unread message")
        self.hide()

    def paintEvent(self, event):  # noqa: N802
        t = self.view.delegate.theme
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.setBrush(QColor(t.surface))
        painter.setPen(QPen(QColor(t.border), 1))
        painter.drawEllipse(box)
        painter.setPen(QPen(QColor(t.link), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        cx, cy = box.center().x(), box.center().y()
        painter.drawLine(QPointF(cx, cy + 6), QPointF(cx, cy - 6))
        painter.drawLine(QPointF(cx - 5, cy - 1), QPointF(cx, cy - 6))
        painter.drawLine(QPointF(cx + 5, cy - 1), QPointF(cx, cy - 6))


class WorkingPill(QPushButton):
    """A small, quiet cue that the agent is still working, shown when its feed is off screen.

    It is the same four dots as the live feed and the latest step, nothing more. Clicking it
    returns to the live end of the conversation.
    """

    HEIGHT = 32
    PAD = 12
    ARROW = 22

    def __init__(self, view):
        super().__init__(view.viewport())
        from aedrova.desktop.agent_components import FourDots

        self.view = view
        self.setObjectName("WorkingPill")
        self.setFixedHeight(self.HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("The agent is still working. Show the latest.")
        self.dots = FourDots(self, spacing=7, radius=2.2)
        self.dots.move(self.PAD, (self.HEIGHT - self.dots.height()) // 2)
        self.hide()

    def set_waiting(self, waiting):
        """Waiting for the person is not working: the dots rest and the colour changes."""
        self.setProperty("waiting", bool(waiting))
        self.dots.set_resting(bool(waiting))
        self.update()

    def fit(self, available):
        """Wide enough for the step, never wider than the list."""
        metrics = self.fontMetrics()
        room = max(120, available - 24)
        left = self.PAD + self.dots.width() + 8
        wanted = left + metrics.horizontalAdvance(self.text()) + self.ARROW + self.PAD + 8
        width = min(room, wanted)
        self.setFixedWidth(max(width, left + self.ARROW + self.PAD + 40))

    def paintEvent(self, event):  # noqa: N802
        t = self.view.delegate.theme
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.setBrush(QColor(t.surface))
        painter.setPen(QPen(QColor(t.border), 1))
        painter.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        left = self.PAD + self.dots.width() + 8
        painter.setPen(QColor(t.link if self.property("waiting") else t.secondary))
        painter.setFont(self.font())
        text = self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideRight, self.width() - left - self.ARROW - self.PAD
        )
        painter.drawText(
            QRectF(left, 0, self.width() - left, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            text,
        )
        painter.setPen(QPen(QColor(t.muted), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        cx, cy = self.width() - self.PAD - 4, self.height() / 2
        painter.drawLine(QPointF(cx - 4, cy - 2), QPointF(cx, cy + 2))
        painter.drawLine(QPointF(cx + 4, cy - 2), QPointF(cx, cy + 2))


TWO_LINES_HEIGHT = 45.875  # the introduction text at its calibrated width, two wrapped lines


class MessageView(QListView):
    thread_requested = Signal(str)
    reaction_requested = Signal(str, str, bool)
    unsend_requested = Signal(str)
    action_requested = Signal(str, str)
    files_dropped = Signal(list)
    link_requested = Signal(str)
    agent_choice_requested = Signal(str, str)
    agent_choice_submitted = Signal(str, str, bool, str)

    def __init__(self, parent=None, *, allow_threads=True):
        super().__init__(parent)
        self.side_room = SIDE_ROOM
        self.setViewportMargins(SIDE_ROOM, 0, SIDE_ROOM, 0)  # more air beside the text
        self._scroll_target = None
        self._wheel_remainder = 0.0
        self._scroll_hint = QListView.ScrollHint.EnsureVisible
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setSingleShot(True)
        self._scroll_timer.timeout.connect(self._finish_scroll)
        self.verticalScrollBar().rangeChanged.connect(self._schedule_scroll)
        self.verticalScrollBar().valueChanged.connect(
            lambda *_: self._schedule_scroll() if self._following_bottom() else None
        )
        self.verticalScrollBar().sliderPressed.connect(self._cancel_scroll)
        self.verticalScrollBar().actionTriggered.connect(lambda *_: self._cancel_scroll())
        self.agent_feed = None
        self.agent_elsewhere = False  # the Build page is showing the run
        self.agent_message_id = None
        self.agent_visible = False
        self.agent_anchor = None
        self.bud_avatars = {}
        self.reply_feedback = {}
        self.reply_copied = set()
        self.answered_choices = set()
        self.build_summaries = OrderedDict()
        self.source_messages = []
        self.text_selection = None
        self.selecting_text = False
        self.allow_threads = allow_threads
        self.setObjectName("Messages")
        self.setAccessibleName("Conversation messages")
        self.setAccessibleDescription(
            "Use arrow keys to select a message and Return to open its thread."
        )
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QListView.DragDropMode.DropOnly)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(16)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setLayoutMode(QListView.LayoutMode.Batched)
        self.setBatchSize(100)
        self.send_animations = {}
        self.conversation_model = ConversationModel(parent=self, allow_threads=allow_threads)
        self.setModel(self.conversation_model)
        self.delegate = MessageDelegate(self)
        self.setItemDelegate(self.delegate)
        self.unread_id = ""
        self.unread_jump = UnreadJump(self)
        self.unread_jump.clicked.connect(self.jump_to_unread)
        self.verticalScrollBar().valueChanged.connect(lambda *_: self.update_unread_jump())
        self.agent_working = False
        self.agent_hint = ""
        self.jump_animation = None
        self.working_pill = WorkingPill(self)
        self.working_pill.clicked.connect(self.show_latest)
        self.verticalScrollBar().valueChanged.connect(lambda *_: self.update_working_pill())
        self.verticalScrollBar().rangeChanged.connect(lambda *_: self.update_working_pill())
        self.clicked.connect(self._clicked_message)
        self.reaction_bar = QFrame(self.viewport())
        self.reaction_bar.setObjectName("ReactionBar")
        bar = QHBoxLayout(self.reaction_bar)
        bar.setContentsMargins(6, 4, 6, 4)
        bar.setSpacing(2)
        self.hover_message = None
        for emoji in QUICK_EMOJI:
            control = SpringButton(emoji)
            control.setFixedSize(32, 32)
            control.setAccessibleName("React " + emoji)
            control.clicked.connect(
                lambda checked=False, e=emoji: self.react(self.hover_message, e)
            )
            bar.addWidget(control)
        more = SpringButton("+")
        more.setFixedSize(32, 32)
        more.setAccessibleName("React with any emoji")
        more.setToolTip("Choose any emoji")
        more.clicked.connect(self.pick_reaction)
        bar.addWidget(more)
        self.pin_button = SpringButton("")
        self.pin_button.setFixedSize(32, 32)
        self.pin_button.setCheckable(True)
        from aedrova.desktop.icons import assign

        assign(self.pin_button, "pin")
        self.pin_button.setIconSize(QSize(17, 17))
        self.pin_button.setAccessibleName("Pin message")
        self.pin_button.setToolTip("Pin message")
        self.pin_button.clicked.connect(self.pin_hovered_message)
        bar.addWidget(self.pin_button)
        self.build_on_button = SpringButton("Build on this")
        self.build_on_button.setObjectName("BuildOnThis")
        self.build_on_button.setFixedHeight(32)
        self.build_on_button.setAccessibleName("Build on this")
        self.build_on_button.setToolTip("Point the Build tab at this message")
        self.build_on_button.clicked.connect(self.build_on_hovered)
        bar.addWidget(self.build_on_button)
        # Your own messages only: edit in the composer, or unsend after a small confirm.
        self.edit_button = SpringButton("")
        self.unsend_button = SpringButton("")
        for control, name, title in (
            (self.edit_button, "edit", "Edit message"),
            (self.unsend_button, "trash", "Unsend message"),
        ):
            control.setFixedSize(32, 32)
            assign(control, name)
            control.setIconSize(QSize(17, 17))
            control.setAccessibleName(title)
            control.setToolTip(title)
            control.hide()
            bar.addWidget(control)
        self.edit_button.clicked.connect(self.edit_hovered_message)
        self.unsend_button.clicked.connect(lambda: self.confirm_unsend(self.hover_message))
        self.unsend_popover = None
        self.reaction_bar.hide()
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and all(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            if paths:
                self.files_dropped.emit(paths)
                event.acceptProposedAction()

    def text_hit(self, point, *, clamp=False):
        index = self.indexAt(point)
        if not index.isValid() or index.data(MESSAGE_ROLE).id == self.agent_message_id:
            return None
        rect = self.visualRect(index)
        document = self.delegate.document(index.data(MESSAGE_ROLE), rect.width() - 94)
        local = QPointF(
            point.x() - self.delegate.body_x(index, rect, document),
            point.y() - rect.top() - self.delegate.body_offset(index),
        )
        if not clamp and not QRectF(0, 0, document.textWidth(), document.size().height()).contains(
            local
        ):
            return None
        position = document.documentLayout().hitTest(local, Qt.HitTestAccuracy.FuzzyHit)
        return index, document, max(0, min(position, document.characterCount() - 1))

    def mousePressEvent(self, event):  # noqa: N802
        self._cancel_scroll()
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self.text_hit(event.position().toPoint())
            self.selecting_text = hit is not None
            if hit:
                index, _, position = hit
                anchor = (
                    self.text_selection[1]
                    if self.text_selection
                    and self.text_selection[0] == index.data(MESSAGE_ROLE).id
                    and event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                    else position
                )
                self.text_selection = (index.data(MESSAGE_ROLE).id, anchor, position)
            else:
                self.text_selection = None
            self.viewport().update()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        hit = self.text_hit(event.position().toPoint())
        if hit and event.button() == Qt.MouseButton.LeftButton:
            index, document, position = hit
            cursor = QTextCursor(document)
            cursor.setPosition(position)
            cursor.select(QTextCursor.SelectionType.WordUnderCursor)
            self.text_selection = (index.data(MESSAGE_ROLE).id, cursor.anchor(), cursor.position())
            self.selecting_text = True
            self.viewport().update()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def selection_cursor(self):
        if not self.text_selection:
            return None
        identifier, anchor, position = self.text_selection
        for row, message in enumerate(self.model().messages):
            if message.id == identifier:
                index = self.model().index(row)
                document = self.delegate.document(message, self.visualRect(index).width() - 94)
                cursor = QTextCursor(document)
                cursor.setPosition(min(anchor, document.characterCount() - 1))
                cursor.setPosition(
                    min(position, document.characterCount() - 1), QTextCursor.MoveMode.KeepAnchor
                )
                return cursor
        self.text_selection = None
        return None

    def paint_text_selection(self, painter, message, document):
        if not self.text_selection or self.text_selection[0] != message.id:
            return
        start, end = sorted(self.text_selection[1:])
        if start == end:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.delegate.theme.accent_bg))
        block = document.findBlock(start)
        while block.isValid() and block.position() < end:
            bounds = document.documentLayout().blockBoundingRect(block)
            layout = block.layout()
            for n in range(layout.lineCount()):
                line = layout.lineAt(n)
                first = max(start - block.position(), line.textStart())
                last = min(end - block.position(), line.textStart() + line.textLength())
                if first >= last:
                    continue
                x1, x2 = line.cursorToX(first)[0], line.cursorToX(last)[0]
                painter.drawRoundedRect(
                    QRectF(
                        bounds.x() + min(x1, x2) - 2,
                        bounds.y() + line.y() - 1,
                        abs(x2 - x1) + 4,
                        line.height() + 2,
                    ),
                    3,
                    3,
                )
            block = block.next()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.selecting_text:
            self.selecting_text = False
            cursor = self.selection_cursor()
            if cursor and cursor.hasSelection():
                event.accept()
                return

            hit = self.text_hit(event.position().toPoint())
            if hit:
                index, document, _ = hit
                rect = self.visualRect(index)
                link = reply_anchor_at(
                    document,
                    QPointF(
                        event.position().x() - self.delegate.body_x(index, rect, document),
                        event.position().y() - rect.y() - self.delegate.body_offset(index),
                    ),
                )
                self.activate_message_link(index.data(MESSAGE_ROLE), link)
            event.accept()
            return
        self._click_position = event.position().toPoint()
        super().mouseReleaseEvent(event)

    def _clicked_message(self, index):
        if not index.isValid():
            return
        message = index.data(MESSAGE_ROLE)
        rect = self.visualRect(index)
        document = self.delegate.document(message, rect.width() - 94)
        top = rect.top() + self.delegate.body_offset(index)
        padding = 10 if own_right(message) else 0
        top += (
            padding
            + document.size().height()
            + (DECISION_HEIGHT if message.decision else 0)
            + (preview_height(message.attachment) if message.attachment else 0)
        )
        top += 30 if message.replies and self.allow_threads else 8
        point = getattr(self, "_click_position", QPoint(-1, -1))
        for box, reaction, _ in reaction_chips(message, rect.width(), top):
            if box.contains(point):
                self.react(message.id, reaction["emoji"])
                return
        body_top = rect.top() + self.delegate.body_offset(index)
        link = reply_anchor_at(
            document,
            QPointF(point.x() - self.delegate.body_x(index, rect, document), point.y() - body_top),
        )
        if self.activate_message_link(message, link):
            return
        if (
            message.attachment_id
            and body_top + padding + document.size().height()
            <= point.y()
            <= body_top
            + padding
            + document.size().height()
            + (DECISION_HEIGHT if message.decision else 0)
            + preview_height(message.attachment)
        ):
            self.action_requested.emit("attachment", message.id)
            return
        self._request_thread(index)

    def activate_message_link(self, message, link):
        if message.agent and link.startswith((ACTION_PREFIX, SOURCE_PREFIX)):
            self.activate_reply_action(message.id, message.author, message.body, link)
            return True
        if link and urlsplit(link).scheme in ("https", "http"):
            self.open_link(link)
            return True
        return False

    def open_link(self, url):
        """A tapped address goes straight to the site in the person's browser."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl(url))

    def activate_reply_action(self, identifier, author, raw, link, *, row=None):
        if link.startswith(SOURCE_PREFIX):
            citation = link.removeprefix(SOURCE_PREFIX)
            if citation in citations(raw):
                self.open_reply_source(citation)
            return
        action = link.removeprefix(ACTION_PREFIX)
        body, options = response_parts(raw)
        if action in ("copy", "copy-markdown"):
            text = plain_markdown(body)
            if action == "copy":
                text = markdown_document(text).toPlainText()
            if options:
                text += "\n\n" + "\n".join(f"{i}. {option}" for i, option in enumerate(options, 1))
            QApplication.clipboard().setText(text)
            self.show_copied(identifier, row)
        elif action.startswith("document-"):
            self.open_document(body, action.removeprefix("document-"))
        elif action in ("good", "bad"):
            rating = "" if self.reply_feedback.get(identifier) == action else action
            self.reply_feedback[identifier] = rating
            if row:
                row.rating = rating
                row.set_message(row.summary)
                self.agent_feed.changed.emit()
            else:
                self.viewport().update()
        elif action == "changes":
            item = self.build_summaries.get(identifier)
            window = self.window()
            if item and item[0] == window.workspace_id and item[2]:
                item[2]()
        elif action.startswith("choice-") and action[7:] in ("0", "1", "2", "3", "4"):
            index = int(action[7:])
            if index < len(options):
                self.agent_choice_requested.emit(author, options[index])

    def open_document(self, body, action):
        index, _, what = action.partition("-")
        documents = split_documents(body)[1]
        if index.isdigit() and int(index) < len(documents):
            if what == "pdf":
                save_document(self, *documents[int(index)])
            elif what == "preview":
                preview_document(self, *documents[int(index)])

    def show_copied(self, identifier, row=None):
        """The copy icon becomes a check for a moment, right where the person clicked."""

        def refresh():
            if row is not None:
                row.copied = identifier in self.reply_copied
                row.set_message(row.summary)
                self.agent_feed.changed.emit()
            else:
                self.viewport().update()

        self.reply_copied.add(identifier)
        refresh()

        def revert():
            if not isValid(self):
                return
            self.reply_copied.discard(identifier)
            if row is None or isValid(row):
                refresh()

        QTimer.singleShot(1600, self, revert)  # tied to the view, so it never outlives it

    def remember_build_summary(self, identifier, workspace, summary, open_changes):
        self.build_summaries[identifier] = (workspace, summary, open_changes)
        if len(self.build_summaries) > 30:
            self.build_summaries.popitem(last=False)

    def open_reply_source(self, citation):
        window = self.window()
        kind, identifier = citation.split(":", 1)
        connected = getattr(window, "connected", None)
        if kind not in {"message", "attachment"} or not connected or not connected.active:
            QApplication.clipboard().setText(citation)
            if hasattr(window, "notify"):
                window.notify("Source reference copied.")
            return
        service, workspace = connected.account.service, window.workspace_id
        if not hasattr(service, "memory_source"):
            return

        def resolved(source):
            if window.workspace_id != workspace or connected.account.service is not service:
                return
            if not source:
                window.notify("This source is no longer available.")
                return
            from aedrova.desktop.collaboration import message_link

            window.collaboration.open_link(
                message_link(workspace, source["channel_id"], source.get("message_id", identifier))
            )

        def fetch():
            try:
                return service.memory_source(kind, identifier)
            except Exception:
                return None

        connected.enqueue(("reply-source", citation), fetch, resolved, priority=True)

    def react(self, identifier, emoji):
        message = next((m for m in self.model().messages if m.id == identifier), None)
        if not message or message.unsent or message.delivery or identifier == self.agent_message_id:
            return
        mine = next((r.get("mine", False) for r in message.reactions if r["emoji"] == emoji), False)
        self.reaction_requested.emit(identifier, emoji, not mine)

    def update_pin_action(self, message):
        title = "Unpin message" if message.pinned else "Pin message"
        self.pin_button.setChecked(message.pinned)
        self.pin_button.setToolTip(title)
        self.pin_button.setAccessibleName(title)

    def update_build_on_action(self, message):
        direct = (
            getattr(self.window(), "channel", None) is not None and self.window().channel.direct
        )
        hidden = direct or message.unsent or message.delivery or message.id == self.agent_message_id
        self.build_on_button.setVisible(not hidden)

    def build_on_hovered(self):
        identifier = self.hover_message
        self.reaction_bar.hide()
        if identifier:
            self.action_requested.emit("build-on", identifier)

    def pin_hovered_message(self):
        message = next((m for m in self.model().messages if m.id == self.hover_message), None)
        if not message or message.unsent or message.delivery or message.id == self.agent_message_id:
            self.pin_button.setChecked(False)
            self.reaction_bar.hide()
            return

        self.update_pin_action(message)
        self.action_requested.emit("pinned", message.id)
        self.reaction_bar.hide()

    def own_message(self, identifier):
        """Your sent message with this id, when it can still be edited or unsent."""
        message = next((m for m in self.model().messages if m.id == identifier), None)
        if (
            not message
            or not message.mine
            or message.unsent
            or message.delivery
            or message.id == self.agent_message_id
        ):
            return None
        return message

    def edit_hovered_message(self):
        identifier = self.hover_message
        self.reaction_bar.hide()
        if self.own_message(identifier):
            self.action_requested.emit("edit", identifier)

    def confirm_unsend(self, identifier):
        if not self.own_message(identifier):
            return
        from aedrova.desktop.message_actions import UnsendPopover

        if self.unsend_popover is None:
            self.unsend_popover = UnsendPopover(self)
            self.unsend_popover.confirmed.connect(self.unsend_requested.emit)
        if self.reaction_bar.isVisible():
            anchor = self.reaction_bar.mapToGlobal(self.reaction_bar.rect().bottomRight())
        else:
            row = next(
                (
                    self.visualRect(self.model().index(i, 0))
                    for i, m in enumerate(self.model().messages)
                    if m.id == identifier
                ),
                self.viewport().rect(),
            )
            anchor = self.viewport().mapToGlobal(QPoint(self.viewport().width() - 16, row.top()))
        self.reaction_bar.hide()
        self.unsend_popover.ask(identifier, anchor)

    def pick_reaction(self):
        identifier = self.hover_message
        self.reaction_bar.hide()
        emoji = pick_emoji(self)
        if emoji:
            self.react(identifier, emoji)

    def action_under(self, position):
        """(link, tooltip) for the reply action icon under the pointer, else None."""
        hit = self.text_hit(position)
        if not hit:
            return None
        index, document, _ = hit
        rect = self.visualRect(index)
        point = QPointF(
            position.x() - self.delegate.body_x(index, rect, document),
            position.y() - rect.top() - self.delegate.body_offset(index),
        )
        link = reply_anchor_at(document, point)
        message = index.data(MESSAGE_ROLE)
        label = reply_action_label(
            link,
            copied=message.id in self.reply_copied,
            rating=self.reply_feedback.get(message.id, ""),
        )
        return (link, label) if label else None

    def web_link_under(self, position):
        hit = self.text_hit(position)
        if not hit:
            return False
        index, document, _ = hit
        rect = self.visualRect(index)
        link = document.documentLayout().anchorAt(
            QPointF(
                position.x() - self.delegate.body_x(index, rect, document),
                position.y() - rect.top() - self.delegate.body_offset(index),
            )
        )
        return bool(link) and urlsplit(link).scheme in ("http", "https")

    def update_action_tip(self, position):
        found = self.action_under(position)
        if getattr(self, "hover_tip", None) is None:
            self.hover_tip = HoverTip(self)
        if found:
            self.hover_tip.move(found, found[1], self.viewport())
        else:
            self.hover_tip.leave()

    def viewportEvent(self, event):  # noqa: N802
        if event.type() == QEvent.Type.ToolTip and self.action_under(event.pos()):
            return True  # the paced tooltip above is the only one shown over these icons
        return super().viewportEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if (
            self.selecting_text
            and self.text_selection
            and event.buttons() & Qt.MouseButton.LeftButton
        ):
            hit = self.text_hit(event.position().toPoint(), clamp=True)
            if hit and hit[0].data(MESSAGE_ROLE).id == self.text_selection[0]:
                self.text_selection = (*self.text_selection[:2], hit[2])
                self.viewport().update()
            self.reaction_bar.hide()
            return
        super().mouseMoveEvent(event)
        self.update_action_tip(event.position().toPoint())
        self.viewport().setCursor(
            Qt.CursorShape.PointingHandCursor
            if self.web_link_under(event.position().toPoint())
            else Qt.CursorShape.ArrowCursor
        )
        index = self.indexAt(event.position().toPoint())
        if not index.isValid():
            self.reaction_bar.hide()
            return
        message = index.data(MESSAGE_ROLE)
        if message.unsent or message.delivery or message.id == self.agent_message_id:
            self.reaction_bar.hide()
            return
        self.hover_message = message.id
        self.update_pin_action(message)
        self.update_build_on_action(message)
        own = self.own_message(message.id) is not None
        self.edit_button.setVisible(own)
        self.unsend_button.setVisible(own)
        self.reaction_bar.adjustSize()
        self.reaction_bar.move(
            16
            if own_right(message)
            else max(0, self.viewport().width() - self.reaction_bar.width() - 16),
            max(0, self.visualRect(index).top() + 4),
        )
        self.reaction_bar.show()
        self.reaction_bar.raise_()

    def leaveEvent(self, event):  # noqa: N802
        if getattr(self, "hover_tip", None) is not None:
            self.hover_tip.leave()
        if not self.reaction_bar.underMouse():
            self.reaction_bar.hide()
        super().leaveEvent(event)

    def _request_thread(self, index):
        if (
            self.allow_threads
            and index.isValid()
            and index.data(MESSAGE_ROLE).id != self.agent_message_id
        ):
            self.thread_requested.emit(index.data(MESSAGE_ROLE).id)

    def keyPressEvent(self, event):  # noqa: N802
        self._cancel_scroll()
        moves = {
            Qt.Key.Key_Left: QTextCursor.MoveOperation.PreviousCharacter,
            Qt.Key.Key_Right: QTextCursor.MoveOperation.NextCharacter,
            Qt.Key.Key_Up: QTextCursor.MoveOperation.Up,
            Qt.Key.Key_Down: QTextCursor.MoveOperation.Down,
            Qt.Key.Key_Home: QTextCursor.MoveOperation.StartOfLine,
            Qt.Key.Key_End: QTextCursor.MoveOperation.EndOfLine,
        }
        if (
            self.text_selection
            and event.key() in moves
            and (event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        ):
            cursor = self.selection_cursor()
            if cursor:
                cursor.movePosition(moves[event.key()], QTextCursor.MoveMode.KeepAnchor)
                self.text_selection = (self.text_selection[0], cursor.anchor(), cursor.position())
                self.viewport().update()
                event.accept()
                return
        if event.matches(QKeySequence.StandardKey.SelectAll) and self.currentIndex().isValid():
            index = self.currentIndex()
            document = self.delegate.document(
                index.data(MESSAGE_ROLE), self.visualRect(index).width() - 94
            )
            self.text_selection = (index.data(MESSAGE_ROLE).id, 0, document.characterCount() - 1)
            self.viewport().update()
            event.accept()
        elif event.key() == Qt.Key.Key_Escape and self.text_selection:
            self.text_selection = None
            self.viewport().update()
            event.accept()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Right):
            index = self.currentIndex()
            message = index.data(MESSAGE_ROLE)
            if message and message.agent and message.id != self.agent_message_id:
                if event.key() != Qt.Key.Key_Right:
                    self.activate_message_link(message, ACTION_PREFIX + "more")
            else:
                self._request_thread(index)
            event.accept()
        elif event.matches(QKeySequence.StandardKey.Copy):
            self.copy_current()
            event.accept()
        else:
            if event.key() in moves:
                self.text_selection = None
                self.viewport().update()
            super().keyPressEvent(event)

    def copy_current(self):
        cursor = self.selection_cursor()
        if cursor and cursor.hasSelection():
            QApplication.clipboard().setText(cursor.selectedText().replace("\u2029", "\n"))
            return
        if self.currentIndex().isValid():
            QApplication.clipboard().setText(
                self.display_body(self.currentIndex().data(MESSAGE_ROLE))
            )

    def _context_menu(self, position):
        index = self.indexAt(position)
        if not index.isValid():
            return
        self.setCurrentIndex(index)
        if self.text_selection and self.text_selection[0] != index.data(MESSAGE_ROLE).id:
            self.text_selection = None
        message = index.data(MESSAGE_ROLE)
        if message.agent and message.id != self.agent_message_id:
            self.activate_message_link(message, ACTION_PREFIX + "more")
            return
        menu = AppMenu(self)
        if (
            self.allow_threads
            and not index.data(MESSAGE_ROLE).delivery
            and index.data(MESSAGE_ROLE).id != self.agent_message_id
        ):
            menu.addAction("Reply in thread", lambda: self._request_thread(index))
        message = index.data(MESSAGE_ROLE)
        if message.mine and message.delivery == "Sending…" and message.id.startswith("upload-"):
            menu.addAction(
                "Cancel upload",
                lambda: self.action_requested.emit("cancel-local", message.id),
            )
        if message.mine and message.delivery and message.delivery not in {"Sending…", "Retrying…"}:
            menu.addAction(
                "Remove local message",
                lambda: self.action_requested.emit("dismiss-local", message.id),
            )
        if not message.unsent and not message.delivery and message.id != self.agent_message_id:
            reactions = AppMenu(menu)
            reactions.setTitle("React")
            for emoji in QUICK_EMOJI:
                reactions.addAction(emoji, lambda checked=False, e=emoji: self.react(message.id, e))
            reactions.addAction("+ Any emoji…", lambda: self._choose_for(message.id))
            menu.addMenu(reactions)
            if message_urls(message.body):
                menu.addAction(
                    "Preview link…", lambda: self.link_requested.emit(message_urls(message.body)[0])
                )
            menu.addSeparator()
            for action, title in [
                ("quote", "Quote message"),
                ("saved", "Remove from saved" if message.saved else "Save for later"),
                ("pinned", "Unpin message" if message.pinned else "Pin message"),
                ("forward", "Forward / share…"),
                ("link", "Copy link to message"),
                ("unread", "Mark unread"),
                ("profile", "View profile"),
            ]:
                menu.addAction(
                    title, lambda checked=False, a=action: self.action_requested.emit(a, message.id)
                )
            if message.attachment_id:
                menu.addAction(
                    "Play / pause voice message"
                    if message.attachment.lower().endswith(".wav")
                    else "Open attachment…",
                    lambda: self.action_requested.emit("attachment", message.id),
                )
            if message.mine:
                menu.addAction(
                    "Edit message", lambda: self.action_requested.emit("edit", message.id)
                )
                menu.addAction("Unsend message…", lambda: self.confirm_unsend(message.id))
        cursor = self.selection_cursor()
        if cursor and cursor.hasSelection():
            menu.addAction("Copy selection", self.copy_current)
        localizer = self.reader_localizer()
        if localizer and localizer.enabled:
            title = "Show translation" if message.id in localizer.originals else "Show original"
            menu.addAction(
                localizer.text(title, interface=True), lambda: self.toggle_original(message.id)
            )
            menu.addAction(
                localizer.text("Copy original", interface=True),
                lambda: QApplication.clipboard().setText(message.body),
            )
        menu.addAction(
            "Copy message", lambda: QApplication.clipboard().setText(self.display_body(message))
        )
        menu.exec(self.viewport().mapToGlobal(position))

    def _choose_for(self, identifier):
        emoji = pick_emoji(self)
        if emoji:
            self.react(identifier, emoji)

    def scrollTo(self, index, hint=QListView.ScrollHint.EnsureVisible):  # noqa: N802

        self._scroll_target = QPersistentModelIndex(index)
        self._scroll_hint = hint
        super().scrollTo(index, hint)
        self._schedule_scroll()

    def scrollToBottom(self):  # noqa: N802
        if self.model() is not None and self.model().rowCount():
            self.scrollTo(
                self.model().index(self.model().rowCount() - 1),
                QListView.ScrollHint.PositionAtBottom,
            )

    def _schedule_scroll(self, *_):
        if not self._scroll_timer.isActive():
            self._scroll_timer.start(16)

    def _following_bottom(self):
        return (
            self._scroll_target is not None
            and self._scroll_target.isValid()
            and self._scroll_hint == QListView.ScrollHint.PositionAtBottom
            and self._scroll_target.row() == self.model().rowCount() - 1
        )

    def _finish_scroll(self):
        if self._scroll_target is None:
            return
        if not self._scroll_target.isValid():
            self._scroll_target = None
            return
        index = self.model().index(self._scroll_target.row())
        if self._following_bottom():
            self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())
            return
        super().scrollTo(index, self._scroll_hint)

        if (
            self._scroll_hint != QListView.ScrollHint.PositionAtBottom
            and self.viewport().rect().intersects(self.visualRect(index))
        ):
            self._scroll_target = None

    def _cancel_scroll(self):
        self._scroll_target = None

    def wheelEvent(self, event):  # noqa: N802
        self._scroll_target = None
        self.stop_jump()  # the person is steering now

        pixel, angle = event.pixelDelta(), event.angleDelta()
        if event.modifiers() & (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        ):
            super().wheelEvent(event)
            return
        if abs(pixel.x()) > abs(pixel.y()) or (pixel.isNull() and abs(angle.x()) > abs(angle.y())):
            event.ignore()
            return
        delta = pixel.y() * 0.55 if not pixel.isNull() else angle.y() / 120 * 40
        if delta:
            if delta * self._wheel_remainder < 0:
                self._wheel_remainder = 0.0
            self._wheel_remainder += delta
            movement = int(self._wheel_remainder)
            self._wheel_remainder -= movement
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() - movement)
            if bar.value() in (bar.minimum(), bar.maximum()):
                self._wheel_remainder = 0.0
            self.reaction_bar.hide()
            event.accept()
        elif event.phase() == Qt.ScrollPhase.ScrollEnd:
            self._wheel_remainder = 0.0
            event.accept()
        else:
            super().wheelEvent(event)

    def animate_sent(self, identifier):
        """A message you send travels up from the composer and settles into the conversation.

        With reduced motion it only fades in, briefly, without moving.
        """
        if identifier in self.send_animations:
            return
        if getattr(self.window(), "reduced_motion", False) or motion.reduced():
            motion.take_departure()  # nothing travels; the message simply appears
            return
        # Words the person just sent fly here from the composer; anything else, such as a
        # teammate's message, rises a few points into place.
        # The words used to fly in bare and the bubble faded in under them, which read as a flash
        # of unstyled text. Your own message lands as the finished bubble instead.
        motion.take_departure()
        departure = None
        animation = QVariantAnimation(self)
        animation.rise = 0 if departure else motion.RISE
        animation.setDuration(motion.LAND if departure else motion.BASE)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(motion.ease_out())
        animation.valueChanged.connect(lambda _: self.viewport().update())
        self.send_animations[identifier] = animation

        def finished():
            self.send_animations.pop(identifier, None)
            animation.deleteLater()
            self.viewport().update()

        animation.finished.connect(finished)
        if departure is None:
            animation.start()
            return
        # The row waits, unseen, while the words travel to it; then it takes over.
        QTimer.singleShot(0, self, lambda: self.land(identifier, departure, animation))

    def land(self, identifier, departure, animation):
        """Fly the sent words from the composer to where this message's text begins."""
        if self.send_animations.get(identifier) is not animation:
            return
        self.scrollToBottom()
        landing = self.landing_point(identifier)
        if landing is None:
            animation.start()  # nowhere visible to land: it simply fades in
            return
        last = [landing]

        def target():
            # Asked on every frame: the list scrolls, and is rebuilt, while the words travel.
            found = self.landing_point(identifier)
            if found is not None:
                last[0] = found
            return last[0]

        motion.fly(self.window(), departure, target, animation.start)

    def landing_point(self, identifier):
        """Screen position of a message's first letter, if it is on screen."""
        model = self.model()
        for row in range(model.rowCount() - 1, max(-1, model.rowCount() - 60), -1):
            index = model.index(row, 0)
            if getattr(index.data(MESSAGE_ROLE), "id", None) != identifier:
                continue
            rect = self.visualRect(index)
            if rect.isEmpty() or not self.viewport().rect().intersects(rect):
                return None
            offset = self.delegate.body_offset(index)
            document = self.delegate.document(index.data(MESSAGE_ROLE), rect.width() - 94)
            x = self.delegate.body_x(index, rect, document)
            return self.viewport().mapToGlobal(QPoint(x, rect.y() + offset))
        return None

    def set_theme(self, theme: Theme):
        self.delegate.theme = theme
        row = getattr(getattr(self, "agent_feed", None), "reply_row", None)
        if row and row.response_id:
            row.set_message(row.summary)
        self.viewport().update()

    def attach_agent_feed(self, feed):
        self.agent_feed = feed
        feed.make_inline()
        feed.changed.connect(self.refresh_agent)
        feed.reply_action.connect(self.activate_live_reply_action)
        feed.file_requested.connect(self.open_reply_file)

    def agent_bud_avatar(self, message):
        if message.bud_avatar is not None:
            return message.bud_avatar
        return self.bud_avatars.get(message.author.casefold())

    def open_reply_file(self, path):
        """A file named in a reply: jump to its diff when it was changed, else copy its path."""
        panel = getattr(self.window(), "review_panel", None)
        changes = panel.review.changes if panel is not None and panel.review else ()
        for number, change in enumerate(changes):
            if change.path == path or change.path.endswith("/" + path):
                panel.index = number
                panel.render()
                if panel.isHidden():
                    panel.show()
                return
        QApplication.clipboard().setText(path)
        notify = getattr(self.window(), "notify", None)
        if notify:
            notify("Copied " + path)

    def activate_live_reply_action(self, row, link):
        if self.agent_visible and row is self.agent_feed.reply_row:
            self.activate_reply_action(
                row.response_id, row.author.text(), row.summary, link, row=row
            )

    def set_agent_visible(self, visible):
        self.agent_visible = visible
        self.show_messages(self.source_messages)
        self.update_working_pill()

    def refresh_agent(self):
        if not self.agent_feed.toPlainText():
            self.agent_message_id = None
            self.agent_anchor = None
            self.agent_visible = False
        elif not self.agent_message_id:
            from uuid import uuid4

            self.agent_message_id = "agent-" + str(uuid4())
            self.agent_anchor = self.source_messages[-1].id if self.source_messages else None
        self.show_messages(self.source_messages, force=True)
        self.update_working_pill()
        # Rows added just now are not shown yet, so they were not counted. Ask once more
        # when they are, or the end of the message ends up beyond what can be scrolled.
        QTimer.singleShot(0, self, self.confirm_agent_height)

    def confirm_agent_height(self):
        if self.agent_elsewhere or not self.agent_visible:
            return
        if not self.agent_message_id or not self.agent_feed:
            return
        width = self.viewport().width()
        measured = getattr(self.agent_feed, "measured", None)
        if measured is not None and measured[0] == self.agent_feed.measured_state(width):
            return
        bar = self.verticalScrollBar()
        at_bottom = self._following_bottom() or bar.value() >= bar.maximum() - 24
        self.doItemsLayout()
        if at_bottom:
            self.scrollToBottom()

    def reader_localizer(self):
        node = self
        while node is not None:
            value = getattr(node, "localizer", None)
            if value is not None:
                return value
            node = node.parentWidget()
        return None

    def display_body(self, message):
        from aedrova.desktop.plain_errors import shown_body

        body = agent_words(shown_body(message)) if message.agent else message.body
        localizer = self.reader_localizer()
        if not localizer or message.id in localizer.originals or message.unsent:
            return body
        return localizer.text(body)

    def translation_hint(self, message):
        localizer = self.reader_localizer()
        if not localizer or not localizer.enabled or message.unsent:
            return ""
        from aedrova.localization import LANGUAGES

        original = agent_words(message.body) if message.agent else message.body
        translated = self.display_body(message)
        if translated != original:
            return (
                localizer.text("Translated", interface=True) + " · " + LANGUAGES[localizer.language]
            )
        if message.id in localizer.originals:
            if localizer.text(original) != original:
                return localizer.text("Original text", interface=True)
            return ""
        state = localizer.translation_state(message.body)
        if state == "pending" and localizer.language != "en":
            return localizer.text("Translating…", interface=True)
        return ""

    def toggle_original(self, identifier):
        localizer = self.reader_localizer()
        if localizer:
            if identifier in localizer.originals:
                localizer.originals.remove(identifier)
            else:
                localizer.originals.add(identifier)
            self.show_messages(self.source_messages, force=True)

    def interactive_choices(self, message):
        """Options to offer as buttons: only under the newest, still-unanswered agent reply."""
        rows = self.conversation_model.messages
        if (
            not self.allow_threads
            or not rows
            or rows[-1].id != message.id
            or not message.agent
            or message.id == self.agent_message_id
            or message.id in self.answered_choices
        ):
            return ()
        return response_parts(message.body)[1]

    def sync_choice_card(self):
        rows = self.conversation_model.messages
        if not rows:
            return
        message = rows[-1]
        options = self.interactive_choices(message)
        if not options:
            return
        from aedrova.desktop.agent_components import ChoiceCard

        holder = QWidget()
        holder.setAutoFillBackground(False)
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(74, 0, 20, 4)
        layout.addStretch()
        card = ChoiceCard(options)
        card.setFixedHeight(choice_card_height(len(options)) - 8)
        layout.addWidget(card)
        author = message.author

        def chosen(value, free, identifier=message.id):
            self.answered_choices.add(identifier)
            self.agent_choice_submitted.emit(author, value, free, closing_question(message.body))
            self.show_messages(self.source_messages, force=True)

        card.chosen.connect(chosen)
        self.setIndexWidget(self.model().index(len(rows) - 1), holder)

    def show_messages(self, messages, *, force=False):
        from aedrova.desktop.state import Message

        self.reaction_bar.hide()
        self.source_messages = list(messages)
        rows = list(messages)
        mounted = self.agent_visible and not self.agent_elsewhere
        if mounted and self.agent_message_id and self.agent_feed.toPlainText():
            position = next(
                (i + 1 for i, m in enumerate(rows) if m.id == self.agent_anchor),
                len(rows) if self.agent_anchor else 0,
            )
            rows.insert(
                position,
                Message(
                    self.agent_message_id,
                    self.agent_feed.author_name,
                    "",
                    "",
                    self.agent_feed.toPlainText(),
                ),
            )
        if not force and self.conversation_model.messages == rows:
            return
        bar = self.verticalScrollBar()
        at_bottom = self._following_bottom() or bar.value() >= bar.maximum() - 4
        index = self.indexAt(QPoint(self.viewport().width() // 2, 1))
        anchor = index.data(MESSAGE_ROLE).id if index.isValid() else None
        offset = self.visualRect(index).top() if index.isValid() else 0
        self._scroll_target = None
        if self.agent_feed and not self.agent_elsewhere:
            self.agent_feed.hide()
            self.agent_feed.setParent(self)
        if self.agent_feed and mounted:
            self.agent_feed.content_height(self.viewport().width())
        old = self.conversation_model.messages
        append_only = (
            not force
            and not self.agent_visible
            and len(rows) > len(old)
            and rows[: len(old)] == old
        )
        if append_only:
            arrived = rows[len(old) :]
            for message in arrived:
                self.conversation_model.append(message)
            # Only what lands while you are watching moves: not a channel being opened (old
            # is empty then), not a backlog, and not messages below where you are reading.
            if old and at_bottom and len(arrived) <= 3 and self.isVisible():
                for message in arrived:
                    self.animate_sent(message.id)
        else:
            self.conversation_model.replace(rows)
        if mounted and self.agent_message_id:
            for row, message in enumerate(rows):
                if message.id == self.agent_message_id:
                    holder = QWidget()
                    layout = QVBoxLayout(holder)
                    layout.setContentsMargins(0, 0, 0, 0)
                    layout.addWidget(self.agent_feed)
                    self.setIndexWidget(self.model().index(row), holder)
                    self.agent_feed.show()
                    break
        self.sync_choice_card()
        self.doItemsLayout()
        if at_bottom:
            self.scrollToBottom()
        elif anchor:
            for row, message in enumerate(self.conversation_model.messages):
                if message.id == anchor:
                    index = self.model().index(row)
                    self.doItemsLayout()
                    bar.setValue(bar.value() + self.visualRect(index).top() - offset)
                    break
        self.update_unread_jump()

    def set_unread(self, message_id):
        """Mark where the "New messages" line goes for this visit ('' for none)."""
        if message_id == self.unread_id:
            return
        self.unread_id = message_id
        self.doItemsLayout()
        self.viewport().update()
        self.update_unread_jump()

    def unread_index(self):
        if not self.unread_id:
            return None
        for row, message in enumerate(self.conversation_model.messages):
            if message.id == self.unread_id:
                return self.model().index(row)
        return None

    def update_unread_jump(self):
        index = self.unread_index()
        bar = self.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        above = (
            at_bottom and index is not None and self.visualRect(index).top() + UNREAD_HEIGHT <= 0
        )
        self.unread_jump.setVisible(above)
        if above:
            self.unread_jump.move(self.viewport().width() - self.unread_jump.width() - 16, 12)
            self.unread_jump.raise_()

    def set_working(self, working, text=""):
        """Whether the agent is working, and its latest step, for the cue below."""
        self.agent_working = bool(working)
        self.agent_hint = text or ""
        self.update_working_pill()

    def update_working_pill(self):
        """Shown only while the agent works here and its end is scrolled out of view."""
        bar = self.verticalScrollBar()
        pill = self.working_pill
        # It takes a real scroll to bring the pill up and a real return to take it away, so it
        # never flickers while the person hovers near the end.
        distance = bar.maximum() - bar.value()
        away = bar.maximum() > 0 and distance >= (24 if pill.isVisible() else 80)
        feed = getattr(self, "agent_feed", None)
        waiting = feed.waiting_text() if feed is not None else ""
        if not ((self.agent_working or waiting) and self.agent_visible and away):
            pill.hide()
            return
        pill.set_waiting(bool(waiting))
        pill.setText(waiting or self.agent_hint or "Working…")
        pill.fit(self.viewport().width())
        pill.move(
            (self.viewport().width() - pill.width()) // 2,
            self.viewport().height() - pill.height() - 14,
        )
        arriving = not pill.isVisible()
        pill.show()
        pill.raise_()
        if arriving:
            motion.fade_in(pill, motion.FAST)  # it arrives; it never pops

    def stop_jump(self):
        if self.jump_animation is not None:
            self.jump_animation.stop()
            self.jump_animation.deleteLater()
            self.jump_animation = None

    def show_latest(self):
        """Glide to the live end, so you can see where you were. Reduced motion just jumps."""
        self._cancel_scroll()
        self.stop_jump()
        bar = self.verticalScrollBar()
        if motion.reduced() or bar.maximum() - bar.value() < 2:
            self.scrollToBottom()
            return
        animation = QVariantAnimation(self)
        animation.setDuration(240)
        animation.setStartValue(bar.value())
        animation.setEndValue(bar.maximum())
        animation.setEasingCurve(motion.ease_out())
        animation.valueChanged.connect(lambda value: bar.setValue(int(value)))

        def landed():
            self.jump_animation = None
            animation.deleteLater()
            self.scrollToBottom()  # the end may have moved while it glided

        animation.finished.connect(landed)
        self.jump_animation = animation
        animation.start()

    def jump_to_unread(self):
        index = self.unread_index()
        if index is not None:
            self._cancel_scroll()
            self.scrollTo(index, QListView.ScrollHint.PositionAtTop)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.scheduleDelayedItemsLayout()
        self.update_unread_jump()
        self.update_working_pill()

    def updateGeometries(self):  # noqa: N802
        super().updateGeometries()
        self.anchor_to_bottom()

    def anchor_to_bottom(self):
        """A short conversation sits just above the composer, where the eyes and hands are."""
        if getattr(self, "anchoring", False):
            return  # changing the margins resizes the viewport, which lands back here
        self.anchoring = True
        try:
            model = self.model()
            available = self.height() - 2 * self.frameWidth()
            used = 0
            for row in range(model.rowCount() if model else 0):
                used += self.sizeHintForRow(row)
                if used >= available:
                    break
            top = max(0, available - used - 8) if used else 0
            if top != self.viewportMargins().top():
                self.setViewportMargins(self.side_room, top, self.side_room, 0)
        finally:
            self.anchoring = False


LOADING_TEXT = "Loading conversation…"
MESSAGE_LIMIT = 10_000  # longer text travels as an attached Markdown file


class MessageEditor(QTextEdit):
    """The plain-text message field.

    A QTextEdit rather than a QPlainTextEdit: it scrolls by pixels, so trackpad scrolling through
    a long draft glides instead of jumping a whole line at a time.
    """

    send_requires_modifier = False

    files_dropped = Signal(list)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and all(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls() and all(u.isLocalFile() for u in event.mimeData().urls()):
            self.files_dropped.emit([u.toLocalFile() for u in event.mimeData().urls()])
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    submitted = Signal()
    focus_changed = Signal(bool)
    completion = None
    completion_active = None
    paste_handler = None
    # Set by the composer: Escape cancels an edit, Up in an empty field edits your last message.
    escape_handler = None
    up_handler = None

    def canInsertFromMimeData(self, source):  # noqa: N802
        files = source.hasUrls() and all(u.isLocalFile() for u in source.urls())
        return files or source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):  # noqa: N802
        """Images, files and very long text become attachments instead of typed text."""
        if self.paste_handler and self.paste_handler(source):
            return
        super().insertFromMimeData(source)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptRichText(False)
        self.setTabChangesFocus(True)

    def focusInEvent(self, event):  # noqa: N802
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event):  # noqa: N802
        super().focusOutEvent(event)
        self.focus_changed.emit(False)

    def event(self, event):

        if (
            event.type() == QEvent.Type.ShortcutOverride
            and self.completion
            and self.completion_active
            and self.completion_active()
            and not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier)
            and event.key()
            in (
                Qt.Key.Key_Up,
                Qt.Key.Key_Down,
                Qt.Key.Key_Escape,
                Qt.Key.Key_Tab,
                Qt.Key.Key_Return,
                Qt.Key.Key_Enter,
            )
        ):
            event.accept()
            return True
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.key() == Qt.Key.Key_Escape
            and self.escape_handler
            and self.escape_handler(dry_run=True)
        ):
            event.accept()  # a window shortcut on Escape must not take it from an open edit
            return True

        if (
            event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Tab
            and self.completion
            and self.completion(event)
        ):
            return True
        return super().event(event)

    def keyPressEvent(self, event):  # noqa: N802
        if self.completion and self.completion(event):
            return
        modifiers = event.modifiers()
        plain = not modifiers & ~Qt.KeyboardModifier.KeypadModifier
        if (
            event.key() == Qt.Key.Key_Escape
            and plain
            and self.escape_handler
            and self.escape_handler()
        ):
            event.accept()
            return
        if event.key() == Qt.Key.Key_Up and plain and self.up_handler and self.up_handler():
            event.accept()
            return
        sends = (
            bool(
                modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
            )
            if MessageEditor.send_requires_modifier
            else not modifiers & Qt.KeyboardModifier.ShiftModifier
        )
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and sends:
            if not event.isAutoRepeat():
                self.submitted.emit()
            event.accept()
        else:
            super().keyPressEvent(event)


class Composer(QFrame):
    submitted = Signal(str)
    # (message id, new text) when an edit of a sent message is saved.
    edit_submitted = Signal(str, str)
    # Up in an empty field: the window loads your latest message with begin_edit.
    edit_last_requested = Signal()

    def _lift_for_theme(self):
        """Black on near-black needs far more ink than on white to read as the same lift."""
        lift = self.graphicsEffect()
        if lift is None:
            return
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QApplication

        dark = QApplication.palette().window().color().lightness() < 128
        lift.setBlurRadius(36 if dark else 28)
        lift.setOffset(0, 6 if dark else 4)
        lift.setColor(QColor(0, 0, 0, 170 if dark else 34))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._lift_for_theme()

    def __init__(self, parent=None, *, thread=False, inline=False):
        super().__init__(parent)
        self.setObjectName("Composer")
        if not inline:
            from PySide6.QtWidgets import QGraphicsDropShadowEffect

            lift = QGraphicsDropShadowEffect(self)  # depth instead of an outline
            self.setGraphicsEffect(lift)
        self.inline = inline
        self._lift_for_theme()
        self.thread = thread
        self.agent_name = "Aedrova"
        self.ai_teammates = []
        self.dots = []
        self.people = []
        self.mention_tokens = {}
        self.mention_choice = None
        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(6)
        self.command_cue = QLabel(
            ("Thread reply" if thread else "Team chat") + "  ·  @Aedrova to build"
        )
        self.command_cue.setObjectName("ComposerCue")
        layout.addWidget(self.command_cue)
        self.editing = None
        self.edit_original = ""
        self.edit_draft = ""
        self.edit_banner = self._edit_banner()
        layout.addWidget(self.edit_banner)
        self.command_cue.hide()
        self.editor = MessageEditor()
        self.editor.setObjectName("ComposerEditor")
        self.editor.focus_changed.connect(self._focus_changed)
        self.editor.setAccessibleName("Thread reply" if thread else "Message composer")
        self.editor.setAccessibleDescription("Return sends. Shift Return adds a new line.")
        self.editor.setFixedHeight(44)
        self.editor.document().documentLayout().documentSizeChanged.connect(self._resize_editor)
        self.suggestion = SpringButton("@Aedrova    ·    Tab or ↵")
        self.suggestion.setProperty("role", "outline")
        self.suggestion.setAccessibleName("Complete mention @Aedrova. Tab or Return.")
        self.suggestion.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.suggestion.hide()
        self.suggestion.clicked.connect(self.complete_mention)
        self.editor.completion = self.completion_key
        self.editor.completion_active = lambda: not self.suggestion.isHidden()
        self.editor.cursorPositionChanged.connect(self.update_suggestion)
        self.mention_list = QListWidget(self)
        self.mention_list.setObjectName("MentionPicker")
        self.mention_list.setAccessibleName(
            "Mention suggestions. Agents, Buds, people and channel."
        )
        self.mention_list.setAccessibleDescription(
            "Up and Down browse suggestions. Enter or Tab selects. Escape dismisses."
        )
        self.mention_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.mention_list.setIconSize(QSize(30, 30))
        self.mention_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.mention_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.mention_list.hide()
        self.mention_list.currentItemChanged.connect(self._select_mention)
        self.mention_list.itemClicked.connect(lambda _: self.complete_mention())
        self.context_hint = QLabel()
        self.context_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.context_hint.setProperty("role", "muted")
        self.context_hint.hide()
        layout.addWidget(self.context_hint)
        layout.addWidget(self.suggestion)
        if not inline:
            layout.addWidget(self.editor)
        self.message_limit = QLabel("Limit: 10,000 characters")
        self.message_limit.setProperty("role", "muted")
        self.message_limit.hide()
        layout.addWidget(self.message_limit)
        bottom = QHBoxLayout()
        self.mention = SpringButton("@")
        self.mention.setProperty("role", "icon")
        self.mention.setFixedHeight(30)
        self.mention.setMaximumWidth(180)
        self.mention.setText("Ask Aedrova")
        self.mention.setObjectName("AskAgent")
        self.mention.setAccessibleName("Mention Aedrova")
        self.mention.setToolTip("Insert @Aedrova · ask your agent to build")
        self.mention.clicked.connect(self.insert_mention)
        from aedrova.desktop.controls import PermissionChoice

        self.permissions = PermissionChoice()
        self.permissions.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.permissions.setMinimumHeight(30)
        self.permissions.setFixedHeight(30)
        bottom.addWidget(self.permissions)
        bottom.addWidget(self.mention)
        if not inline:
            self.format_button = SpringButton("Aa")
            self.format_button.setObjectName("ComposerTool")
            self.format_button.setAccessibleName("Bold the selected text")
            self.format_button.setToolTip("Bold selected text")
            self.format_button.clicked.connect(self.bold_selection)
            self.emoji_button = SpringButton("☺")
            self.emoji_button.setObjectName("ComposerTool")
            self.emoji_button.setAccessibleName("Insert an emoji")
            self.emoji_button.setToolTip("Insert an emoji")
            self.emoji_button.clicked.connect(self.insert_emoji)
            for tool in (self.format_button, self.emoji_button):
                tool.setFixedSize(30, 30)
                bottom.addWidget(tool)
        from aedrova.desktop.model_picker import ModelPicker

        self.models = ModelPicker()
        if inline:
            self.inline_row = bottom
            layout.setContentsMargins(11, 11, 11, 11)
            bottom.addWidget(self.editor, 1)
            self.editor.setFixedHeight(36)
        else:
            bottom.addStretch()
        bottom.addWidget(self.models)
        # Effort for the chosen model, one click away; shown only when the model has levels.
        bottom.addWidget(self.models.chip)
        self.models.chip.sync()
        bottom.addSpacing(2)
        self.send = SpringButton("Reply" if thread else "Send")
        self.send.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect)
        self.send.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.send.setProperty("role", "primary")
        self.send.setAccessibleName("Send thread reply" if thread else "Send message")
        self.send.setToolTip("Send reply · Return" if thread else "Send message · Return")
        self.send.setEnabled(False)
        self.send.clicked.connect(self._send_or_dictate)
        self.editor.submitted.connect(self._submit)
        self.editor.textChanged.connect(self._changed)
        self.editor.paste_handler = self.paste
        self.editor.escape_handler = self._escape
        self.editor.up_handler = self._up
        self.editor.files_dropped.connect(self.stage_files)
        bottom.addWidget(self.send)
        layout.addLayout(bottom)
        layout.insertWidget(0 if inline else layout.indexOf(self.editor) + 1, self.command_cue)
        from aedrova.desktop.icons import assign

        assign(self.mention, "mention")
        assign(self.send, "send")

    def bold_selection(self):
        cursor = self.editor.textCursor()
        text = cursor.selectedText()
        cursor.insertText(f"**{text}**" if text else "****")
        if not text:
            cursor.movePosition(cursor.MoveOperation.Left, n=2)
            self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    def _edit_banner(self):
        from aedrova.desktop.icons import icon

        banner = QFrame(self)
        banner.setObjectName("EditBanner")
        row = QHBoxLayout(banner)
        row.setContentsMargins(8, 0, 0, 0)
        row.setSpacing(6)
        mark = QLabel(banner)
        mark.setObjectName("EditMark")
        mark.setFixedSize(16, 16)
        banner.mark = mark
        title = QLabel("Editing message", banner)
        title.setObjectName("EditTitle")
        hint = QLabel("·  Esc to cancel", banner)
        hint.setObjectName("EditHint")
        cancel = QPushButton("Cancel", banner)
        cancel.setObjectName("EditCancel")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        cancel.setAccessibleName("Cancel editing")
        cancel.clicked.connect(self.cancel_edit)
        cancel.setFixedHeight(20)
        banner.cancel = cancel
        mark.setPixmap(icon("edit", self.palette().placeholderText().color()).pixmap(16, 16))
        row.addWidget(mark)
        row.addWidget(title)
        row.addWidget(hint)
        row.addStretch()
        row.addWidget(cancel)
        # As tall as the "To your team" line it replaces, so the composer does not jump.
        banner.setFixedHeight(max(20, self.command_cue.sizeHint().height()))
        banner.hide()
        return banner

    def begin_edit(self, message_id, body):
        """Load a sent message into the field; Send becomes Save until it is saved or cancelled."""
        from aedrova.desktop.icons import assign, icon

        if self.editing is None:
            self.edit_draft = self.editor.toPlainText()
        self.editing = message_id
        self.edit_original = body.strip()
        self.editor.setPlainText(body)
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.editor.setTextCursor(cursor)
        self.command_cue.hide()
        self.edit_banner.show()
        self.edit_banner.mark.setPixmap(
            icon("edit", self.palette().placeholderText().color()).pixmap(16, 16)
        )
        self.send.setAccessibleName("Save edited message")
        self.send.setToolTip("Save changes · Return")
        assign(self.send, "check")
        self.editor.setFocus()
        self._changed()

    def end_edit(self):
        """Leave edit mode and put back whatever was being written before it."""
        from aedrova.desktop.icons import assign

        if self.editing is None:
            return
        self.editing = None
        self.edit_original = ""
        self.edit_banner.hide()
        self.send_mode = None  # redraw it as send or dictate
        self.send.setAccessibleName("Send thread reply" if self.thread else "Send message")
        self.send.setToolTip("Send reply · Return" if self.thread else "Send message · Return")
        assign(self.send, "send")
        draft, self.edit_draft = self.edit_draft, ""
        self.editor.setPlainText(draft)
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.editor.setTextCursor(cursor)
        self._changed()

    cancel_edit = end_edit

    def _escape(self, dry_run=False):
        if self.editing is None or not self.suggestion.isHidden():
            return False
        if not dry_run:
            self.cancel_edit()
        return True

    def _up(self):
        if self.editing is not None or self.locked or self.editor.toPlainText():
            return False
        self.edit_last_requested.emit()
        return self.editing is not None

    def insert_emoji(self):
        emoji = pick_emoji(self)
        if emoji:
            self.editor.textCursor().insertText(emoji)
            self.editor.setFocus()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "mention"):
            self.update_mention_label()
            self._position_mentions()

    def update_mention_label(self):
        title = "Ask " + self.agent_name
        width = self.mention.fontMetrics().horizontalAdvance(title)
        picker_visible = not self.models.isHidden()
        compact = self.width() < (510 if picker_visible else 440)
        self.send.setFixedSize(34, 34)
        self.send.setText("")
        self.permissions.setMaximumWidth(48 if compact else 16777215)
        threshold = 600 if picker_visible else 500
        self.mention.setText(title if self.width() >= threshold and width <= 145 else "")

    def moveEvent(self, event):  # noqa: N802
        super().moveEvent(event)
        if hasattr(self, "mention_list"):
            self._position_mentions()

    def hideEvent(self, event):  # noqa: N802
        if hasattr(self, "mention_list"):
            self.mention_list.hide()
            self.suggestion.hide()
        super().hideEvent(event)

    def _position_mentions(self):
        if self.mention_list.isHidden():
            return
        host = self.window()
        anchor = self.mapTo(host, QPoint(0, 0))
        height = self.mention_list.height()
        self.mention_list.setGeometry(
            anchor.x(), max(0, anchor.y() - height - 6), self.width(), height
        )
        self.mention_list.raise_()

    def _focus_changed(self, focused):
        self.setProperty("focused", focused)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()
        if not focused:
            self.mention_list.hide()
            self.suggestion.hide()

    MAX_VISIBLE_LINES = 7

    def _resize_editor(self, size):
        """Fit whole lines: text, document margin and the frame and padding around the viewport."""
        editor = self.editor
        margins = 2 * editor.document().documentMargin()
        spacing = editor.fontMetrics().lineSpacing()
        # A QTextEdit reports its document in pixels, margins included.
        lines = min(self.MAX_VISIBLE_LINES, max(1, round((size.height() - margins) / spacing)))
        chrome = editor.height() - editor.viewport().height()
        # Two pixels more than the arithmetic: Qt scrolls a line sooner than it needs to otherwise.
        height = max(36 if self.inline else 44, ceil(lines * spacing + margins + 2) + chrome)
        if editor.height() != height:
            editor.setFixedHeight(height)

    def set_agent_name(self, name):
        self.agent_name = (name or "").strip() or "Aedrova"
        mention = "@" + self.agent_name
        self.suggestion.setText(f"{mention}    ·    Tab or ↵")
        self.suggestion.setAccessibleName(f"Complete mention {mention}. Tab or Return.")
        self.update_mention_label()
        self.command_cue.setText(
            ("Thread reply" if self.thread else "Team chat")
            + "  ·  @"
            + self.agent_name
            + " to build"
        )
        self.mention.setAccessibleName("Mention " + self.agent_name)
        self.mention.setToolTip(f"Insert {mention} · ask your agent to build")
        self.update_suggestion()

    def mention_entries(self):
        """One catalog for typed completion and the toolbar; preserve routing tokens."""
        from aedrova.dots.roles import shown_role

        entries = [("Agents", self.agent_name, "@" + self.agent_name, "Build with your team", None)]
        entries += [
            (
                "Agents",
                r["config"]["name"],
                "<@ai:" + r["id"] + "|" + r["config"]["name"] + ">",
                r["config"].get("role", "AI teammate"),
                None,
            )
            for r in self.ai_teammates
            if not r["paused"]
        ]
        entries += [
            (
                "Buds",
                r["name"],
                "<@dot:" + r["id"] + "|" + r["name"] + ">",
                shown_role(r.get("role")) or "Your AI teammate",
                r,
            )
            for r in self.dots
        ]
        entries += [
            (
                "People",
                p["display_name"],
                "<@" + p["user_id"] + "|" + p["display_name"] + ">",
                p.get("custom_status") or p.get("availability", "Teammate"),
                p,
            )
            for p in self.people
        ]
        entries += [
            ("Notify channel", n, "@" + n, d, None)
            for n, d in (("channel", "Notify this channel"), ("everyone", "Notify everyone"))
        ]
        return entries

    def _mention_match(self):
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            return None, ""
        prefix = (
            self.editor.toPlainText()
            .encode("utf-16-le")[: cursor.position() * 2]
            .decode("utf-16-le")
        )
        match = re.search(r"(?<!\S)@([^@\n]*)$", prefix)
        if not match:
            return None, ""
        return len(prefix[: match.start()].encode("utf-16-le")) // 2, match[1].casefold()

    def mention_start(self):
        start, _ = self._mention_match()
        return start if self.mention_choice else None

    def _select_mention(self, item, previous=None):
        choice = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not choice:
            return
        self.mention_choice = choice
        suffix = " · Bud" if choice[1].startswith("<@dot:") else ""
        self.suggestion.setText("@" + choice[0] + suffix + "    ·    Tab or ↵")
        self.suggestion.setAccessibleName("Insert @" + choice[0] + ". Tab or Return.")

    def update_suggestion(self):
        start, query = self._mention_match()
        selected = self.mention_choice
        self.mention_list.blockSignals(True)
        self.mention_list.clear()
        self.mention_choice = None
        if start is None:
            self.mention_list.blockSignals(False)
            self.mention_list.hide()
            self.suggestion.hide()
            return
        first = chosen = None
        group = None
        for section, name, token, detail, config in self.mention_entries():
            aliases = [name, (config or {}).get("username", "")]
            if query and not any(query in str(alias).casefold() for alias in aliases):
                continue
            if section == "People" and query and query not in name.casefold():
                name = config["username"]
                token = "<@" + config["user_id"] + "|" + name + ">"
            if group != section:
                header = QListWidgetItem(section)
                header.setFlags(Qt.ItemFlag.NoItemFlags)
                header.setSizeHint(QSize(0, 24))
                self.mention_list.addItem(header)
                group = section
            item = QListWidgetItem("@" + name + "  ·  " + str(detail or "Teammate"))
            item.setData(Qt.ItemDataRole.UserRole, (name, token))
            item.setToolTip("@" + name + " · " + str(detail or "Teammate"))
            item.setSizeHint(QSize(0, 38))
            if section == "Agents" and token == "@" + self.agent_name:
                from aedrova.desktop.brand import brand_image

                item.setIcon(QIcon(QPixmap.fromImage(brand_image())))
            elif section == "Buds":
                from aedrova.desktop.bud_art import appearance, sprite

                item.setIcon(QIcon(sprite(appearance(config), str(config.get("color", "")))))
            self.mention_list.addItem(item)
            if first is None:
                first = item
            if selected == (name, token):
                chosen = item
        self.mention_list.blockSignals(False)
        visible = start is not None and first is not None
        if self.mention_list.parentWidget() is not self.window():
            self.mention_list.setParent(self.window())
        self.mention_list.setVisible(visible)
        self.suggestion.setVisible(visible)
        if visible:
            self.mention_list.setFixedHeight(
                min(
                    224,
                    sum(
                        self.mention_list.item(i).sizeHint().height()
                        for i in range(self.mention_list.count())
                    )
                    + 8,
                )
            )
            self._position_mentions()
            self.mention_list.setCurrentItem(chosen or first)
            self._select_mention(chosen or first)

    def completion_key(self, event):
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if self.suggestion.isHidden():
            return False
        if event.key() == Qt.Key.Key_Escape and not modifiers:
            self.suggestion.hide()
            self.mention_list.hide()
        elif event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and not modifiers:
            rows = [
                i
                for i in range(self.mention_list.count())
                if self.mention_list.item(i).data(Qt.ItemDataRole.UserRole)
            ]
            if not rows:
                return False
            step = 1 if event.key() == Qt.Key.Key_Down else -1
            current_row = self.mention_list.currentRow()
            current = rows.index(current_row) if current_row in rows else (-1 if step > 0 else 0)
            self.mention_list.setCurrentRow(rows[(current + step) % len(rows)])
            self.mention_list.scrollToItem(self.mention_list.currentItem())
        elif event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Return, Qt.Key.Key_Enter) and not modifiers:
            self.complete_mention()
        else:
            return False
        event.accept()
        return True

    def complete_mention(self):
        start = self.mention_start()
        if start is None:
            return
        name, token = self.mention_choice
        cursor = self.editor.textCursor()
        cursor.setPosition(start, QTextCursor.MoveMode.KeepAnchor)
        if token.startswith("<@"):
            self.mention_tokens[name] = token
        cursor.insertText("@" + name + " ")
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()
        self.suggestion.hide()
        self.mention_list.hide()

    def insert_mention(self):
        cursor = self.editor.textCursor()
        before = self.editor.toPlainText().encode("utf-16-le")[: cursor.selectionStart() * 2]
        prefix = before.decode("utf-16-le")
        separator = " " if prefix and not prefix[-1].isspace() else ""
        cursor.insertText(separator + "@" + self.agent_name + " ")
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    locked = False
    _placeholder = ""

    def set_placeholder(self, text):
        """The hint for the open conversation; a locked composer keeps saying it is loading."""
        self._placeholder = text
        if not self.locked:
            self.editor.setPlaceholderText(text)

    def set_locked(self, locked):
        """Nothing can be typed or sent, while focus stays put.

        Disabling the composer instead hands focus to the search field, which opens its popup.
        """
        if locked == self.locked:
            return
        self.locked = locked
        self.editor.setReadOnly(locked)
        if locked:
            if self.editor.placeholderText() != LOADING_TEXT:
                self._placeholder = self.editor.placeholderText()
            self.editor.setPlaceholderText(LOADING_TEXT)
            self._held = [
                control
                for control in [*self.findChildren(QAbstractButton), self.permissions]
                if control is not self.send and control.isEnabledTo(self)
            ]
            for control in self._held:
                control.setEnabled(False)
            self.suggestion.hide()
            self.mention_list.hide()
        else:
            if self.editor.placeholderText() == LOADING_TEXT:
                self.editor.setPlaceholderText(self._placeholder)
            for control in self._held:
                control.setEnabled(True)
        self._changed()

    publisher = None  # path -> the function that sends it on Send, or None to refuse it
    revealing = False  # the person chose to see long text in the field; leave it there
    moving = False

    def paste(self, mime):
        """Stage pasted files, images and over-long text. True when the paste was taken."""
        if self.locked:
            return False
        if self.editing is not None:
            # An edit changes only the words; files cannot be added to a sent message.
            files = mime.hasUrls() and all(u.isLocalFile() for u in mime.urls())
            return bool(files or mime.hasImage())
        if mime.hasUrls() and mime.urls() and all(u.isLocalFile() for u in mime.urls()):
            self.stage_files([u.toLocalFile() for u in mime.urls()])
            return True
        if mime.hasImage():
            from PySide6.QtGui import QImage

            from aedrova.desktop.attachment_draft import image_file

            image = QImage(mime.imageData())
            if not image.isNull():
                self.stage_files([image_file(image)])
                return True
        if mime.hasText() and len(mime.text().strip()) > MESSAGE_LIMIT:
            self.stage_text(mime.text())
            return True
        return False

    def stage_files(self, paths):
        from aedrova.desktop.attachment_draft import stage

        if self.editing is not None:
            return

        for path in paths:
            if not Path(path).is_file():
                continue
            publish = self.publisher(path) if self.publisher else (lambda: None)
            if publish is not None:
                stage(self, path, publish)

    def stage_text(self, text):
        from aedrova.desktop.attachment_draft import markdown_file, stage

        path = markdown_file(text)
        publish = self.publisher(path) if self.publisher else (lambda: None)
        if publish is None:
            return None
        card = stage(self, path, publish, text=text)
        if card is not None:
            card.revealed.connect(lambda words, c=card: self.reveal_text(c, words))
        return card

    def reveal_text(self, card, text):
        """Put a long-text card back in the field, where it stays as text."""
        card.discard()
        self.revealing = True
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if self.editor.toPlainText().strip():
            cursor.insertText("\n")
        cursor.insertText(text)
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    def _changed(self):
        text = self.editor.toPlainText().strip()
        if len(text) <= MESSAGE_LIMIT:
            self.revealing = False
        elif not self.revealing and not self.locked and not self.moving and self.editing is None:
            self.moving = True  # staging the card calls back here before the field is cleared
            try:
                staged = self.stage_text(self.editor.toPlainText()) is not None
            finally:
                self.moving = False
            if staged:
                self.editor.clear()  # calls back here with an empty field
                return
        self.update_suggestion()
        has_content = bool(text) or (
            self.editing is None and bool(getattr(self, "attachment_drafts", []))
        )
        dictation = getattr(self, "dictation", None)
        self.stops = self.running and not has_content and self.editing is None
        self.dictates = (
            dictation is not None and not has_content and self.editing is None and not self.stops
        )
        self.send.setEnabled(
            self.stops
            or not self.locked
            and (
                (has_content and len(text) <= MESSAGE_LIMIT)
                or (self.dictates and dictation.state in {"idle", "error", "done"})
            )
        )
        self._show_send_mode()
        self.message_limit.setVisible(len(text) > MESSAGE_LIMIT)
        addressed = re.search(
            r"(?<!\S)@" + re.escape(self.agent_name) + r"(?=$|[\s.,!?])", text, re.I
        )
        window = self.window()
        if addressed and hasattr(window, "workspace_id") and hasattr(window, "settings"):
            from pathlib import Path

            from aedrova.desktop.projects import binding

            saved = binding(window)
            folder = Path(saved.get("folder") or "").name
            scope = f"Project · {folder[:42]}" if folder else "No project connected"
            self.context_hint.setText(scope)
            self.context_hint.show()
        else:
            self.context_hint.hide()

    running = False  # the agent is working in this workspace
    stops = False

    def set_running(self, running):
        if running != self.running:
            self.running = running
            self._changed()

    def _send_or_dictate(self):
        """The button's click. Return in the editor only ever sends."""
        if self.stops:
            self.window().cancel_agent()
            return
        if getattr(self, "dictates", False):
            if self.dictation.state in {"idle", "error", "done"}:
                self.dictation.start()
            return
        self._submit()

    def _show_send_mode(self):
        """One control: dictate while the composer is empty, send once there is something."""
        if self.editing is not None:
            return  # the button is Save until the edit ends
        mode = "dictate" if getattr(self, "dictates", False) else "send"
        if self.stops:
            mode = "stop"
        if getattr(self, "send_mode", None) == mode:
            return
        self.send_mode = mode
        from aedrova.desktop.icons import assign

        if mode == "stop":
            self.send.setProperty("iconName", None)
            self.send.setToolTip("Stop the agent")
            self.send.setAccessibleName("Stop the agent")
            assign(self.send, "stop")
            return
        dictate = mode == "dictate"
        self.send.setProperty("iconName", None)
        self.send.setToolTip(
            "Dictate a message · uses team AI allowance"
            if dictate
            else ("Send reply · Return" if self.thread else "Send message · Return")
        )
        assign(self.send, "waveform" if dictate else "send")
        self.send.setAccessibleName(
            "Dictate a message"
            if dictate
            else ("Send thread reply" if self.thread else "Send message")
        )
        if hasattr(self, "dictation"):
            self.dictation.mic.hide()  # this control does the mic's job

    def _submit(self):
        if self.locked:
            return
        text = self.submission_text()
        if len(text) > MESSAGE_LIMIT:
            return
        if self.editing is not None:
            if not text:
                return
            identifier, changed = self.editing, text != self.edit_original
            self.end_edit()
            if changed:
                self.edit_submitted.emit(identifier, text)
            return
        from aedrova.desktop.attachment_draft import clear

        for _card, publish in list(getattr(self, "attachment_drafts", [])):
            publish()
        clear(self)
        self._changed()
        if text:
            if hasattr(self, "dictation"):
                self.dictation.cancel()
            self.submission = (text, self.editor.document().revision())
            # The words travel to the conversation, passing under the composer's label.
            if motion.depart(self.editor, self.label_area) is not None:
                motion.hint_after(self.editor)
            self.submitted.emit(text)

    def label_area(self):
        """Screen area of the composer above its text, which sent words pass under."""
        if not isValid(self) or not isValid(self.editor):
            return None  # the composer closed while its words were still on their way out
        cursor = self.editor.textCursor()
        cursor.setPosition(0)
        top = self.mapToGlobal(QPoint(0, 0))
        text = self.editor.viewport().mapToGlobal(self.editor.cursorRect(cursor).topLeft())
        return QRect(top.x(), top.y(), self.width(), max(0, text.y() - top.y()))

    def submission_text(self):
        text = self.editor.toPlainText().strip()
        for name, token in self.mention_tokens.items():
            text = re.sub(
                r"(?<!\S)@" + re.escape(name) + r"(?=$|[\s.,!?])", lambda _, t=token: t, text
            )
        return text

    def clear_submission(self, text):
        """Clear only the accepted revision, comparing the actual wire mentions."""
        wire, typed = getattr(self, "sent_as", None) or ("", "")
        if text.strip() == wire.strip():
            text = typed  # Build addresses the agent for the person, so the two differ
        sent = getattr(self, "submission", None)
        if self.submission_text() != text.strip():
            return False
        if sent and sent != (text.strip(), self.editor.document().revision()):
            return False
        self.clear()
        return True

    def clear(self):
        self.submission = None
        self.editor.clear()
        QTimer.singleShot(0, self.editor.setFocus)
