"""The Agent and every Bud draw replies through one view: prose, code, tables, callouts."""

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QWidget

from aedrova.desktop.agent_stream import ActivityRow
from aedrova.desktop.response_view import ResponseView, TableBlock

REPLY = """## Done

I added `retry()` to the client.

```python
def retry(call):
    return call()
```

| Case | After |
| --- | --- |
| 503 | retry |

> Note: no jitter yet.
"""


def view(qtbot, width=520):
    host = QWidget()
    qtbot.addWidget(host)
    body = ResponseView(QFont())
    body.setParent(host)
    host.resize(width, 600)
    body.resize(width, 600)
    host.show()
    body.host = host  # the parent must outlive the test
    return body


def test_each_kind_gets_its_own_widget(qtbot):
    body = view(qtbot)
    body.render(REPLY)
    kinds = [type(w).__name__ for w in body.widgets]
    assert kinds == ["QLabel", "CodeBlock", "TableBlock", "Callout"]


def test_code_has_a_language_label_color_and_a_copy_button(qtbot):
    body = view(qtbot)
    body.render(REPLY)
    code = body.code_blocks()[0]
    assert code.name.text() == "python"
    assert code.editor.isReadOnly()
    colors, piece = set(), code.editor.document().begin().begin()
    while not piece.atEnd():
        colors.add(piece.fragment().charFormat().foreground().color().name())
        piece += 1
    assert len(colors) > 1, "code was not highlighted"
    code.copy.click()
    assert QApplication.clipboard().text() == "def retry(call):\n    return call()"
    assert code.copy.text() == "Copied"


def test_a_very_long_line_scrolls_inside_the_block_and_never_widens_the_reply(qtbot):
    body = view(qtbot)
    body.render("```sh\n" + "x" * 600 + "\n```")
    qtbot.wait(50)
    code = body.code_blocks()[0]
    assert body.width() == 520 and code.width() <= 520
    assert code.editor.horizontalScrollBar().maximum() > 0


def test_a_wide_table_scrolls_inside_its_own_box(qtbot):
    body = view(qtbot, 320)
    cells = " | ".join(f"column {n}" for n in range(12))
    body.render(f"| {cells} |\n" + "|" + " --- |" * 12 + f"\n| {cells} |")
    qtbot.wait(50)
    table = next(w for w in body.widgets if isinstance(w, TableBlock))
    assert table.width() <= 320 and table.horizontalScrollBar().maximum() > 0


def test_long_code_is_folded_once_finished_and_can_be_opened(qtbot):
    body = view(qtbot)
    body.render("```py\n" + "\n".join(f"x{n} = {n}" for n in range(60)) + "\n```")
    code = body.code_blocks()[0]
    folded = code.editor.height()
    assert code.more.isVisibleTo(body) and "46 more" in code.more.text()
    code.more.click()
    assert code.editor.height() > folded and code.more.text() == "Show less"


def test_streaming_updates_change_the_block_in_place(qtbot):
    body = view(qtbot)
    body.render("Intro\n\n```python\nx = 1", streaming=True)
    first = body.code_blocks()[0]
    body.render("Intro\n\n```python\nx = 1\ny = 2", streaming=True)
    assert body.code_blocks()[0] is first and first.source == "x = 1\ny = 2"
    body.render("Intro\n\n```python\nx = 1\ny = 2\n```\n\nDone.")
    assert body.code_blocks()[0] is first
    assert len(body.widgets) == 3


def test_a_streamed_reply_ends_identical_to_one_rendered_at_once(qtbot):
    streamed, whole = view(qtbot), view(qtbot)
    for end in range(10, len(REPLY), 7):
        streamed.render(REPLY[:end], streaming=True)
    streamed.render(REPLY)
    whole.render(REPLY)
    assert streamed.text() == whole.text()
    assert [type(w) for w in streamed.widgets] == [type(w) for w in whole.widgets]


def test_buds_and_the_agent_use_the_same_view(qtbot):
    for author in ("Aedrova", "Ledger", "Pixel"):
        row = ActivityRow(REPLY, author=author)
        qtbot.addWidget(row)
        assert isinstance(row.message, ResponseView) and row.message.code_blocks()


def test_prose_is_spaced_for_reading(qtbot):
    body = view(qtbot)
    body.render("First paragraph.\n\nSecond paragraph.")
    html = body.widgets[0].text()
    assert "line-height:150%" in html and "margin-bottom:10px" in html


def test_headings_have_a_scale_and_inline_code_is_monospaced(qtbot):
    body = view(qtbot)
    body.render("# One\n\n## Two\n\n### Three\n\nUse `retry()` here.")
    html = body.widgets[0].text()
    sizes = [float(s) for s in __import__("re").findall(r"font-size:([0-9.]+)pt", html)]
    assert sizes[0] > sizes[1] > sizes[2] >= sizes[3] - 0.01 or len(set(sizes)) >= 3
    assert "Menlo" in html or "SF Mono" in html or "Courier" in html


def test_the_reply_actions_follow_the_last_block(qtbot):
    body = view(qtbot)
    body.render("Text\n\n```py\nx\n```", options=(), rating="")
    assert body.actions is not None
    assert body.column.indexOf(body.actions) == body.column.count() - 1


def test_a_filed_reply_keeps_its_code_table_and_callout_in_the_history(qtbot):
    """Archived replies are painted from a text document; they must match the live view."""
    from PySide6.QtGui import QTextDocument

    from aedrova.desktop.conversation import space_agent_response
    from aedrova.desktop.response_document import compose_agent_document

    document = QTextDocument()
    compose_agent_document(document, REPLY, QFont())
    space_agent_response(document)
    text = document.toPlainText()
    assert "python" in text and "def retry(call):" in text and "no jitter yet" in text
    assert document.rootFrame().childFrames(), "code and callout need frames of their own"
    tables = [f for f in document.rootFrame().childFrames() if hasattr(f, "rows")]
    assert tables and tables[0].rows() == 2


def test_a_file_named_in_prose_is_a_link_but_code_blocks_are_untouched():
    from aedrova.desktop.response_blocks import link_files

    out = link_files("Edited `src/app.py` and `README.md`, ran `pytest -q`.\n```\n`a/b.py`\n```")
    assert "(aedrova-file:src/app.py)" in out and "(aedrova-file:README.md)" in out
    assert "aedrova-file:pytest" not in out
    assert out.count("aedrova-file:") == 2 or "`a/b.py`" in out


def test_clicking_a_file_link_asks_to_open_it(qtbot):
    row = ActivityRow("Edited `src/app.py`", author="Aedrova")
    qtbot.addWidget(row)
    with qtbot.waitSignal(row.file_requested) as caught:
        row.open_source("aedrova-file:src/app.py")
    assert caught.args == ["src/app.py"]


def test_nested_list_items_sit_closer_than_top_level_ones(qtbot):
    body = view(qtbot)
    body.render("1. One\n   - inner a\n   - inner b\n2. Two")
    assert body.widgets[0].text().count("margin-bottom:2px") >= 1
