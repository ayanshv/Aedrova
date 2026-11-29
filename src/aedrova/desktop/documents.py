"""Documents the agent creates, such as a PRD. Only these become PDFs, never its replies."""

import re
from html import escape

START = "AEDROVA_DOCUMENT"
END = "AEDROVA_END_DOCUMENT"
MAX_DOCUMENTS = 3
EXCERPT_CHARS = 360

# Sent with every reply prompt, so the model marks what it created apart from what it says.
INSTRUCTIONS = (
    "When the person asks you to create a document, such as a PRD, spec, proposal, brief or "
    "report, write the document itself between a line `AEDROVA_DOCUMENT Title of the "
    "document` and a line `AEDROVA_END_DOCUMENT`. Aedrova shows only that part as a PDF with "
    "a preview; writing it this way is allowed and is not editing a file. Keep your own "
    "remarks and questions outside those two lines. Never use them for an answer, "
    "explanation, recap or anything else you are saying to the person, however long it is."
)

_BLOCK = re.compile(
    r"^" + START + r"[ \t]+(?P<title>[^\n]*)$(?P<body>.*?)(?:^" + END + r"[ \t]*$|\Z)",
    re.MULTILINE | re.DOTALL,
)


def split_documents(text, *, streaming=False):
    """(the agent's own words, ((title, markdown), ...)).

    While a reply is still arriving, an unfinished document is held back instead of
    filling the chat. A finished reply that never closed its document keeps all of it.
    """
    text = str(text or "")
    documents, kept, last = [], [], 0
    for match in _BLOCK.finditer(text):
        if text[: match.start()].count("```") % 2 or len(documents) == MAX_DOCUMENTS:
            continue  # a marker quoted in a code block is only text
        title = match["title"].strip().strip("\"'#* ")[:120] or "Document"
        body = match["body"].strip()
        kept.append(text[last : match.start()].strip())
        last = match.end()
        unfinished = streaming and not match.group().rstrip().endswith(END)
        if unfinished:
            kept.append(f"_Writing “{title}”…_")
        elif body:
            documents.append((title, body))
    kept.append(text[last:].strip())
    words = "\n\n".join(part for part in kept if part)
    if streaming:  # a marker that is only partly here yet
        head, _, line = words.rpartition("\n")
        if line and START.startswith(line):
            words = head.rstrip()
    return words, tuple(documents)


def plain_markdown(text):
    """The reply and its documents as one piece of Markdown, for copying."""
    words, documents = split_documents(text)
    return "\n\n".join(
        part
        for part in (words, *(f"# {title}\n\n{body}" for title, body in documents))
        if part
    )


def safe_document(markdown):
    """Markdown as a document that loads no files, addresses or HTML."""
    from PySide6.QtGui import QTextDocument

    from aedrova.desktop.conversation import SafeDocument

    document = SafeDocument()
    document.setMarkdown(markdown, QTextDocument.MarkdownFeature.MarkdownNoHTML)
    return document


def numbered_sources(markdown):
    """Citation identifiers mean nothing on paper, so number them."""
    from aedrova.desktop.response_actions import _SOURCE

    numbers = {}
    return _SOURCE.sub(
        lambda m: f"Source {numbers.setdefault(m[0].lower(), len(numbers) + 1)}", markdown
    )


def titled(title, markdown):
    body = numbered_sources(markdown)
    return body if body.lstrip().startswith("# ") else f"# {title}\n\n{body}"


def excerpt(markdown):
    text = " ".join(safe_document(numbered_sources(markdown)).toPlainText().split())
    if len(text) <= EXCERPT_CHARS:
        return text
    return text[:EXCERPT_CHARS].rsplit(" ", 1)[0] + "…"


def append_document_cards(cursor, documents, *, prefix, link_color, background):
    from PySide6.QtGui import QTextBlockFormat, QTextCharFormat

    style = f"font-weight:600;color:{link_color}"
    for index, (title, body) in enumerate(documents):
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
        cursor.insertHtml(
            f'<table cellspacing="0" cellpadding="8" width="100%" bgcolor="{background}">'
            f"<tr><td><b>{escape(title)}</b> &nbsp; PDF · {len(body.split()):,} words</td></tr>"
            f"<tr><td>{escape(excerpt(body))}</td></tr>"
            f'<tr><td><a href="{prefix}document-{index}-preview" style="{style}">Preview</a>'
            f' &nbsp;·&nbsp; <a href="{prefix}document-{index}-pdf" style="{style}">'
            "Download PDF</a></td></tr></table>"
        )
        cursor.movePosition(cursor.MoveOperation.End)


def write_pdf(path, title, markdown):
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPdfWriter

    document = safe_document(titled(title, markdown))
    document.setDefaultFont(QFont("Helvetica", 11))
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(18, 18, 18, 18), QPageLayout.Unit.Millimeter)
    writer.setTitle(title)
    document.print_(writer)


def file_name(title):
    return re.sub(r"[^\w .()-]+", " ", title).strip(" .")[:80].strip() or "Document"


def save_document(parent, title, markdown):
    """Download the document as a PDF the person chooses a place for, then open it."""
    from pathlib import Path

    from PySide6.QtCore import QStandardPaths, QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QFileDialog

    folder = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DownloadLocation
    ) or str(Path.home())
    path, _ = QFileDialog.getSaveFileName(
        parent,
        "Download PDF",
        str(Path(folder) / f"{file_name(title)}.pdf"),
        "PDF document (*.pdf)",
    )
    if not path:
        return
    window = parent.window()
    # QPdfWriter reports nothing when it cannot write, so check what arrived.
    write_pdf(path, title, markdown)
    saved = Path(path).is_file() and Path(path).stat().st_size > 0
    if hasattr(window, "notify"):
        window.notify(
            f"Saved {Path(path).name}"
            if saved
            else "The PDF could not be saved there. Choose another folder."
        )
    if saved:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def preview_document(parent, title, markdown):
    """Read the whole document before downloading it."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QHBoxLayout, QTextBrowser, QVBoxLayout

    from aedrova.desktop.controls import AppDialog
    from aedrova.desktop.dialogs import button

    dialog = AppDialog(parent.window())
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.setWindowTitle(title)
    dialog.resize(720, 760)
    layout = QVBoxLayout(dialog)
    view = QTextBrowser()
    view.setOpenLinks(False)
    view.setAccessibleName("Document preview: " + title)
    document = safe_document(titled(title, markdown))
    document.setParent(view)
    view.setDocument(document)
    layout.addWidget(view)
    row = QHBoxLayout()
    row.addStretch()
    download = button("Download PDF", role="primary")
    download.clicked.connect(lambda: save_document(parent, title, markdown))
    row.addWidget(download)
    layout.addLayout(row)
    dialog.show()
    return dialog
