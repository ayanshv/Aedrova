"""Google Docs, Slides and Sheets files as preview cards in the chat (mockup v3)."""

import threading

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QVBoxLayout, QWidget

from aedrova.desktop.google_cards import GoogleFileCard
from aedrova.desktop.theme import DARK, LIGHT, palette, stylesheet


def png():
    image = QImage(160, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("#FFFFFF"))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


class Loader:
    """Stands in for TaskClient.preview_image; records each call and the thread it ran on."""

    def __init__(self, result=b"image"):
        self.result = png() if result == b"image" else result
        self.calls, self.threads = [], []

    def __call__(self, file_id, slide):
        self.calls.append((file_id, slide))
        self.threads.append(threading.current_thread())
        return self.result


@pytest.fixture
def host(qtbot):
    """A themed window holding a card, the way the chat holds one."""
    app = QApplication.instance()
    before = app.palette()
    windows = []  # kept alive for the test

    def make(card, *, theme=LIGHT, loader=None, approval=False):
        app.setPalette(palette(theme))
        window = QWidget()
        windows.append(window)
        window.setStyleSheet(stylesheet(theme))
        layout = QVBoxLayout(window)
        widget = GoogleFileCard(card, load=loader or Loader(), bud_name="Mira", approval=approval)
        layout.addWidget(widget)
        qtbot.addWidget(window)
        window.resize(460, 600)
        window.show()
        return widget

    yield make
    app.setPalette(before)


DOC = {
    "app": "docs",
    "file_id": "doc1",
    "title": "Pricing notes",
    "url": "https://docs.google.com/document/d/doc1/edit",
    "meta": "Google Docs",
}
EXCERPT = [
    {"text": "Each team gets $5 of AI use per month.", "mark": "same"},
    {"text": "Teams that bring their own key have no limit.", "mark": "added"},
    {"text": "Limits reset on the first of each month.", "mark": "removed"},
    {"text": "[image]", "mark": "removed"},
]
DECK = {
    "app": "slides",
    "file_id": "deck1",
    "title": "Shared workspaces, Q1",
    "url": "https://docs.google.com/presentation/d/deck1/edit",
}
SHEET = {
    "app": "sheets",
    "file_id": "sheet1",
    "title": "Budget",
    "url": "https://docs.google.com/spreadsheets/d/sheet1/edit",
    "meta": "Google Sheets",
}


def lines(widget):
    return [w for w in widget.findChildren(QLabel) if w.objectName() == "GoogleCardLine"]


def visible_button(widget, text):
    found = [b for b in widget.findChildren(QPushButton) if b.text() == text and b.isVisible()]
    assert len(found) == 1, text
    return found[0]


def test_new_doc_shows_its_first_page_from_the_loader(qtbot, host):
    loader = Loader()
    widget = host({**DOC, "kind": "new"}, loader=loader)
    qtbot.waitUntil(lambda: loader.calls == [("doc1", None)])
    assert loader.threads[0] is not threading.main_thread()
    qtbot.waitUntil(lambda: widget.picture.has_image())
    assert widget.well.isVisible() and widget.well.height() == 190
    assert lines(widget) == []
    assert visible_button(widget, "Open")
    assert widget.accessibleName() == "Google Docs file Pricing notes"


def test_proposed_doc_draws_the_change_with_marks_and_loads_nothing(qtbot, host):
    loader = Loader()
    widget = host({**DOC, "kind": "proposed", "heading": "Beta limits", "excerpt": EXCERPT},
                  loader=loader, approval=True)  # fmt: skip
    marks = [(w.text(), w.property("mark")) for w in lines(widget)]
    assert marks == [(e["text"], e["mark"]) for e in EXCERPT]
    headings = [w.text() for w in widget.findChildren(QLabel)
                if w.objectName() == "GoogleCardPaperHeading"]  # fmt: skip
    assert headings == ["Beta limits"]
    assert widget.well.height() == 190
    qtbot.wait(50)
    assert loader.calls == []


def test_edited_doc_draws_its_excerpt_and_without_one_shows_the_page(qtbot, host):
    drawn = Loader()
    widget = host({**DOC, "kind": "edited", "heading": None, "excerpt": EXCERPT}, loader=drawn)
    assert len(lines(widget)) == 4
    page = Loader()
    host({**DOC, "kind": "edited"}, loader=page)
    qtbot.waitUntil(lambda: page.calls == [("doc1", None)])
    assert drawn.calls == []


def test_new_deck_shows_the_title_slide_and_a_present_action(qtbot, host):
    loader = Loader()
    widget = host({**DECK, "kind": "new", "meta": "6 slides", "slides": 6}, loader=loader)
    qtbot.waitUntil(lambda: loader.calls == [("deck1", 1)])
    assert visible_button(widget, "Present")
    assert [m.isChecked() for m in widget.markers] == [True] + [False] * 5
    assert not widget.tag.isVisible()
    assert widget.accessibleName() == "Google Slides file Shared workspaces, Q1"


def test_edited_deck_shows_the_first_changed_slide_tagged_with_dots_on_changes(qtbot, host):
    loader = Loader()
    card = {**DECK, "kind": "edited", "meta": "Slides 3 and 5 changed", "slides": 6,
            "changed": [3, 5]}  # fmt: skip
    widget = host(card, loader=loader)
    qtbot.waitUntil(lambda: loader.calls == [("deck1", 3)])
    assert visible_button(widget, "Open")
    assert [m.number for m in widget.markers if m.changed] == [3, 5]
    assert [m.number for m in widget.markers if m.isChecked()] == [3]
    assert widget.tag.isVisible() and widget.tag.text() == "Changed"
    assert widget.markers[4].accessibleName() == "Slide 5, changed"


def test_proposed_deck_draws_the_slide_and_a_marker_loads_another(qtbot, host):
    loader = Loader()
    slide = {"title": "What ships", "bullets": [
        {"text": "What we ship", "mark": "removed"},
        {"text": "What ships", "mark": "added"},
        {"text": "Shared projects", "mark": "same"},
        {"text": "[table] Plan", "mark": "removed"},
    ]}  # fmt: skip
    card = {**DECK, "kind": "proposed", "meta": "Slide 3 changed", "slides": 6,
            "changed": [3], "slide": slide}  # fmt: skip
    widget = host(card, loader=loader, approval=True)
    assert [(w.text(), w.property("mark")) for w in lines(widget)] == [
        (b["text"], b["mark"]) for b in slide["bullets"]
    ]
    titles = [w.text() for w in widget.findChildren(QLabel)
              if w.objectName() == "GoogleCardSlideTitle"]  # fmt: skip
    assert titles == ["What ships"]
    assert widget.tag.isVisible()
    qtbot.wait(50)
    assert loader.calls == []
    widget.markers[0].click()
    qtbot.waitUntil(lambda: loader.calls == [("deck1", 1)])
    assert [m.number for m in widget.markers if m.isChecked()] == [1]


def test_sheet_result_is_the_file_row_alone(qtbot, host):
    loader = Loader()
    widget = host({**SHEET, "kind": "edited"}, loader=loader)
    assert widget.well is None
    assert visible_button(widget, "Open")
    assert widget.accessibleName() == "Google Sheets file Budget"
    qtbot.wait(50)
    assert loader.calls == []


def test_sheet_approval_lists_each_cell_before_and_after(qtbot, host):
    cells = [{"cell": "B2", "old": "4", "new": "5"}, {"cell": "A9", "old": None, "new": "Total"}]
    widget = host({**SHEET, "kind": "proposed", "cells": cells}, approval=True)
    grid = [w.text() for w in widget.findChildren(QLabel) if w.objectName() == "GoogleCardCell"]
    assert grid == ["Cell", "Before", "After", "B2", "4", "5", "A9", "", "Total"]
    texts = [w.text() for w in widget.findChildren(QLabel) if w.isVisible()]
    assert "Edit “Budget”?" in texts
    assert "You picked this sheet, so Mira asks before changing it." in texts


@pytest.mark.parametrize(
    ("theme", "added", "removed"),
    [(LIGHT, "#188038", "#d93025"), (DARK, "#81c995", "#f28b82")],
    ids=["light", "dark"],
)
def test_marks_take_google_suggestion_colors_in_both_themes(host, theme, added, removed):
    widget = host({**DOC, "kind": "proposed", "heading": "Beta limits", "excerpt": EXCERPT},
                  theme=theme, approval=True)  # fmt: skip
    by_mark = {}
    for line in lines(widget):
        line.ensurePolished()
        by_mark.setdefault(line.property("mark"), line)
    ink = QPalette.ColorRole.WindowText
    assert by_mark["added"].palette().color(ink).name() == added
    assert by_mark["added"].font().underline() and not by_mark["added"].font().strikeOut()
    assert by_mark["removed"].palette().color(ink).name() == removed
    assert by_mark["removed"].font().strikeOut()
    assert not by_mark["same"].font().strikeOut() and not by_mark["same"].font().underline()


def test_a_failed_image_hides_the_well_and_keeps_the_file_row_size(qtbot, host):
    loader = Loader(result=None)
    widget = host({**DOC, "kind": "new"}, loader=loader)
    row = widget.row.size()
    assert widget.well.isVisible()  # shown at its final size while loading
    qtbot.waitUntil(lambda: not widget.well.isVisible())
    qtbot.wait(20)
    assert widget.row.size() == row
    assert visible_button(widget, "Open")


def test_allow_edit_decides_and_settles_to_one_line(qtbot, host):
    widget = host({**DOC, "kind": "proposed", "heading": "Beta limits", "excerpt": EXCERPT},
                  approval=True)  # fmt: skip
    assert widget.accessibleName() == "Approval needed: Edit Pricing notes"
    assert visible_button(widget, "Not now")
    with qtbot.waitSignal(widget.decided) as signal:
        visible_button(widget, "Allow edit").click()
    assert signal.args == [True]
    # The card waits for the answer to be accepted: still whole, buttons held.
    assert not widget.settled and widget.row.isVisible()
    assert not widget.allow.isEnabled() and not widget.not_now.isEnabled()
    widget.settle(True)
    assert widget.settled_text.text() == "You allowed the edit to Pricing notes."
    assert widget.settled_text.isVisible()
    assert not widget.well.isVisible() and not widget.row.isVisible()
    assert [b for b in widget.findChildren(QPushButton) if b.isVisible()] == []


def test_not_now_decides_no_and_says_so(qtbot, host):
    widget = host({**DECK, "kind": "proposed", "slides": 2, "changed": [2],
                   "slide": {"title": "Next", "bullets": []}}, approval=True)  # fmt: skip
    with qtbot.waitSignal(widget.decided) as signal:
        visible_button(widget, "Not now").click()
    assert signal.args == [False]
    widget.settle(False)
    assert widget.settled_text.text() == "You didn’t allow the edit to Shared workspaces, Q1."
    # Only the first decision counts.
    widget.settle(True)
    assert widget.settled_text.text() == "You didn’t allow the edit to Shared workspaces, Q1."


def test_one_decision_until_reopened(qtbot, host):
    widget = host({**DOC, "kind": "proposed", "heading": "Beta limits", "excerpt": EXCERPT},
                  approval=True)  # fmt: skip
    answers = []
    widget.decided.connect(answers.append)
    widget.allow.click()
    widget.allow.click()
    widget.not_now.click()
    assert answers == [True]
    widget.reopen()  # the answer didn't go through
    assert widget.allow.isEnabled() and widget.not_now.isEnabled()
    assert widget.row.isVisible() and widget.foot.isVisible()
    widget.not_now.click()
    assert answers == [True, False]
    widget.settle(False)
    widget.reopen()  # a settled card stays settled
    assert widget.settled and not widget.foot.isVisible()


def test_approval_line_names_the_kind_of_file(host):
    widget = host({**DECK, "kind": "proposed", "slides": 2, "changed": [2],
                   "slide": {"title": "Next", "bullets": []}}, approval=True)  # fmt: skip
    texts = [w.text() for w in widget.findChildren(QLabel) if w.isVisible()]
    assert "You picked this deck, so Mira asks before changing it." in texts
    assert "Edit “Shared workspaces, Q1”?" in texts


def test_tab_reaches_the_action_and_both_buttons(host):
    widget = host({**DOC, "kind": "proposed", "heading": "Beta limits", "excerpt": EXCERPT},
                  approval=True)  # fmt: skip
    chain, current = [], widget.nextInFocusChain()
    while current is not widget and len(chain) < 200:
        if current.isVisible() and current.focusPolicy() & Qt.FocusPolicy.TabFocus:
            chain.append(current)
        current = current.nextInFocusChain()
    names = [w.text() for w in chain if isinstance(w, QPushButton)]
    assert names == ["Open", "Not now", "Allow edit"]


def test_open_asks_for_googles_link(qtbot, host):
    widget = host({**SHEET, "kind": "new"})
    with qtbot.waitSignal(widget.open_requested) as signal:
        visible_button(widget, "Open").click()
    assert signal.args == [SHEET["url"]]


def test_document_text_is_never_rich_text(host):
    title = "<b>Plan</b> & <img src=x>"
    excerpt = [{"text": "<img src=x> line", "mark": "added"}]
    widget = host({**DOC, "title": title, "kind": "edited", "heading": "<h1>H</h1>",
                   "excerpt": excerpt})  # fmt: skip
    for label in widget.findChildren(QLabel):
        if label.text():
            assert label.textFormat() == Qt.TextFormat.PlainText, label.objectName()
    assert widget.title.full == title
    assert "<b>" not in widget.title.toolTip() and "<img" not in widget.title.toolTip()
    assert "&lt;b&gt;Plan&lt;/b&gt;" in widget.title.toolTip()


def test_unavailable_file_shows_the_row_alone_and_loads_nothing(qtbot, host):
    loader = Loader()
    widget = host({**DOC, "kind": "new", "unavailable": True}, loader=loader)
    assert not widget.well.isVisible()
    metas = [w.text() for w in widget.findChildren(QLabel) if w.objectName() == "GoogleCardMeta"]
    assert metas == ["No longer available"]
    assert [b for b in widget.findChildren(QPushButton) if b.isVisible()] == []
    qtbot.wait(50)
    assert loader.calls == []


def test_long_titles_elide_with_the_full_title_kept(host):
    widget = host({**DOC, "kind": "edited", "title": "A very long title " * 12})
    assert widget.title.text().endswith("…")
    assert ("A very long title " * 12).strip() in widget.title.toolTip()


def test_a_long_change_scrolls_inside_the_card_with_a_fade_until_the_end(qtbot, host):
    excerpt = [{"text": f"Line {n} of the change", "mark": "added"} for n in range(40)]
    widget = host({**DOC, "kind": "proposed", "heading": "All", "excerpt": excerpt},
                  approval=True)  # fmt: skip
    sheet = widget.drawn
    qtbot.waitUntil(lambda: sheet.verticalScrollBar().maximum() > 0)
    assert widget.well.height() == 190
    assert sheet.fade.isVisible()
    assert sheet.focusPolicy() & Qt.FocusPolicy.TabFocus  # keyboard can scroll the change
    sheet.verticalScrollBar().setValue(sheet.verticalScrollBar().maximum())
    assert not sheet.fade.isVisible()


def test_a_slide_that_fails_to_load_keeps_the_one_on_screen(qtbot, host):
    class Once(Loader):
        def __call__(self, file_id, slide):
            super().__call__(file_id, slide)
            return self.result if slide == 3 else None

    loader = Once()
    card = {**DECK, "kind": "edited", "slides": 6, "changed": [3]}
    widget = host(card, loader=loader)
    qtbot.waitUntil(lambda: widget.picture.has_image())
    widget.markers[0].click()
    qtbot.waitUntil(lambda: loader.calls == [("deck1", 3), ("deck1", 1)])
    qtbot.waitUntil(lambda: [m.number for m in widget.markers if m.isChecked()] == [3])
    assert widget.well.isVisible()


def test_a_failed_image_tells_the_holder_the_height_changed(qtbot, host):
    widget = host({**DOC, "kind": "new"}, loader=Loader(result=None))
    with qtbot.waitSignal(widget.changed, timeout=2000):
        qtbot.waitUntil(lambda: not widget.well.isVisible())


def test_settling_tells_the_holder_the_height_changed(qtbot, host):
    widget = host({**DOC, "kind": "proposed", "excerpt": EXCERPT}, approval=True)
    qtbot.wait(20)
    with qtbot.waitSignal(widget.changed, timeout=2000):
        widget.settle(True)


def test_marking_unavailable_tells_the_holder_the_height_changed(qtbot, host):
    widget = host({**DOC, "kind": "edited", "excerpt": EXCERPT})
    qtbot.wait(20)
    with qtbot.waitSignal(widget.changed, timeout=2000):
        widget.mark_unavailable()
