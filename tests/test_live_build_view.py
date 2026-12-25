"""While a build runs, the Build tab is one flow: words, one steps line, one live line."""

from PySide6.QtWidgets import QLabel
from test_build_on_this import ready
from test_build_run_view import send

from aedrova.desktop.agent_components import UpdateRow


def live(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    page = send(window, qtbot, monkeypatch)
    feed = window.agent_feed
    feed.set_status("Aedrova", "Opening your project folder")
    feed.add_event("Working on branch aedrova/calculator")
    qtbot.wait(30)
    return window, page, feed


def words(feed):
    return [row for row in feed.rows if isinstance(row, UpdateRow)]


def test_progress_is_shown_once(qtbot, tmp_path, monkeypatch):
    window, page, feed = live(qtbot, tmp_path, monkeypatch)
    feed.add_event("Running: ls")
    qtbot.wait(30)
    assert feed.status_row.isHidden()  # no card of generic steps on this page
    assert feed.tail.isVisible() and feed.tail.now.isVisible()
    assert feed.tail.now.text == "Running a command"
    assert "Working" not in feed.run_card.text.text()  # the live line already says it
    window.select_tab(0)  # the chat keeps its own view
    qtbot.wait(30)
    assert not feed.status_row.isHidden() and feed.tail.now.isHidden()


def test_the_live_line_names_the_step(qtbot, tmp_path, monkeypatch):
    _, _, feed = live(qtbot, tmp_path, monkeypatch)
    assert feed.tail.now.text == "Making changes"  # no branch name to read past
    feed.add_event("Running: ls")
    feed.add_event("$ ls\n\nExit code: 0")
    assert feed.tail.now.text == "Making changes"


def test_words_stay_where_they_were_typed(qtbot, tmp_path, monkeypatch):
    _, _, feed = live(qtbot, tmp_path, monkeypatch)
    before = len(words(feed))
    feed.live_item("message", "m1", "I’m writing the **maths")
    row = words(feed)[-1]
    assert len(words(feed)) == before + 1
    assert "**" not in row.label.text()
    feed.live_item("message", "m1", "I’m writing the **maths** first.")
    assert words(feed)[-1] is row and "**" not in row.label.text()
    assert feed.layout.indexOf(row) < feed.layout.indexOf(feed.tail)
    feed.live_item("end", "m1", "")
    feed.add_narration("I’m writing the **maths** first.")
    assert words(feed)[-1] is row and len(words(feed)) == before + 1  # not said twice
    feed.live_item("message", "m2", "Now the window.")
    assert words(feed)[-1] is not row and len(words(feed)) == before + 2


def test_the_report_being_typed_is_not_repeated_under_the_answer(qtbot, tmp_path, monkeypatch):
    window, page, feed = live(qtbot, tmp_path, monkeypatch)
    feed.live_item("message", "m9", "The calculator is ready.")
    feed.live_item("end", "m9", "")
    feed.finish_with_result("The calculator is ready.")
    assert "The calculator is ready." not in getattr(feed, "retired_updates", [])
    assert not words(feed)


def test_planning_streams_the_outcome_not_the_whole_plan():
    from aedrova.agents import new_project

    seen = []
    full = "A calculator in Python [message:12].\n\n1. Write the engine\n2. Write the window"

    class Runner:
        def answer(self, *args, emit, **options):
            for end in range(5, len(full) + 5, 5):
                emit(full[:end])
            return full

    assert new_project.plan(Runner(), "codex", None, "x", seen.append) == full
    said = [text for kind, _, text in seen if kind == "message"]
    assert said[-1].strip() == "A calculator in Python."
    assert not any("engine" in text or "[" in text for text in said)


def test_nothing_is_left_as_a_plain_label(qtbot, tmp_path, monkeypatch):
    _, _, feed = live(qtbot, tmp_path, monkeypatch)
    feed.live_item("message", "m1", "Hello there")
    assert not [x for x in feed.status_row.findChildren(QLabel) if x.text() == "Hello there"]
