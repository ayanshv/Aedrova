"""The same response blocks, laid into a text document for the conversation history.

Finished replies live in the message list, which paints text documents rather than hosting
widgets. Code, tables and callouts are therefore built as document frames and tables here, so
a reply reads the same after it is filed as it did while it streamed. Copying a single code
block and scrolling it sideways need real widgets, so the history wraps long lines instead.
"""

from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPalette,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocumentFragment,
    QTextFrameFormat,
    QTextLength,
    QTextTableCellFormat,
    QTextTableFormat,
)
from PySide6.QtWidgets import QApplication

from aedrova.desktop.response_blocks import parse_blocks
from aedrova.desktop.response_view import (
    CALLOUT_ACCENT,
    CODE_SURFACE,
    hairline,
    mix,
    token_formats,
)

CODE_BLOCK = 0x100200  # marks a block of code, so prose typography leaves it alone


def mono_family():
    font = QFont()
    font.setFamilies(["SF Mono", "Menlo", "Consolas", "Monaco", "Courier New"])
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font.families()


def lex_formats(code, language):
    """(start, end, format) runs for the code, coloured by language."""
    from pygments import lex
    from pygments.lexers import TextLexer, get_lexer_by_name
    from pygments.util import ClassNotFound

    try:
        lexer = get_lexer_by_name(language, stripnl=False) if language else TextLexer()
    except ClassNotFound:
        lexer = TextLexer()
    formats, position, runs = token_formats(), 0, []
    for kind, value in lex(code, lexer):
        end = position + len(value)
        shape = next((f for k, f in formats if kind in k), None)
        if shape is not None and value.strip():
            runs.append((position, end, shape))
        position = end
    return runs


def insert_prose(cursor, text, base_font):
    from aedrova.desktop.conversation import markdown_document

    prose = markdown_document(text, base_font=base_font)
    cursor.insertFragment(QTextDocumentFragment(prose))


def insert_code(cursor, block, size):
    frame = QTextFrameFormat()
    frame.setBackground(QColor(CODE_SURFACE["body"]))
    frame.setBorder(1)
    frame.setBorderBrush(QColor(CODE_SURFACE["line"]))
    frame.setBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
    frame.setPadding(10)
    frame.setTopMargin(6)
    frame.setBottomMargin(6)
    cursor.insertFrame(frame)
    base = QTextBlockFormat()
    base.setProperty(CODE_BLOCK, True)
    base.setLineHeight(135, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
    base.setTopMargin(0)
    base.setBottomMargin(0)
    plain = QTextCharFormat()
    plain.setFontFamilies(mono_family())
    plain.setFontPointSize(size * 0.92)
    plain.setForeground(QColor(CODE_SURFACE["text"]))
    label = QTextCharFormat(plain)
    label.setForeground(QColor(CODE_SURFACE["quiet"]))
    label.setFontPointSize(size * 0.78)
    cursor.setBlockFormat(base)
    cursor.insertText((block.language or "text").lower(), label)
    spacer = QTextBlockFormat(base)
    spacer.setTopMargin(6)
    cursor.insertBlock(spacer)
    start = cursor.position()
    lines = block.text.split("\n")
    for number, line in enumerate(lines):
        if number:
            cursor.insertBlock(base)
        cursor.insertText(line, plain)
    paint_code(cursor.document(), start, block.text, block.language, plain)
    cursor.movePosition(QTextCursor.MoveOperation.End)


def paint_code(document, start, code, language, plain):
    """Colour each token. Positions are mapped line by line, as blocks replace newlines."""
    runs = lex_formats(code, language)
    if not runs:
        return
    line_starts, position = [], 0
    for line in code.split("\n"):
        line_starts.append(position)
        position += len(line) + 1
    block = document.findBlock(start)
    blocks = []
    for _ in line_starts:
        if not block.isValid():
            break
        blocks.append(block)
        block = block.next()
    for begin, end, shape in runs:
        for index, line_start in enumerate(line_starts[: len(blocks)]):
            line_end = line_start + len(code.split("\n")[index])
            low, high = max(begin, line_start), min(end, line_end)
            if low < high:
                cursor = QTextCursor(blocks[index])
                cursor.setPosition(blocks[index].position() + (low - line_start))
                cursor.setPosition(
                    blocks[index].position() + (high - line_start), QTextCursor.MoveMode.KeepAnchor
                )
                merged = QTextCharFormat(shape)
                cursor.mergeCharFormat(merged)


def insert_table(cursor, block, base_font):
    palette = QApplication.palette()
    line = hairline()
    table_format = QTextTableFormat()
    table_format.setBorder(0)
    table_format.setCellSpacing(0)
    table_format.setCellPadding(6)
    table_format.setWidth(QTextLength(QTextLength.Type.PercentageLength, 100))
    table_format.setTopMargin(6)
    table_format.setBottomMargin(6)
    table = cursor.insertTable(len(block.rows) + 1, len(block.header), table_format)
    for column, title in enumerate(block.header):
        fill(table.cellAt(0, column), title, block.align[column], True, line, palette)
    for row_number, row in enumerate(block.rows, start=1):
        for column, value in enumerate(row):
            fill(table.cellAt(row_number, column), value, block.align[column], False, line, palette)
    cursor.movePosition(QTextCursor.MoveOperation.End)


def fill(cell, text, align, header, line, palette):
    shape = QTextTableCellFormat()
    shape.setBottomBorder(1)
    shape.setBottomBorderBrush(QBrush(QColor(line)))
    shape.setBottomBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
    cell.setFormat(shape)
    cursor = cell.firstCursorPosition()
    block = QTextBlockFormat()
    from PySide6.QtCore import Qt

    block.setAlignment(
        {"right": Qt.AlignmentFlag.AlignRight, "center": Qt.AlignmentFlag.AlignHCenter}.get(
            align, Qt.AlignmentFlag.AlignLeft
        )
    )
    cursor.setBlockFormat(block)
    fragment = QTextCharFormat()
    if header:
        fragment.setFontWeight(QFont.Weight.DemiBold)
    import re

    pieces = re.split(r"(`[^`]+`)", text)
    for piece in pieces:
        if piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
            code = QTextCharFormat(fragment)
            code.setFontFamilies(mono_family())
            code.setFontFixedPitch(True)
            shade = QColor(palette.color(QPalette.ColorRole.Text))
            shade.setAlpha(15)
            code.setBackground(shade)
            cursor.insertText(piece[1:-1], code)
        elif piece:
            cursor.insertText(re.sub(r"\*\*([^*]+)\*\*", r"\1", piece), fragment)


def insert_callout(cursor, block, base_font):
    palette = QApplication.palette()
    accent = CALLOUT_ACCENT.get(block.tone) or mix(
        palette.color(QPalette.ColorRole.Text), palette.color(QPalette.ColorRole.Window), 0.35
    )
    frame = QTextFrameFormat()
    frame.setBorder(0)
    frame.setLeftMargin(0)
    frame.setPadding(8)
    frame.setTopMargin(6)
    frame.setBottomMargin(6)
    tint = QColor(mix(accent, palette.color(QPalette.ColorRole.Window), 0.10))
    frame.setBackground(tint)
    cursor.insertFrame(frame)
    insert_prose(cursor, block.text, base_font)
    cursor.movePosition(QTextCursor.MoveOperation.End)


def insert_rule(cursor):
    frame = QTextFrameFormat()
    frame.setBorder(0)
    frame.setHeight(1)
    frame.setBackground(QColor(hairline()))
    frame.setTopMargin(10)
    frame.setBottomMargin(10)
    cursor.insertFrame(frame)
    cursor.movePosition(QTextCursor.MoveOperation.End)


def compose_agent_document(document, text, base_font):
    """Fill `document` with the response: prose, code, tables, callouts and rules in order."""
    cursor = QTextCursor(document)
    size = base_font.pointSizeF() if base_font.pointSizeF() > 0 else 14
    for block in parse_blocks(text):
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if block.kind == "text":
            insert_prose(cursor, block.text, base_font)
        elif block.kind == "code":
            insert_code(cursor, block, size)
        elif block.kind == "table":
            insert_table(cursor, block, base_font)
        elif block.kind == "callout":
            insert_callout(cursor, block, base_font)
        elif block.kind == "rule":
            insert_rule(cursor)
        cursor = QTextCursor(document)
    return document
