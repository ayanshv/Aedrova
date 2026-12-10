"""Split a response into the blocks that each get their own widget.

Qt's Markdown converter handles prose well and everything else badly: code loses its language
and spacing, tables turn into pipes. So prose stays Markdown, and code, tables, quotes and
rules are lifted out here first. Streaming text may stop in the middle of any of them; an
unfinished fence is an open code block, and a half-written table stays prose until its divider
row arrives, so the layout never flickers between shapes.
"""

import re
from dataclasses import dataclass, field

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*([^\s`]*)[^`]*$")
_RULE = re.compile(r"^ {0,3}([-*_])(?:\s*\1){2,}\s*$")
_DIVIDER = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_QUOTE = re.compile(r"^ {0,3}>\s?(.*)$")
_TONES = (
    ("warning", re.compile(r"^\W*(warning|caution|danger)\b", re.I)),
    ("important", re.compile(r"^\W*important\b", re.I)),
    ("note", re.compile(r"^\W*(note|tip|heads up)\b", re.I)),
)
_ALERT = re.compile(r"^\[!(note|tip|important|warning|caution)\]\s*$", re.I)


@dataclass
class Block:
    kind: str  # text, code, table, callout, rule
    text: str = ""
    language: str = ""
    complete: bool = True
    tone: str = ""
    header: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    align: list = field(default_factory=list)


def _cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line)]


def _alignment(cell):
    cell = cell.strip()
    if cell.startswith(":") and cell.endswith(":"):
        return "center"
    return "right" if cell.endswith(":") else "left"


def _tone(lines):
    first = lines[0] if lines else ""
    alert = _ALERT.match(first.strip())
    if alert:
        name = alert.group(1).lower()
        return {"tip": "note", "caution": "warning"}.get(name, name), lines[1:]
    for tone, pattern in _TONES:
        if pattern.match(first):
            return tone, lines
    return "quote", lines


def parse_blocks(text, *, streaming=False):
    lines = str(text or "").split("\n")
    blocks, prose = [], []

    def flush():
        joined = "\n".join(prose).strip("\n")
        if joined.strip():
            blocks.append(Block("text", joined))
        prose.clear()

    index = 0
    while index < len(lines):
        line = lines[index]
        fence = _FENCE.match(line)
        if fence:
            flush()
            marker, language = fence.group(1), fence.group(2)
            body, index, closed = [], index + 1, False
            while index < len(lines):
                closing = lines[index].strip()
                if closing.startswith(marker[0] * len(marker)) and set(closing) == {marker[0]}:
                    closed = True
                    index += 1
                    break
                body.append(lines[index])
                index += 1
            blocks.append(
                Block("code", "\n".join(body), language, complete=closed or not streaming)
            )
            continue
        if (
            "|" in line
            and index + 1 < len(lines)
            and "|" in lines[index + 1]
            and _DIVIDER.match(lines[index + 1])
            and len(_cells(line)) == len(_cells(lines[index + 1]))
        ):
            flush()
            header = _cells(line)
            align = [_alignment(cell) for cell in _cells(lines[index + 1])]
            rows, index = [], index + 2
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                row = _cells(lines[index])
                rows.append((row + [""] * len(header))[: len(header)])
                index += 1
            blocks.append(Block("table", header=header, rows=rows, align=align))
            continue
        if _QUOTE.match(line):
            flush()
            quoted = []
            while index < len(lines) and _QUOTE.match(lines[index]):
                quoted.append(_QUOTE.match(lines[index]).group(1))
                index += 1
            tone, quoted = _tone(quoted)
            blocks.append(Block("callout", "\n".join(quoted).strip(), tone=tone))
            continue
        if _RULE.match(line) and not (prose and prose[-1].strip() and "|" in prose[-1]):
            # A line of dashes right under text would be a heading underline in Markdown.
            previous = prose[-1].strip() if prose else ""
            if not previous or line.strip()[0] != "-":
                flush()
                blocks.append(Block("rule"))
                index += 1
                continue
        prose.append(line)
        index += 1
    flush()
    return blocks


FILE_SPAN = re.compile(
    r"(?<![\[`])`((?:[\w.@+-]+/)*[\w.@+-]+\.[A-Za-z][A-Za-z0-9]{0,5})(?::\d+)?`(?!\])"
)
FILE_PREFIX = "aedrova-file:"


def link_files(text):
    """Turn `src/app.py` in prose into a link the app can open. Code blocks are left alone."""
    return FILE_SPAN.sub(lambda m: f"[`{m[1]}`]({FILE_PREFIX}{m[1]})", text)
