"""The docked review panel: one calm view of each changed file and a single Approve."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt

from aedrova.delivery.files import Change, FileVersion
from aedrova.desktop.review import summary_line
from aedrova.desktop.review_panel import ReviewPanel
from aedrova.desktop.theme import DARK, LIGHT, diff_tints, syntax_colors


def change(path, before, after):
    def version(text):
        if text is None:
            return None
        return FileVersion(text if isinstance(text, bytes) else text.encode())

    return Change(path, version(before), version(after))


def review(*changes):
    return SimpleNamespace(source=Path("/tmp/site"), changes=tuple(changes))


EDIT = change("src/app/routes.py", "def a():\n    return 1\n", "def a():\n    return 2\n")
NEW = change("README.md", None, "# Hi\n")
BINARY = change("logo.png", None, b"\0\1\2")


def panel(qtbot, *changes):
    widget = ReviewPanel()
    qtbot.addWidget(widget)
    widget.set_theme(LIGHT)
    widget.show_review(review(*changes))
    return widget


def blocks(widget):
    block = widget.code.document().firstBlock()
    while block.isValid():
        yield block
        block = block.next()


def backgrounds(widget):
    return {colour.name().lower() for colour in widget.code.tints if colour is not None}


def foregrounds(widget):
    return {
        r.format.foreground().color().name().lower()
        for b in blocks(widget)
        for r in b.layout().formats()
        if r.format.hasProperty(r.format.Property.ForegroundBrush)
    }


def test_header_reads_folder_name_kind_and_counts(qtbot):
    widget = panel(qtbot, EDIT)
    assert "src/app/" in widget.path_label.text()
    assert "routes.py" in widget.path_label.text()
    assert widget.kind_label.text() == "Edited"
    assert "+1" in widget.counts_label.text() and "−1" in widget.counts_label.text()


def test_stepping_moves_through_files_and_stops_at_the_ends(qtbot):
    widget = panel(qtbot, EDIT, NEW, BINARY)
    assert widget.position_label.text() == "1 of 3"
    widget.step(1)
    assert widget.position_label.text() == "2 of 3"
    assert widget.kind_label.text() == "New"
    widget.step(5)
    assert widget.position_label.text() == "3 of 3"
    widget.step(-9)
    assert (widget.index, widget.position_label.text()) == (0, "1 of 3")


def test_the_arrow_buttons_step_and_disable_at_the_ends(qtbot):
    widget = panel(qtbot, EDIT, NEW)
    assert not widget.previous_button.isEnabled() and widget.next_button.isEnabled()
    widget.next_button.click()
    assert widget.index == 1
    assert widget.previous_button.isEnabled() and not widget.next_button.isEnabled()


def test_one_file_hides_the_arrows(qtbot):
    widget = panel(qtbot, EDIT)
    assert widget.previous_button.isHidden() and widget.next_button.isHidden()
    assert widget.position_label.isHidden()


def test_arrow_keys_step_and_escape_closes(qtbot):
    widget = panel(qtbot, EDIT, NEW)
    qtbot.keyClick(widget, Qt.Key.Key_Right)
    assert widget.index == 1
    qtbot.keyClick(widget, Qt.Key.Key_Left)
    assert widget.index == 0
    with qtbot.waitSignal(widget.closed):
        qtbot.keyClick(widget, Qt.Key.Key_Escape)


def test_the_close_button_emits_closed(qtbot):
    widget = panel(qtbot, EDIT)
    with qtbot.waitSignal(widget.closed):
        widget.close_button.click()


def test_added_lines_are_tinted_green_and_removed_red(qtbot):
    widget = panel(qtbot, EDIT)
    tints = diff_tints(LIGHT)
    assert {tints["add_bg"].lower(), tints["remove_bg"].lower()} <= backgrounds(widget)


def test_code_carries_syntax_colours(qtbot):
    widget = panel(qtbot, EDIT)
    assert syntax_colors(LIGHT)["keyword"].lower() in foregrounds(widget)


def test_folded_runs_read_as_one_quiet_line(qtbot):
    before = "".join(f"x{n} = {n}\n" for n in range(20))
    widget = panel(qtbot, change("a.py", before, before.replace("x10 = 10", "x10 = 11")))
    assert "⋯ 7 unchanged lines" in widget.code.toPlainText()


def test_binary_file_shows_the_note_and_keeps_approve(qtbot):
    widget = panel(qtbot, BINARY)
    assert widget.note.isVisibleTo(widget)
    assert widget.note.text().startswith("Binary file:")
    assert widget.approve_button.isEnabled()


def test_a_review_without_changes_cannot_be_approved(qtbot):
    widget = panel(qtbot)
    assert not widget.approve_button.isEnabled()
    assert widget.note.text() == "This build made no changes to your project."


def test_approve_states(qtbot):
    widget = panel(qtbot, EDIT)
    with qtbot.waitSignal(widget.approve_requested):
        widget.approve_button.click()
    widget.set_approving()
    assert widget.approve_button.text() == "Approving…"
    assert not widget.approve_button.isEnabled()
    widget.set_approved("site")
    assert widget.approve_button.text() == "Approved"
    assert not widget.approve_button.isEnabled()
    assert widget.status.text() == "Copied into site"


def test_an_error_shows_in_the_footer_and_approve_stays(qtbot):
    widget = panel(qtbot, EDIT)
    widget.set_approving()
    widget.set_error("Local files changed since this build started: a.py")
    assert widget.status.text() == "Local files changed since this build started: a.py"
    assert widget.approve_button.text() == "Approve"
    assert widget.approve_button.isEnabled()


def test_theme_switch_recolours(qtbot):
    widget = panel(qtbot, EDIT)
    widget.set_theme(DARK)
    assert diff_tints(DARK)["add_bg"].lower() in backgrounds(widget)
    assert diff_tints(LIGHT)["add_bg"].lower() not in backgrounds(widget)


def test_footer_uses_the_build_summary(qtbot):
    widget = panel(qtbot, EDIT, NEW)
    assert widget.summary.text() == summary_line((EDIT, NEW))


def test_a_new_review_starts_at_the_first_file_and_resets_approve(qtbot):
    widget = panel(qtbot, EDIT, NEW)
    widget.step(1)
    widget.set_approved("site")
    widget.show_review(review(NEW, EDIT))
    assert widget.index == 0 and widget.kind_label.text() == "New"
    assert widget.approve_button.text() == "Approve" and widget.approve_button.isEnabled()
    assert widget.status.text() == ""


def test_loading_then_a_load_error_shows_the_message(qtbot):
    widget = panel(qtbot, EDIT)
    widget.show_loading()
    assert widget.note.text() == "Loading changes…"
    assert not widget.approve_button.isEnabled()
    widget.set_error("Could not verify workspace access. Sign in and retry.")
    assert widget.note.text() == "Could not verify workspace access. Sign in and retry."
    assert not widget.approve_button.isEnabled()


def test_rows_are_worked_out_once_per_file(qtbot, monkeypatch):
    from aedrova.desktop import review_panel

    calls = []
    original = review_panel.rows
    monkeypatch.setattr(review_panel, "rows", lambda c: calls.append(c) or original(c))
    widget = panel(qtbot, EDIT, NEW)
    widget.step(1)
    widget.step(-1)
    widget.set_theme(DARK)
    assert len(calls) == 2


def test_a_large_file_switches_theme_quickly(qtbot):
    import time

    big = "".join(f"def f{i}(x):\n    return 'v' + str({i})  # n\n" for i in range(12000))
    widget = panel(qtbot, change("big.py", None, big))
    assert widget.code.extraSelections() == []
    start = time.monotonic()
    widget.set_theme(DARK)
    assert time.monotonic() - start < 3
    assert diff_tints(DARK)["add_bg"].lower() in backgrounds(widget)


@pytest.mark.parametrize("points", [12, 15, 20])  # taller fonts, as Windows draws them
def test_code_lines_breathe(qtbot, points):
    widget = ReviewPanel()
    qtbot.addWidget(widget)
    font = widget.code.font()
    font.setPointSizeF(points)
    widget.code.setFont(font)
    widget.show_review(review(EDIT))
    code = widget.code
    layout, first = code.document().documentLayout(), code.document().firstBlock()
    pitch = layout.blockBoundingRect(first.next()).top() - layout.blockBoundingRect(first).top()
    assert pitch >= 1.5 * code.fontMetrics().height()
    assert code.document().documentMargin() >= 20


def test_tints_fill_the_whole_row_without_gaps(qtbot):
    widget = panel(qtbot, change("a.py", "a = 1\nb = 2\n", "a = 3\nb = 4\n"))
    widget.resize(600, 300)
    widget.show()
    qtbot.waitExposed(widget)
    image = widget.code.viewport().grab().toImage()
    layout = widget.code.document().documentLayout()
    first = layout.blockBoundingRect(widget.code.document().firstBlock())
    last = layout.blockBoundingRect(widget.code.document().lastBlock())
    x = image.width() - 20
    remove, add = (diff_tints(LIGHT)[k].lower() for k in ("remove_bg", "add_bg"))
    column = {
        image.pixelColor(x, y).name() for y in range(int(first.top()) + 1, int(last.bottom()) - 1)
    }
    assert column <= {remove, add}
