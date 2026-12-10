"""Render local controls for agent replies without treating model links as actions."""

import json
import re
from base64 import b64encode
from functools import lru_cache
from html import escape

from PySide6.QtCore import QBuffer, QIODevice, QRectF, QUrl
from PySide6.QtGui import QColor, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument

from aedrova.desktop.documents import append_document_cards
from aedrova.desktop.icons import icon

ACTION_PREFIX = "aedrova-reply:"
SOURCE_PREFIX = "aedrova-source:"
FILE_PREFIX = "aedrova-file:"
_DASHES = str.maketrans("‐‑‒–—−", "------")
_SOURCE = re.compile(
    r"(?<![\w:/])(?:message|attachment|meeting|memory|agent[-‐‑‒–—−]work|"
    r"build[-‐‑‒–—−]review):[a-f0-9]{8}(?:[-‐‑‒–—−][a-f0-9]{4}){3}"
    r"[-‐‑‒–—−][a-f0-9]{12}(?![\w/-])|(?<![\w:/])project:[a-f0-9]{24}(?![\w/-])",
    re.IGNORECASE,
)
CHOICE_MARKER = "AEDROVA_CHOICES "
REPLY_ACTIONS = (
    ("copy", "Copy response", "copy"),
    ("good", "Good response", "thumb_up"),
    ("bad", "Bad response", "thumb_down"),
)
REPLY_ACTION_LABELS = {ACTION_PREFIX + action: title for action, title, _ in REPLY_ACTIONS}


def reply_action_label(link, *, copied=False, rating=""):
    """The tooltip for an action icon, matching what the icon shows right now."""
    title = REPLY_ACTION_LABELS.get(link)
    if not title:
        return None
    if link == ACTION_PREFIX + "copy" and copied:
        return "Copied"
    for action in ("good", "bad"):
        if link == ACTION_PREFIX + action and rating == action:
            return title + " (selected)"
    return title


class HoverTip:
    """One tooltip at a time: after a short pause on an icon, once, and gone when you leave.

    Showing a tooltip on every hover event made labels flash repeatedly when the pointer
    crossed the icons, and showed a stale label after an icon had changed.
    """

    DELAY = 450

    def __init__(self, owner):
        from PySide6.QtCore import QTimer

        self.key, self.pending = None, None
        self.timer = QTimer(owner)
        self.timer.setSingleShot(True)
        self.timer.setInterval(self.DELAY)
        self.timer.timeout.connect(self.show)

    def move(self, key, text, widget):
        """Call on every pointer move with the icon under it (key None when over none)."""
        from PySide6.QtWidgets import QToolTip

        if key == self.key:
            return
        self.key = key
        self.timer.stop()
        QToolTip.hideText()
        self.pending = (text, widget) if key is not None and text else None
        if self.pending:
            self.timer.start()

    def show(self):
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QToolTip

        if self.pending:
            text, widget = self.pending
            QToolTip.showText(QCursor.pos(), text, widget)

    def leave(self):
        self.move(None, None, None)


def reply_anchor_at(document, point):
    layout = document.documentLayout()
    anchor = layout.anchorAt(point)
    if anchor:
        return anchor
    block = document.lastBlock()
    bounds = layout.blockBoundingRect(block)
    if not bounds.contains(point):
        return ""
    fragments = block.begin()
    while not fragments.atEnd():
        fragment = fragments.fragment()
        style = fragment.charFormat()
        action = style.anchorHref()
        if style.isImageFormat() and action in REPLY_ACTION_LABELS:
            offset = fragment.position() - block.position()
            line = block.layout().lineForTextPosition(offset)
            if line.isValid():
                left = line.cursorToX(offset)[0]
                right = line.cursorToX(offset + fragment.length())[0]
                if QRectF(
                    bounds.x() + min(left, right),
                    bounds.y() + line.y(),
                    abs(right - left),
                    line.height(),
                ).contains(point):
                    return action
        fragments += 1
    return ""


def citations(text):
    return tuple(
        dict.fromkeys(match[0].translate(_DASHES).lower() for match in _SOURCE.finditer(text))
    )


def compact_citations(document, *, color):
    """Change the display only. Keep identifiers intact in copied source text."""
    numbered, edits = {}, []
    block = document.begin()
    while block.isValid():
        if not block.blockFormat().nonBreakableLines():
            fragments = block.begin()
            while not fragments.atEnd():
                fragment = fragments.fragment()
                if not fragment.charFormat().isAnchor():
                    text = fragment.text()
                    for match in _SOURCE.finditer(text):
                        source = match[0].translate(_DASHES).lower()
                        number = numbered.setdefault(source, len(numbered) + 1)
                        start = len(text[: match.start()].encode("utf-16-le")) // 2
                        end = len(text[: match.end()].encode("utf-16-le")) // 2
                        edits.append(
                            (fragment.position() + start, fragment.position() + end, source, number)
                        )
                fragments += 1
        block = block.next()
    cursor = QTextCursor(document)
    for start, end, source, number in reversed(edits):
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        style = QTextCharFormat()
        style.setAnchor(True)
        style.setAnchorHref(SOURCE_PREFIX + source)
        style.setToolTip(source)
        style.setForeground(QColor(color))
        cursor.insertText(f"Source {number}", style)


@lru_cache(maxsize=48)
def action_image(name, color):
    image = icon(name, color).pixmap(40, 40).toImage()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return "data:image/png;base64," + b64encode(bytes(buffer.data())).decode("ascii"), image


def streaming_body(text):
    body, separator, line = text.rpartition("\n")
    if separator and line and CHOICE_MARKER.startswith(line):
        return body.rstrip()
    return text.partition("\n" + CHOICE_MARKER)[0]


YES_NO = ("Yes, go ahead", "No, change something")
EITHER_OR = ("You choose the best option", "Explain the difference")
# How an agent asks the person to decide. Offers such as "Let me know if…" are not questions.
_ASKS = re.compile(
    r"(?:^|(?<=[.!:\n]))[ \t]*(?:\*\*)?"
    r"(?P<opener>do you want|do you need|should i|shall i|would you like|would you prefer|"
    r"can you confirm|could you confirm|can i|may i|want me to|is that|does that|"
    r"ok(?:ay)? to|ready for me to|which|what)\b",
    re.IGNORECASE,
)


def _asked(text):
    """The decision the agent ends on, as one line, or "" when it does not ask for one."""
    visible = re.sub(r"```[\s\S]*?(?:```|$)", " ", str(text or ""))
    visible = visible.split("\n## Recorded command results")[0].split(f"\n{CHOICE_MARKER}")[0]
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", visible) if p.strip()]
    if not paragraphs or not paragraphs[-1].rstrip("*_` ").endswith("?"):
        return ""
    tail = "\n".join(paragraphs[-4:])  # a question may wrap a short list of what it means
    found = list(_ASKS.finditer(tail))
    if not found:
        return ""
    question = " ".join(tail[found[-1].start("opener") :].replace("**", "").split())
    return question if len(question) <= 300 else "…" + question[-299:]


def closing_question(text):
    """The question an answer button or typed reply is answering."""
    body, marker, _ = str(text or "").rpartition("\n" + CHOICE_MARKER)
    if not marker:
        return _asked(text)
    lines = [line.strip().replace("**", "") for line in body.splitlines() if line.strip()]
    return _asked(body) or (lines[-1][-300:] if lines and lines[-1].endswith("?") else "")


def response_parts(text):
    body, separator, payload = text.strip().rpartition("\n" + CHOICE_MARKER)
    if separator:
        payload, _, suffix = payload.partition("\n")
        body = "\n\n".join(part.strip() for part in (body, suffix) if part.strip())
        try:
            options = json.loads(payload)
        except ValueError:
            options = None
        if (
            isinstance(options, list)
            and 2 <= len(options) <= 5
            and all(
                isinstance(option, str)
                and 1 <= len(option.strip()) <= 240
                and "\n" not in option
                and "\r" not in option
                for option in options
            )
        ):
            options = tuple(dict.fromkeys(option.strip() for option in options))
            return body, options if len(options) >= 2 else ()
        return body, ()

    match = re.search(
        r"(?im)^(?:[^\n]*\b(?:pick|choose|select)\b[^\n]*\boption\b[^\n]*:)\s*\n"
        r"(?P<options>(?:[ \t]*\d+[.)][ \t]+[^\n]+\n?){2,})",
        text,
    )
    if not match or text[: match.start()].count("```") % 2:
        question = _asked(text)
        if not question:
            return text, ()
        # The model did not mark its choices: still give buttons, and the card's text box.
        choosing = re.match(r"(?i)(which|what|should i|would you prefer)\b", question)
        return text, EITHER_OR if choosing and re.search(r"\bor\b", question) else YES_NO
    options = tuple(
        re.sub(r"^[ \t]*\d+[.)][ \t]+", "", line).replace("**", "").strip()
        for line in match.group("options").splitlines()
    )
    if len(options) > 5 or any(not option or len(option) > 240 for option in options):
        return text, ()
    start, end = match.span("options")
    return (text[:start].rstrip() + "\n\n" + text[end:].lstrip()).strip(), options


def append_response_actions(
    document,
    options,
    rating,
    *,
    choice_color="#1759bf",
    action_color="#525d6b",
    file_summary=None,
    card_background="",
    show_choices=True,
    copied=False,
    documents=(),
):
    block = document.begin()
    while block.isValid():
        fragments = block.begin()
        while not fragments.atEnd():
            fragment = fragments.fragment()
            style = fragment.charFormat()
            if style.anchorHref().casefold().startswith((ACTION_PREFIX, SOURCE_PREFIX)):
                cursor = QTextCursor(document)
                cursor.setPosition(fragment.position())
                cursor.setPosition(
                    fragment.position() + fragment.length(), QTextCursor.MoveMode.KeepAnchor
                )
                style.setAnchor(False)
                style.setAnchorHref("")
                style.setFontUnderline(False)
                cursor.setCharFormat(style)
                # Editing a fragment invalidates the current iterator. Restart the block.
                fragments = block.begin()
                continue
            fragments += 1
        block = block.next()
    compact_citations(document, color=choice_color)
    cursor = QTextCursor(document)
    cursor.movePosition(QTextCursor.MoveOperation.End)
    for index, option in enumerate(options if show_choices else ()):
        cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
        cursor.insertHtml(
            f'<a href="{ACTION_PREFIX}choice-{index}" '
            f'style="text-decoration:none;font-weight:600;color:{choice_color}">'
            f"›&nbsp; {escape(option)}</a>"
        )
    if documents:
        append_document_cards(
            cursor,
            documents,
            prefix=ACTION_PREFIX,
            link_color=choice_color,
            background=card_background,
        )
    if file_summary:
        append_file_summary(cursor, file_summary, card_background)
    cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
    links, images = [], set()
    for action, title, glyph in REPLY_ACTIONS:
        selected = rating == action
        done = copied and action == "copy"
        label = "Copied" if done else title + (" (selected)" if selected else "")
        url, image = action_image(
            "check" if done else glyph, choice_color if selected or done else action_color
        )
        document.addResource(QTextDocument.ResourceType.ImageResource, QUrl(url), image)
        images.add(url)
        links.append(
            f'<a href="{ACTION_PREFIX}{action}">'
            f'<img src="{url}" width="19" height="19" alt="{label}" /></a>'
        )
    cursor.insertHtml("&nbsp;&nbsp;&nbsp;".join(links))
    return images


def append_file_summary(cursor, summary, background):
    total, additions, deletions, files = summary
    title = f"Changed {total} " + ("file" if total == 1 else "files")
    rows = []
    for path, plus, minus in files:
        numbers = change_numbers(plus, minus)
        wrapped_path = "&#8203;".join(escape(path[i : i + 28]) for i in range(0, len(path), 28))
        rows.append(f'<tr><td>{wrapped_path}</td><td align="right">{numbers}</td></tr>')
    remaining = total - len(files)
    footer = f"<tr><td>+ {remaining} more</td><td></td></tr>" if remaining else ""
    cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
    cursor.insertHtml(
        f'<table cellspacing="0" cellpadding="6" width="100%" bgcolor="{background}">'
        f"<tr><td><b>{title}</b> &nbsp; {change_numbers(additions, deletions)}</td>"
        f'<td align="right"><a href="{ACTION_PREFIX}changes">Review changes</a></td></tr>'
        + "".join(rows)
        + footer
        + "</table>"
    )
    cursor.movePosition(QTextCursor.MoveOperation.End)
    if total:
        cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
        cursor.insertHtml(
            "Your folder is unchanged so far. Choose <b>Review changes</b> to check these files "
            "and apply them."
        )
        cursor.movePosition(QTextCursor.MoveOperation.End)


def change_numbers(plus, minus):
    if plus is None:
        return "No line count"
    return f'<span style="color:#238852">+{plus}</span> <span style="color:#d84f5f">−{minus}</span>'
