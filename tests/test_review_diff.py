"""Diff rows for the review panel: numbered lines, folded context and syntax spans."""

from aedrova.delivery.files import Change, FileVersion
from aedrova.desktop.review_diff import line_spans, rows


def change(path, before, after):
    def version(text):
        if text is None:
            return None
        return FileVersion(text if isinstance(text, bytes) else text.encode())

    return Change(path, version(before), version(after))


def test_an_edit_gives_numbered_add_and_remove_rows():
    result = rows(change("a.txt", "a\nold\nc\n", "a\nnew\nc\n"))
    assert [r.kind for r in result] == ["context", "remove", "add", "context"]
    assert (result[1].old, result[1].new, result[1].text) == (2, None, "old")
    assert (result[2].old, result[2].new, result[2].text) == (None, 2, "new")
    assert (result[0].old, result[0].new) == (1, 1)


def test_long_unchanged_runs_fold_with_three_lines_of_context():
    before = "".join(f"line {n}\n" for n in range(1, 21))
    after = before.replace("line 10\n", "line ten\n")
    result = rows(change("a.txt", before, after))
    kinds = [r.kind for r in result]
    assert kinds == ["fold"] + ["context"] * 3 + ["remove", "add"] + ["context"] * 3 + ["fold"]
    assert result[0].text == "⋯ 6 unchanged lines"
    assert result[-1].text == "⋯ 7 unchanged lines"
    assert result[0].old is None and result[0].new is None


def test_a_run_of_six_or_fewer_is_not_folded():
    before = "".join(f"{n}\n" for n in range(1, 8))
    after = before.replace("7\n", "seven\n")
    kinds = [r.kind for r in rows(change("a.txt", before, after))]
    assert "fold" not in kinds
    assert kinds.count("context") == 6


def test_a_new_file_is_all_add_rows_numbered_from_one():
    result = rows(change("new.txt", None, "x\ny\n"))
    assert [(r.kind, r.new, r.text) for r in result] == [("add", 1, "x"), ("add", 2, "y")]


def test_a_deleted_file_is_all_remove_rows():
    result = rows(change("gone.txt", "x\n", None))
    assert [(r.kind, r.old, r.text) for r in result] == [("remove", 1, "x")]


def test_binary_and_oversized_files_return_the_note():
    assert rows(change("a.bin", None, b"\0\1")).startswith("Binary file:")
    big = b"a" * (1024 * 1024 + 1)
    assert rows(change("big.txt", None, big)).startswith("This file is too large")
    assert rows(change("bad.txt", None, b"\xff\xfe\xfa")).startswith("Binary file:")


def test_python_keywords_strings_and_comments_get_spans():
    spans = line_spans('def f():\n    return "x"  # hi\n', "a.py")
    first = {(s.start, s.length, s.kind) for s in spans[0]}
    assert (0, 3, "keyword") in first
    assert (4, 1, "function") in first
    kinds = {s.kind for s in spans[1]}
    assert {"keyword", "string", "comment"} <= kinds


def test_a_multiline_string_colours_every_line():
    spans = line_spans('x = """one\ntwo\nthree"""\n', "a.py")
    assert all(any(s.kind == "string" for s in line) for line in spans[:3])


def test_rows_carry_spans_from_their_own_side():
    result = rows(change("a.py", "x = 1\n", "x = 'a'\n"))
    removed = next(r for r in result if r.kind == "remove")
    added = next(r for r in result if r.kind == "add")
    assert any(s.kind == "number" for s in removed.spans)
    assert any(s.kind == "string" for s in added.spans)


def test_unknown_extensions_crlf_and_no_final_newline_render_plainly():
    assert line_spans("a\r\nb", "x.unknownext") == [(), ()]
    result = rows(change("x.unknownext", None, "a\r\nb"))
    assert [r.text for r in result] == ["a", "b"]


def test_line_ending_changes_show_as_changed_rows():
    crlf = Change("a.txt", FileVersion(b"a\r\nb\r\n"), FileVersion(b"a\nb\n"))
    kinds = [r.kind for r in rows(crlf)]
    assert kinds.count("add") == 2 and kinds.count("remove") == 2
    assert all("\r" not in r.text for r in rows(crlf))


def test_adding_a_final_newline_shows_as_a_changed_row():
    change = Change("a.txt", FileVersion(b"a\nb"), FileVersion(b"a\nb\n"))
    kinds = [r.kind for r in rows(change)]
    assert kinds == ["context", "remove", "add"]


def test_a_big_file_of_repeated_lines_is_diffed_quickly():
    import time
    from types import SimpleNamespace

    old = "\n".join("}" if i % 3 else "  x" for i in range(2500))
    new = "\n".join("}" if i % 3 else "  y" for i in range(2500))
    change = SimpleNamespace(
        path="a.js",
        before=SimpleNamespace(data=old.encode()),
        after=SimpleNamespace(data=new.encode()),
    )
    started = time.monotonic()
    result = rows(change)

    assert time.monotonic() - started < 3 and any(r.kind == "add" for r in result)
