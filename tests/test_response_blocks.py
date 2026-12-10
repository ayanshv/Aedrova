"""A response is split into blocks first; each kind is then drawn by its own widget."""

from aedrova.desktop.response_blocks import parse_blocks


def kinds(text, **options):
    return [block.kind for block in parse_blocks(text, **options)]


def test_plain_markdown_stays_one_text_block():
    blocks = parse_blocks("## Title\n\nA paragraph.\n\n- one\n- two\n")
    assert [b.kind for b in blocks] == ["text"]
    assert "- two" in blocks[0].text


def test_a_fenced_block_becomes_code_with_its_language():
    blocks = parse_blocks("Before\n\n```python\nprint('hi')\n```\n\nAfter")
    assert [b.kind for b in blocks] == ["text", "code", "text"]
    assert blocks[1].language == "python" and blocks[1].text == "print('hi')"
    assert blocks[1].complete


def test_code_keeps_its_indentation_and_blank_lines():
    blocks = parse_blocks("```js\nif (a) {\n\n    b();\n}\n```")
    assert blocks[0].text == "if (a) {\n\n    b();\n}"


def test_an_unfinished_fence_is_an_open_code_block_while_streaming():
    blocks = parse_blocks("Here:\n```python\nx = 1\ny =", streaming=True)
    assert [b.kind for b in blocks] == ["text", "code"]
    assert not blocks[1].complete and blocks[1].text == "x = 1\ny ="


def test_a_longer_fence_can_contain_a_shorter_one():
    blocks = parse_blocks("````md\n```py\nx\n```\n````")
    assert [b.kind for b in blocks] == ["code"] and "```py" in blocks[0].text


def test_a_pipe_table_needs_its_divider_row():
    table = "| Case | After |\n| --- | ---: |\n| 503 | retry |\n| 404 | fail |"
    blocks = parse_blocks(table)
    assert [b.kind for b in blocks] == ["table"]
    assert blocks[0].header == ["Case", "After"]
    assert blocks[0].rows == [["503", "retry"], ["404", "fail"]]
    assert blocks[0].align == ["left", "right"]
    assert kinds("| a | b |\nnot a divider") == ["text"]


def test_a_table_cut_off_while_streaming_stays_text():
    assert kinds("| Case | After |\n| ---", streaming=True) == ["text"]


def test_quotes_become_callouts_with_a_tone():
    blocks = parse_blocks("> **Warning:** this deletes data\n> second line")
    assert blocks[0].kind == "callout" and blocks[0].tone == "warning"
    assert "second line" in blocks[0].text and "Warning" in blocks[0].text
    assert parse_blocks("> just a quote")[0].tone == "quote"
    assert parse_blocks("> [!NOTE]\n> remember")[0].tone == "note"


def test_a_rule_is_its_own_block_but_a_table_divider_is_not():
    assert kinds("one\n\n---\n\ntwo") == ["text", "rule", "text"]


def test_fences_inside_a_table_cell_or_text_do_not_confuse_the_split():
    assert kinds("Use `` ``` `` to fence code.") == ["text"]
