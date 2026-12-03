"""The review screen speaks in project terms and keeps technical detail out of the way."""

from pathlib import Path

from aedrova.delivery.files import Change, FileVersion
from aedrova.desktop.review import ADDED, REMOVED, ConfirmDialog, code_rows, summary_line


def change(path, before, after):
    return Change(
        path,
        None if before is None else FileVersion(before.encode()),
        None if after is None else FileVersion(after.encode()),
    )


def test_summary_is_in_plain_words():
    rows = [change("index.html", None, "a\nb\n"), change("app.js", "x\n", "y\n")]
    assert summary_line(rows) == "1 file added · 1 file edited · +3 lines · −1 line"


def test_a_new_file_reads_as_numbered_code_without_diff_markers():
    assert code_rows(change("index.html", None, "<h1>\n</h1>\n")) == [
        ("   1  <h1>", None),
        ("   2  </h1>", None),
    ]


def test_an_edit_marks_added_and_removed_lines_and_drops_the_headers():
    rows = code_rows(change("a.txt", "keep\nold\n", "keep\nnew\n"))
    assert rows == [("  keep", None), ("− old", REMOVED), ("+ new", ADDED)]


def test_the_confirmation_defaults_to_cancel(qtbot):
    dialog = ConfirmDialog(None, "Apply to site?", "1 file will change.", "Kept.", "Apply changes")
    qtbot.addWidget(dialog)
    assert dialog.cancel.isDefault() and not dialog.confirm.isDefault()
    assert "QMessageBox" not in Path("src/aedrova/desktop/review.py").read_text()
