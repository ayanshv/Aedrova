"""Rows for the docked review panel: numbered diff lines, folded context and syntax spans.

Each side of a change is lexed whole, so multi-line strings and comments colour correctly,
then the diff picks every row's colours from the side it shows.
"""

import difflib
from dataclasses import dataclass

from pygments.lexers import get_lexer_for_filename
from pygments.token import Comment, Keyword, Name, Number, String
from pygments.util import ClassNotFound

CONTEXT = 3
FOLD_OVER = 6
MAX_BYTES = 1024 * 1024
EXACT_LINES = 1500  # past this, an exact diff of repetitive lines can take minutes


@dataclass(frozen=True)
class Span:
    start: int
    length: int
    kind: str


@dataclass(frozen=True)
class Row:
    kind: str  # "add", "remove", "context" or "fold"
    old: int | None
    new: int | None
    text: str
    spans: tuple[Span, ...] = ()


def _kind(token):
    if token in Comment:
        return "comment"
    if token in String:
        return "string"
    if token in Number:
        return "number"
    if token in Name.Function:
        return "function"
    if token in Name.Class or token in Keyword.Type or token in Name.Builtin:
        return "type"
    if token in Keyword:
        return "keyword"
    return None


def _lines(text):
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _raw_lines(text):
    """Each line with its own ending, so a changed ending or final newline still differs."""
    lines = text.split("\n")
    raw = [line + "\n" for line in lines[:-1]]
    if lines[-1]:
        raw.append(lines[-1])
    return raw


def _shown(line):
    return line.removesuffix("\n").removesuffix("\r")


def line_spans(text, path):
    """One tuple of spans per line of `text`; plain text gets empty tuples."""
    count = len(_lines(text))
    try:
        lexer = get_lexer_for_filename(path, stripnl=False, ensurenl=False)
    except ClassNotFound:
        return [()] * count
    result = [[] for _ in range(count)]
    line = column = 0
    for token, value in lexer.get_tokens(text.replace("\r\n", "\n")):
        kind = _kind(token)
        for index, piece in enumerate(value.split("\n")):
            if index:
                line, column = line + 1, 0
            if kind and piece and line < count:
                result[line].append(Span(column, len(piece), kind))
            column += len(piece)
    return [tuple(spans) for spans in result]


def _texts(change):
    """(before, after) text, or None when the file cannot be shown inline."""
    old = change.before.data if change.before else b""
    new = change.after.data if change.after else b""
    if len(old) + len(new) > MAX_BYTES or b"\0" in old + new:
        return None
    try:
        return old.decode(), new.decode()
    except UnicodeDecodeError:
        return None


def _fold(numbered):
    """Collapse unchanged runs longer than FOLD_OVER, keeping CONTEXT lines beside changes."""
    result, index = [], 0
    while index < len(numbered):
        if numbered[index].kind != "context":
            result.append(numbered[index])
            index += 1
            continue
        end = index
        while end < len(numbered) and numbered[end].kind == "context":
            end += 1
        run = numbered[index:end]
        if len(run) > FOLD_OVER:
            head = run[:CONTEXT] if index > 0 else []
            tail = run[-CONTEXT:] if end < len(numbered) else []
            hidden = len(run) - len(head) - len(tail)
            noun = "line" if hidden == 1 else "lines"
            run = [*head, Row("fold", None, None, f"⋯ {hidden} unchanged {noun}"), *tail]
        result.extend(run)
        index = end
    return result


def rows(change):
    """The panel's rows for one file, or the one-line note for files it cannot show."""
    texts = _texts(change)
    if texts is None:
        return change.diff()
    old_text, new_text = texts
    old, new = _raw_lines(old_text), _raw_lines(new_text)
    old_spans = line_spans(old_text, change.path) if old else []
    new_spans = line_spans(new_text, change.path) if new else []
    numbered = []
    matcher = difflib.SequenceMatcher(
        None, old, new, autojunk=len(old) + len(new) > EXACT_LINES
    )
    for operation, a, b, c, d in matcher.get_opcodes():
        if operation == "equal":
            for i, j in zip(range(a, b), range(c, d), strict=True):
                numbered.append(Row("context", i + 1, j + 1, _shown(new[j]), new_spans[j]))
            continue
        for i in range(a, b):
            numbered.append(Row("remove", i + 1, None, _shown(old[i]), old_spans[i]))
        for j in range(c, d):
            numbered.append(Row("add", None, j + 1, _shown(new[j]), new_spans[j]))
    return _fold(numbered)
