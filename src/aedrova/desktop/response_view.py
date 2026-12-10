"""How an Agent or Bud response is drawn: one block per kind, the same for everyone.

Prose is Markdown in a label, tuned for reading. Code, tables, callouts and rules are widgets of
their own, so code can scroll sideways, be copied and fold away without the conversation ever
growing wider. Updates while streaming change only the block that changed.
"""

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QKeySequence,
    QPalette,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop.response_blocks import link_files, parse_blocks

COLLAPSE_AFTER = 24  # lines; longer finished code folds to its first FOLDED lines
FOLDED = 14
CODE_SURFACE = {
    "body": "#16181d",
    "bar": "#1c1f25",
    "line": "#2a2e36",
    "text": "#d6d9df",
    "quiet": "#8a909b",
}
TOKEN_COLORS = (  # a calm palette that holds up on the dark surface
    ("Comment", "#7d8590"),
    ("Keyword.Constant", "#d8a0f0"),
    ("Keyword", "#c49af0"),
    ("Name.Function", "#7fb4f5"),
    ("Name.Class", "#e6c07b"),
    ("Name.Decorator", "#e6c07b"),
    ("Name.Builtin", "#7fb4f5"),
    ("Name.Tag", "#f0838f"),
    ("Name.Attribute", "#e6c07b"),
    ("Literal.String", "#9fd3a0"),
    ("Literal.Number", "#e8a56c"),
    ("Operator.Word", "#c49af0"),
    ("Generic.Deleted", "#f0838f"),
    ("Generic.Inserted", "#9fd3a0"),
)
CALLOUT_ACCENT = {
    "warning": "#d99a2b",
    "important": "#7b6ee0",
    "note": "#4a8fd9",
    "quote": "",
}


SLIM_SCROLL = (
    "QScrollArea { background: transparent; border: none; }"
    "QScrollArea > QWidget > QWidget { background: transparent; }"
    "QScrollBar:horizontal { height: 6px; background: transparent; margin: 0; }"
    "QScrollBar::handle:horizontal { background: rgba(128,128,128,90); border-radius: 3px;"
    " min-width: 24px; }"
    "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }"
    "QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }"
)


def is_dark():
    return QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128


def mix(foreground, background, amount):
    """`foreground` laid over `background` at `amount` (0..1), as a hex colour."""
    a, b = QColor(foreground), QColor(background)
    return QColor(
        round(a.red() * amount + b.red() * (1 - amount)),
        round(a.green() * amount + b.green() * (1 - amount)),
        round(a.blue() * amount + b.blue() * (1 - amount)),
    ).name()


def hairline():
    palette = QApplication.palette()
    return mix(
        palette.color(QPalette.ColorRole.Text), palette.color(QPalette.ColorRole.Window), 0.14
    )


def mono_font(size):
    font = QFont()
    font.setFamilies(["SF Mono", "Menlo", "Consolas", "Monaco", "Courier New"])
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPointSizeF(size)
    return font


def token_formats():
    """Pygments token type -> text format, built once per call site."""
    from pygments.token import Token

    formats = []
    for name, color in TOKEN_COLORS:
        kind = Token
        for part in name.split("."):
            kind = getattr(kind, part)
        shape = QTextCharFormat()
        shape.setForeground(QColor(color))
        if name.startswith("Comment"):
            shape.setFontItalic(True)
        formats.append((kind, shape))
    return formats


def highlight(editor, code, language):
    """Colour the code by its language; unknown languages stay plain."""
    from pygments import lex
    from pygments.lexers import TextLexer, get_lexer_by_name
    from pygments.util import ClassNotFound

    try:
        lexer = get_lexer_by_name(language, stripnl=False) if language else TextLexer()
    except ClassNotFound:
        lexer = TextLexer()
    formats = token_formats()
    cursor = QTextCursor(editor.document())
    cursor.beginEditBlock()
    position = 0
    for kind, value in lex(code, lexer):
        end = position + len(value)
        shape = next((f for k, f in formats if kind in k), None)
        if shape is not None and value.strip():
            cursor.setPosition(position)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(shape)
        position = end
    cursor.endEditBlock()


class CodeEditor(QPlainTextEdit):
    """Read-only code that scrolls sideways but never swallows the conversation's scrolling."""

    def wheelEvent(self, event):  # noqa: N802
        bar = self.horizontalScrollBar()
        sideways = abs(event.angleDelta().x()) > abs(event.angleDelta().y())
        if sideways and bar.maximum() > 0:
            super().wheelEvent(event)
        else:
            event.ignore()


class CodeBlock(QFrame):
    def __init__(self, block, parent=None):
        super().__init__(parent)
        self.setObjectName("ResponseCode")
        self.setStyleSheet(
            f"#ResponseCode {{ background: {CODE_SURFACE['body']}; border-radius: 12px;"
            f" border: 1px solid {CODE_SURFACE['line']}; }}"
        )
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.language, self.source, self.folded = block.language, "", False
        self.expandable = block.complete and block.text.count("\n") + 1 > COLLAPSE_AFTER
        self.expanded = False
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("ResponseCodeBar")
        bar.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        bar.setStyleSheet(
            f"#ResponseCodeBar {{ background: {CODE_SURFACE['bar']};"
            f" border-top-left-radius: 11px; border-top-right-radius: 11px;"
            f" border-bottom: 1px solid {CODE_SURFACE['line']}; }}"
        )
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 6, 8, 6)
        self.name = QLabel((block.language or "text").lower())
        self.name.setStyleSheet(f"color: {CODE_SURFACE['quiet']}; font-size: 12px;")
        row.addWidget(self.name)
        row.addStretch()
        self.copy = QPushButton("Copy")
        self.copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy.setFlat(True)
        self.copy.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.copy.setAccessibleName("Copy code")
        self.copy.setStyleSheet(
            f"QPushButton {{ color: {CODE_SURFACE['quiet']}; font-size: 12px; border: none;"
            f" padding: 3px 8px; border-radius: 8px; background: transparent; }}"
            f"QPushButton:hover {{ color: {CODE_SURFACE['text']}; background: {CODE_SURFACE['line']}; }}"  # noqa: E501
        )
        self.copy.clicked.connect(self.copy_code)
        row.addWidget(self.copy)
        column.addWidget(bar)
        self.editor = CodeEditor()
        self.editor.setReadOnly(True)
        self.editor.setFrameShape(QFrame.Shape.NoFrame)
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.editor.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.editor.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.editor.setFont(mono_font(12.5))
        self.editor.setTabStopDistance(QFontMetrics(self.editor.font()).horizontalAdvance(" ") * 4)
        self.editor.setAccessibleName("Code")
        self.editor.setStyleSheet(
            f"QPlainTextEdit {{ background: {CODE_SURFACE['body']}; color: {CODE_SURFACE['text']};"
            f" border: none; padding: 10px 14px; selection-background-color: #36507a; }}"
            "QScrollBar:horizontal { height: 6px; background: transparent; margin: 0 10px 4px 10px; }"  # noqa: E501
            "QScrollBar::handle:horizontal { background: #3a3f49; border-radius: 3px; min-width: 24px; }"  # noqa: E501
            "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }"
            "QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }"  # noqa: E501
        )
        self.editor.document().setDocumentMargin(0)
        column.addWidget(self.editor)
        self.more = QPushButton()
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.setFlat(True)
        self.more.setStyleSheet(
            f"QPushButton {{ color: {CODE_SURFACE['quiet']}; font-size: 12px; border: none;"
            f" border-top: 1px solid {CODE_SURFACE['line']}; padding: 7px; background: transparent;"
            f" border-bottom-left-radius: 11px; border-bottom-right-radius: 11px; }}"
            f"QPushButton:hover {{ color: {CODE_SURFACE['text']}; }}"
        )
        self.more.clicked.connect(self.toggle)
        column.addWidget(self.more)
        self.more.hide()
        self.update_block(block)

    def update_block(self, block):
        if block.text != self.source:
            self.source = block.text
            self.editor.setPlainText(block.text)
            highlight(self.editor, block.text, block.language)
        self.more.setVisible(self.expandable)
        self.fit()

    def lines(self):
        return self.source.count("\n") + 1

    def shown_lines(self):
        if self.expandable and not self.expanded:
            return FOLDED
        return self.lines()

    def fit(self):
        metrics = QFontMetrics(self.editor.font())
        height = metrics.lineSpacing() * self.shown_lines() + 28
        bar = self.editor.horizontalScrollBar()
        if bar.maximum() > 0:
            height += bar.sizeHint().height()
        self.editor.setFixedHeight(height)
        if self.expandable:
            hidden = self.lines() - FOLDED
            self.more.setText("Show less" if self.expanded else f"Show {hidden} more lines")

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, self, self.fit)

    def toggle(self):
        self.expanded = not self.expanded
        self.fit()

    def copy_code(self):
        QApplication.clipboard().setText(self.source)
        self.copy.setText("Copied")
        QTimer.singleShot(1500, self, lambda: self.copy.setText("Copy"))


def inline(text, line):
    """Bold, italics and code inside a table cell."""
    import re
    from html import escape

    text = escape(text)
    mono = ", ".join(f"'{name}'" for name in ("SF Mono", "Menlo", "Consolas", "Courier New"))
    text = re.sub(
        r"`([^`]+)`",
        lambda m: (
            f'<span style="font-family: {mono}; background-color: {line};">'
            f"&nbsp;{m.group(1)}&nbsp;</span>"
        ),
        text,
    )
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    return re.sub(r"(?<![*\w])\*([^*]+)\*(?![*\w])", r"<i>\1</i>", text)


def table_html(block, text_color, line):
    def cell(tag, value, align, edge):
        pad = "padding: 7px 18px 7px 0px;" if align != "right" else "padding: 7px 0px 7px 18px;"
        weight = "font-weight: 600;" if tag == "th" else ""
        return (
            f'<{tag} align="{align}" style="{pad} {weight} border-bottom: 1px solid {edge};'
            f' color: {text_color};">{value}</{tag}>'
        )

    head = "".join(
        cell("th", inline(text, line), block.align[i], line) for i, text in enumerate(block.header)
    )
    body = "".join(
        "<tr>"
        + "".join(
            cell("td", inline(text, line), block.align[i], line) for i, text in enumerate(row)
        )
        + "</tr>"
        for row in block.rows
    )
    return f'<table cellspacing="0" cellpadding="0"><tr>{head}</tr>{body}</table>'


class TableBlock(QScrollArea):
    """A table that scrolls sideways inside its own box instead of widening the message."""

    def __init__(self, block, font, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(SLIM_SCROLL)
        self.grid = QLabel()
        self.grid.setTextFormat(Qt.TextFormat.RichText)
        self.grid.setFont(font)
        self.grid.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setWidget(self.grid)
        self.setWidgetResizable(False)
        self.setAccessibleName("Table")
        self.update_block(block)

    def update_block(self, block):
        text = QApplication.palette().color(QPalette.ColorRole.Text).name()
        self.grid.setText(table_html(block, text, hairline()))
        self.grid.adjustSize()
        self.fit()

    def fit(self):
        wide = self.grid.width() > self.width() - 2
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded if wide else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.setFixedHeight(self.grid.height() + 2 + (10 if wide else 0))

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, self, self.fit)

    def wheelEvent(self, event):  # noqa: N802
        if abs(event.angleDelta().x()) > abs(event.angleDelta().y()):
            super().wheelEvent(event)
        else:
            event.ignore()

    def sizeHint(self):  # noqa: N802
        return QSize(0, self.height())


class Callout(QFrame):
    def __init__(self, block, font, parent=None):
        super().__init__(parent)
        self.setObjectName("ResponseCallout")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 8, 8)
        self.label = QLabel()
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setWordWrap(True)
        self.label.setFont(font)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.label)
        self.update_block(block)

    def update_block(self, block):
        from aedrova.desktop.conversation import markdown_html

        palette = QApplication.palette()
        accent = CALLOUT_ACCENT.get(block.tone) or mix(
            palette.color(QPalette.ColorRole.Text), palette.color(QPalette.ColorRole.Window), 0.35
        )
        tint = mix(
            accent, palette.color(QPalette.ColorRole.Window), 0.07 if block.tone != "quote" else 0.0
        )
        self.setStyleSheet(
            f"#ResponseCallout {{ border-left: 3px solid {accent}; background: {tint};"
            f" border-top-right-radius: 6px; border-bottom-right-radius: 6px; }}"
        )
        self.label.setText(
            markdown_html(link_files(block.text), base_font=self.label.font(), agent=True)
        )


class Rule(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.update_block(None)

    def update_block(self, _block):
        self.setStyleSheet(f"background: {hairline()};")


class ResponseView(QWidget):
    """The body of one Agent or Bud response."""

    linkActivated = Signal(str)
    linkHovered = Signal(str)

    def __init__(self, font=None, parent=None):
        super().__init__(parent)
        self.base_font = font or QFont()
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(10)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Maximum)
        self.widgets, self.shapes, self.contents = [], [], []
        self.actions = None
        self.last = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # -- compatibility with the label this replaced --------------------------------------

    def labels(self):
        return [w for w in self.widgets if isinstance(w, QLabel) and w.textInteractionFlags()]

    def textInteractionFlags(self):
        first = self.labels()
        none = Qt.TextInteractionFlag.NoTextInteraction
        return first[0].textInteractionFlags() if first else none

    def setSelection(self, start, length):
        first = self.labels()
        if first:
            first[0].setSelection(start, length)

    def selectedText(self):
        return next((w.selectedText() for w in self.labels() if w.hasSelectedText()), "")

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Copy) and self.selectedText():
            QApplication.clipboard().setText(self.selectedText())
            return
        super().keyPressEvent(event)

    def text(self):
        parts = [w.text() for w in self.widgets if isinstance(w, QLabel)]
        parts += [w.source for w in self.widgets if isinstance(w, CodeBlock)]
        if self.actions is not None:
            parts.append(self.actions.text())
        return "\n".join(parts)

    def plain_text(self):
        from PySide6.QtGui import QTextDocument

        document = QTextDocument()
        document.setHtml(self.text())
        return document.toPlainText()

    def code_blocks(self):
        return [w for w in self.widgets if isinstance(w, CodeBlock)]

    # -- drawing -----------------------------------------------------------------------

    def render(
        self,
        source,
        *,
        streaming=False,
        options=None,
        rating="",
        file_summary=None,
        copied=False,
        documents=(),
        plain=False,
    ):
        self.last = (source, streaming, options, rating, file_summary, copied, documents, plain)
        blocks = parse_blocks(source, streaming=streaming)
        self.setUpdatesEnabled(False)
        try:
            for index, block in enumerate(blocks):
                self.place(index, block)
            for stale in self.widgets[len(blocks) :]:
                self.column.removeWidget(stale)
                stale.hide()
                stale.deleteLater()
            del (
                self.widgets[len(blocks) :],
                self.shapes[len(blocks) :],
                self.contents[len(blocks) :],
            )
            self.render_actions(options, rating, file_summary, copied, documents, plain)
        finally:
            self.setUpdatesEnabled(True)

    def place(self, index, block):
        content = (block.text, block.language, block.complete, block.tone, block.header, block.rows)
        if index < len(self.widgets) and self.shapes[index] == block.kind:
            if self.contents[index] == content:
                return
            widget = self.widgets[index]
            if block.kind == "text":
                self.draw_text(widget, block.text)
            elif block.kind != "rule":
                widget.update_block(block)
            self.contents[index] = content
            return
        widget = self.make(block)
        if index < len(self.widgets):
            old = self.widgets[index]
            self.column.removeWidget(old)
            old.hide()
            old.deleteLater()
            self.widgets[index], self.shapes[index], self.contents[index] = (
                widget,
                block.kind,
                content,
            )
        else:
            self.widgets.append(widget)
            self.shapes.append(block.kind)
            self.contents.append(content)
        self.column.insertWidget(index, widget)
        widget.show()  # widgets added to a shown parent start hidden

    def make(self, block):
        if block.kind == "code":
            return CodeBlock(block)
        if block.kind == "table":
            return TableBlock(block, self.base_font)
        if block.kind == "callout":
            return Callout(block, self.base_font)
        if block.kind == "rule":
            return Rule()
        label = self.new_label()
        self.draw_text(label, block.text)
        return label

    def new_label(self):
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setFont(self.base_font)
        label.setWordWrap(True)
        label.setMargin(0)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        label.linkActivated.connect(self.linkActivated)
        label.linkHovered.connect(self.linkHovered)
        return label

    def draw_text(self, label, text):
        from aedrova.desktop.conversation import markdown_html

        label.setText(markdown_html(link_files(text), base_font=self.base_font, agent=True))

    def render_actions(self, options, rating, file_summary, copied, documents, plain):
        """Replies, ratings and document cards: one trailing label, after every block."""
        from aedrova.desktop.conversation import markdown_html

        wanted = bool(documents) or (not plain and (options is not None or bool(file_summary)))
        if not wanted:
            if self.actions is not None:
                self.column.removeWidget(self.actions)
                self.actions.hide()
                self.actions.deleteLater()
                self.actions = None
            return
        if self.actions is None:
            self.actions = self.new_label()
            self.actions.setAccessibleName("Response actions")
            self.column.addWidget(self.actions)
            self.actions.show()
        self.actions.setText(
            markdown_html(
                "",
                base_font=self.base_font,
                agent=True,
                options=None if plain else options,
                rating=rating,
                file_summary=file_summary,
                copied=copied,
                documents=documents,
            )
        )

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self.last is not None:
            QTimer.singleShot(0, self, self.redraw)

    def redraw(self):
        if self.last is None:
            return
        source, *rest = self.last
        self.contents = [None] * len(self.contents)
        self.render(
            source,
            streaming=rest[0],
            options=rest[1],
            rating=rest[2],
            file_summary=rest[3],
            copied=rest[4],
            documents=rest[5],
            plain=rest[6],
        )
