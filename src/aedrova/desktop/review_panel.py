"""The docked build review panel: each changed file in calm, coloured code, and one Approve.

The panel only shows and asks. Loading and applying stay with the guarded review flow in
`review.py`, which the window connects to it.
"""

from html import escape

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QLinearGradient,
    QPainter,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextLayout,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop.dialogs import button, label
from aedrova.desktop.icons import assign
from aedrova.desktop.review import change_kind, summary_line
from aedrova.desktop.review_diff import rows
from aedrova.desktop.theme import LIGHT, diff_tints, selection, syntax_colors

NO_CHANGES = "This build made no changes to your project."
SHADOW_WIDTH = 16
GUTTER = 11  # "  12   +   " before each line of code
SIGN = 7  # the column of the + or − sign
ROW_GAP = 0.6  # of the font's height between lines of code, so rows breathe on every platform


def _gutter(row):
    if row.kind == "fold":
        return " " * GUTTER
    number = row.old if row.kind == "remove" else row.new
    sign = {"add": "+", "remove": "−"}.get(row.kind, " ")
    return f"{number or '':>4}   {sign}   "[:GUTTER].ljust(GUTTER)


def _ranges(row, text_length, formats):
    """The coloured stretches of one row: line number, sign and syntax."""
    if row.kind == "fold":
        return [(0, text_length, formats["fold"])]
    ranges = [(0, 4, formats["number"])]
    if row.kind in ("add", "remove"):
        ranges.append((SIGN, 1, formats[row.kind]))
    ranges.extend((GUTTER + s.start, s.length, formats[s.kind]) for s in row.spans)
    return ranges


class CodeView(QTextEdit):
    """Read-only code whose changed rows are tinted edge to edge, padding included."""

    def __init__(self):
        super().__init__()
        self.tints = []  # one QColor or None per row
        self.gap = 0  # pixels between rows; Qt collapses the margins of neighbouring rows

    def paintEvent(self, event):  # noqa: N802
        if self.tints:
            viewport = self.viewport()
            layout = self.document().documentLayout()
            offset = -self.verticalScrollBar().value()
            painter = QPainter(viewport)
            block = self.cursorForPosition(QPoint(0, 0)).block()
            while block.isValid():
                rect = layout.blockBoundingRect(block).translated(0, offset)
                if rect.top() > viewport.height():
                    break
                number = block.blockNumber()
                colour = self.tints[number] if number < len(self.tints) else None
                if colour is not None:
                    # Half the gap above and below, so neighbouring tints meet.
                    top, height = rect.top() - self.gap / 2, rect.height() + self.gap
                    painter.fillRect(QRectF(0, top, viewport.width(), height), colour)
                block = block.next()
            painter.end()
        super().paintEvent(event)


class EdgeShadow(QWidget):
    """A soft shadow the panel casts onto the chat beside it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedWidth(SHADOW_WIDTH)
        self.theme = LIGHT

    def set_theme(self, theme):
        self.theme = theme
        self.update()

    def paintEvent(self, event):  # noqa: N802
        strength = 77 if self.theme.name == "dark" else 20
        gradient = QLinearGradient(self.width(), 0, 0, 0)
        gradient.setColorAt(0, QColor(0, 0, 0, strength))
        gradient.setColorAt(1, QColor(0, 0, 0, 0))
        painter = QPainter(self)
        painter.fillRect(QRect(0, 0, self.width(), self.height()), gradient)


class ReviewPanel(QFrame):
    closed = Signal()
    approve_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ReviewPanel")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Review changes")
        self.theme, self.review, self.index = LIGHT, None, 0
        self.cached, self.approved = {}, False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.tabBar().hide()
        self.preview = None
        outer = layout
        outer.addWidget(self.tabs)
        self.code_tab = QWidget()
        self.tabs.addTab(self.code_tab, "Code")
        layout = QVBoxLayout(self.code_tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Two quiet rows, as in the design: the panel's own tab with the totals, then the file.
        bar = QHBoxLayout()
        bar.setContentsMargins(16, 10, 12, 8)
        bar.setSpacing(8)
        self.tab_label = QLabel("Review")
        self.tab_label.setObjectName("ReviewTab")
        self.total_label = QLabel()
        self.total_label.setTextFormat(Qt.TextFormat.RichText)
        self.previous_button = button("", "Previous file", "icon")
        self.position_label = label("", "muted")
        self.next_button = button("", "Next file", "icon")
        self.close_button = button("×", "Close review", "icon")
        assign(self.previous_button, "chevron_left")
        assign(self.next_button, "chevron_right")
        for control in (self.previous_button, self.next_button, self.close_button):
            control.setFixedSize(28, 28)
        bar.addWidget(self.tab_label)
        bar.addWidget(self.total_label)
        bar.addStretch(1)
        bar.addWidget(self.previous_button)
        bar.addWidget(self.position_label)
        bar.addWidget(self.next_button)
        bar.addWidget(self.close_button)
        layout.addLayout(bar)
        file_row = QHBoxLayout()
        file_row.setContentsMargins(16, 4, 16, 10)
        file_row.setSpacing(10)
        self.path_label = QLabel()
        self.path_label.setTextFormat(Qt.TextFormat.RichText)
        self.path_label.setMinimumWidth(80)
        self.kind_label = label("", "muted")
        self.counts_label = QLabel()
        self.counts_label.setTextFormat(Qt.TextFormat.RichText)
        file_row.addWidget(self.path_label, 1)
        file_row.addWidget(self.kind_label)
        file_row.addWidget(self.counts_label)
        layout.addLayout(file_row)
        self.top_rule = QFrame()
        self.top_rule.setFixedHeight(1)
        layout.addWidget(self.top_rule)

        self.code = CodeView()
        self.code.setReadOnly(True)
        self.code.setFrameShape(QFrame.Shape.NoFrame)
        self.code.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.code.setAcceptRichText(False)
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.code.setAccessibleName("Changed code")
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setFamilies(["SF Mono", "Menlo", "Cascadia Mono", "Consolas", font.family()])
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setFixedPitch(True)
        font.setPointSizeF(12)
        self.code.setFont(font)
        self.code.document().setDocumentMargin(22)
        self.code.installEventFilter(self)
        self.note = label("", "muted", wrap=True)
        self.note.setObjectName("ReviewNote")  # padded by the stylesheet
        self.note.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.code, 1)
        layout.addWidget(self.note, 1)

        self.bottom_rule = QFrame()
        self.bottom_rule.setFixedHeight(1)
        layout.addWidget(self.bottom_rule)
        footer = QHBoxLayout()
        footer.setContentsMargins(24, 14, 20, 16)
        footer.setSpacing(12)
        footer_text = QVBoxLayout()
        footer_text.setSpacing(2)
        self.summary = label("", "muted")
        self.status = label("", "muted", wrap=True)
        footer_text.addWidget(self.summary)
        footer_text.addWidget(self.status)
        footer.addLayout(footer_text, 1)
        self.approve_button = button("Approve", "Approve and copy the changes into your project")
        self.approve_button.setProperty("role", "primary")
        self.approve_button.setMinimumWidth(112)
        footer.addWidget(self.approve_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(footer)

        self.previous_button.clicked.connect(lambda: self.step(-1))
        self.next_button.clicked.connect(lambda: self.step(1))
        self.close_button.clicked.connect(self.closed.emit)
        self.approve_button.clicked.connect(self.approve_requested.emit)
        self.set_theme(LIGHT)

    # Content

    def show_review(self, review):
        self.review, self.index, self.cached, self.approved = review, 0, {}, False
        self.summary.setText(summary_line(review.changes))
        tints = diff_tints(self.theme)
        added = removed = 0
        for change in review.changes:
            plus, minus = change.line_counts()
            added += plus or 0
            removed += minus or 0
        self.total_label.setText(
            f'<span style="color:{tints["add_bar"]}">+{added}</span>&nbsp;&nbsp;'
            f'<span style="color:{tints["remove_bar"]}">−{removed}</span>'
        )
        self.status.setText("")
        self.approve_button.setText("Approve")
        self.approve_button.setEnabled(bool(review.changes))
        many = len(review.changes) > 1
        for control in (self.previous_button, self.position_label, self.next_button):
            control.setVisible(many)
        self.render()

    def step(self, delta):
        if not self.review or not self.review.changes:
            return
        index = max(0, min(len(self.review.changes) - 1, self.index + delta))
        if index != self.index:
            self.index = index
            self.render()

    def render(self):
        changes = self.review.changes if self.review else ()
        if not changes:
            for widget in (self.path_label, self.kind_label, self.counts_label):
                widget.setText("")
            self.show_note(NO_CHANGES)
            return
        change = changes[self.index]
        self.position_label.setText(f"{self.index + 1} of {len(changes)}")
        self.previous_button.setEnabled(self.index > 0)
        self.next_button.setEnabled(self.index < len(changes) - 1)
        folder, _, name = change.path.rpartition("/")
        t = self.theme
        self.path_label.setText(
            (f'<span style="color:{t.muted}">{escape(folder)}/</span>' if folder else "")
            + f'<span style="color:{t.text}">{escape(name)}</span>'
        )
        self.path_label.setToolTip(change.path)
        self.kind_label.setText(change_kind(change))
        added, removed = change.line_counts()
        tints = diff_tints(t)
        self.counts_label.setVisible(added is not None)
        self.counts_label.setText(
            f'<span style="color:{tints["add_bar"]}">+{added}</span>&nbsp;&nbsp;'
            f'<span style="color:{tints["remove_bar"]}">−{removed}</span>'
        )
        if self.index not in self.cached:
            self.cached[self.index] = rows(change)
        result = self.cached[self.index]
        if isinstance(result, str):
            self.show_note(result)
            return
        self.note.hide()
        self.code.show()
        self.paint_rows(result)

    def show_note(self, text):
        self.code.hide()
        self.code.tints = []
        self.code.setPlainText("")
        self.note.setText(text)
        self.note.show()

    def paint_rows(self, result):
        t, tints, colours = self.theme, diff_tints(self.theme), syntax_colors(self.theme)

        def coloured(colour, weight=None):
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(colour))
            if weight is not None:
                fmt.setFontWeight(weight)
            return fmt

        formats = {kind: coloured(colour) for kind, colour in colours.items()}
        formats["fold"] = coloured(tints["fold_text"])
        formats["number"] = coloured(t.muted)
        for kind in ("add", "remove"):
            formats[kind] = coloured(tints[f"{kind}_bar"], QFont.Weight.DemiBold)
        spacing = QTextBlockFormat()
        self.code.gap = round(ROW_GAP * self.code.fontMetrics().height())
        spacing.setTopMargin(self.code.gap)
        spacing.setBottomMargin(self.code.gap)
        backgrounds = {kind: QColor(tints[f"{kind}_bg"]) for kind in ("add", "remove")}

        # Text, spacing and row tints in one edit; colours go straight onto each line's
        # layout, so even a long file is coloured without re-laying the document out.
        document = self.code.document()
        self.code.setPlainText("\n".join(_gutter(r) + r.text for r in result))
        cursor = QTextCursor(document)
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.mergeBlockFormat(spacing)
        cursor.endEditBlock()
        self.code.tints = [backgrounds.get(row.kind) for row in result]
        block = document.firstBlock()
        for row in result:
            ranges = []
            for start, length, fmt in _ranges(row, block.length() - 1, formats):
                piece = QTextLayout.FormatRange()
                piece.start, piece.length, piece.format = start, length, fmt
                ranges.append(piece)
            block.layout().setFormats(ranges)
            block = block.next()
        document.markContentsDirty(0, document.characterCount())  # lay out once, coloured
        self.code.verticalScrollBar().setValue(0)
        self.code.horizontalScrollBar().setValue(0)

    # States

    def show_app(self, project, entry):
        from aedrova.desktop.appfilters import registry
        from aedrova.desktop.build_preview import BuildPreview

        self.clear_app()
        app = QWidget()
        layout = QVBoxLayout(app)
        layout.setContentsMargins(0, 0, 0, 0)
        close = button("×", "Close app preview", "icon")
        close.clicked.connect(self.closed.emit)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        registry.hold("build-preview")
        self.preview_view = BuildPreview(project, entry, app)
        layout.addWidget(self.preview_view, 1)
        self.preview = app
        self.tabs.insertTab(0, app, "App")
        self.tabs.tabBar().show()
        self.tabs.setCurrentWidget(app)

    def clear_app(self):
        if self.preview is not None:
            from aedrova.desktop.appfilters import registry

            self.preview_view.release()
            self.preview_view = None
            self.tabs.removeTab(self.tabs.indexOf(self.preview))
            self.preview.deleteLater()
            self.preview = None
            registry.release("build-preview")
        self.tabs.tabBar().hide()

    def clear(self):
        self.clear_app()
        self.review, self.index, self.cached, self.approved = None, 0, {}, False
        self.code.tints = []
        self.code.setPlainText("")

    def set_busy(self):
        """Another action of the shared review flow is running; Approve waits for it."""
        self.approve_button.setEnabled(False)

    def set_idle(self):
        if self.review is not None and not self.approved:
            self.approve_button.setText("Approve")
            self.approve_button.setEnabled(bool(self.review.changes))

    def set_approving(self):
        self.status.setText("")
        self.approve_button.setText("Approving…")
        self.approve_button.setEnabled(False)

    def set_approved(self, folder_name):
        self.approved = True
        self.approve_button.setText("Approved")
        self.approve_button.setEnabled(False)
        self.status.setText(f"Copied into {folder_name}")

    def show_loading(self):
        self.review, self.index, self.cached, self.approved = None, 0, {}, False
        for widget in (self.path_label, self.kind_label, self.counts_label, self.summary):
            widget.setText("")
        for control in (self.previous_button, self.position_label, self.next_button):
            control.hide()
        self.status.setText("")
        self.approve_button.setText("Approve")
        self.approve_button.setEnabled(False)
        self.show_note("Loading changes…")

    def set_error(self, text):
        if self.review is None:
            self.show_note(text)
            return
        self.status.setText(text)
        self.approve_button.setText("Approve")
        self.approve_button.setEnabled(bool(self.review and self.review.changes))

    # Look and keys

    def set_theme(self, theme):
        from aedrova.desktop.icons import refresh

        self.theme = theme
        self.setStyleSheet(
            f"#ReviewPanel {{ background: {theme.bg}; }}"
            f"QTextEdit {{ background: {theme.bg}; color: {theme.text};"
            f" selection-background-color: {selection(theme)[0]}; selection-color: {theme.text}; }}"
        )
        for rule in (self.top_rule, self.bottom_rule):
            rule.setStyleSheet(f"background: {theme.border};")
        refresh(self, theme)
        if self.review is not None:
            self.render()

    def keyPressEvent(self, event):  # noqa: N802
        if not self.handle_key(event.key()):
            super().keyPressEvent(event)

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.code and event.type() == QEvent.Type.KeyPress:
            return self.handle_key(event.key())
        return super().eventFilter(watched, event)

    def handle_key(self, key):
        if key == Qt.Key.Key_Escape:
            self.closed.emit()
        elif key == Qt.Key.Key_Left:
            self.step(-1)
        elif key == Qt.Key.Key_Right:
            self.step(1)
        else:
            return False
        return True
