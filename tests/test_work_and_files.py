"""Design row 4: the Work tab shows builds and their files; the Files tab shows the files."""

from PySide6.QtWidgets import QLineEdit, QPushButton
from test_connected import setup

from aedrova.agents.ledger import RunLedger
from aedrova.desktop.execution import execution_queue

SUMMARY = (3, 48, 7, ("app/hints.py", "app/quiz.py", "tests/test_hints.py"))


def test_the_ledger_keeps_only_file_names_and_counts(tmp_path):
    ledger = RunLedger(tmp_path)
    run, _ = ledger.enqueue("u", "w", "Add hints", {})

    ledger.set_summary(run, SUMMARY)

    assert ledger.rows("u", "w")[0]["summary"] == (
        '[3, 48, 7, ["app/hints.py", "app/quiz.py", "tests/test_hints.py"]]'
    )


def test_a_ledger_from_before_this_update_still_opens(tmp_path):
    ledger = RunLedger(tmp_path)
    with ledger.connect() as db:
        db.execute("ALTER TABLE runs DROP COLUMN summary")
    ledger = RunLedger(tmp_path)

    run, _ = ledger.enqueue("u", "w", "Add hints", {})

    assert ledger.rows("u", "w")[0]["summary"] == ""


def work(qtbot, tmp_path, *builds):
    window, _ = setup(qtbot, tmp_path)
    queue = execution_queue(window)
    queue.timer.stop()
    for task, state, summary in builds:
        run, _ = queue.ledger.enqueue("u", "w", task, {})
        queue.ledger.update(run, state)
        if summary:
            queue.ledger.set_summary(run, summary)
    window.show()
    window._render_pages()
    window.select_tab(2)
    return window, queue


def builds_shown(window):
    page = window.pages.widget(2)
    return [b for b in page.findChildren(QPushButton) if b.property("build") and b.isVisible()]


def test_recent_builds_show_state_and_changed_files(qtbot, tmp_path):
    window, _ = work(qtbot, tmp_path, ("Add two hints\nwith detail", "completed", SUMMARY))

    (row,) = builds_shown(window)

    assert row.title.text() == "Add two hints"
    assert row.status.text() == "Completed"
    assert row.detail.text().startswith("3 files: hints.py, quiz.py, +1 · +48 −7 · ")


def test_a_build_without_files_says_only_what_is_known(qtbot, tmp_path):
    window, _ = work(qtbot, tmp_path, ("Work offline", "failed", None))

    (row,) = builds_shown(window)

    assert row.status.text() == "Stopped with a problem"
    assert row.detail.text()
    assert "file" not in row.detail.text()


def test_only_the_latest_five_builds_and_a_very_long_task_is_cut(qtbot, tmp_path):
    long = "Make the practice screen " + "really " * 40 + "good"
    builds = [(f"Task {n}", "completed", None) for n in range(7)] + [(long, "queued", None)]
    window, _ = work(qtbot, tmp_path, *builds)

    rows = builds_shown(window)

    assert len(rows) == 5
    assert rows[0].title.text().endswith("…") and len(rows[0].title.text()) <= 70
    assert window.pages.widget(2).horizontalScrollBar().maximum() == 0


def test_the_list_follows_a_build_while_the_tab_is_open(qtbot, tmp_path):
    window, queue = work(qtbot, tmp_path)
    assert not builds_shown(window)

    run, _ = queue.ledger.enqueue("u", "w", "New one", {})
    window.pages.widget(2).recent.refresh()

    qtbot.waitUntil(lambda: [r.title.text() for r in builds_shown(window)] == ["New one"])


def test_another_persons_builds_are_never_listed(qtbot, tmp_path):
    window, queue = work(qtbot, tmp_path)
    queue.ledger.enqueue("someone-else", "w", "Private", {})

    window.pages.widget(2).recent.refresh()

    assert not builds_shown(window)


def test_a_build_row_opens_that_build(qtbot, tmp_path, monkeypatch):
    window, queue = work(qtbot, tmp_path, ("Add hints", "completed", None))
    opened = []
    monkeypatch.setattr(queue, "show_history", lambda **kw: opened.append(kw["selected_run"]))

    builds_shown(window)[0].click()

    qtbot.waitUntil(lambda: opened == [queue.ledger.rows("u", "w")[0]["id"]])


def test_the_files_tab_lists_files_with_search_in_place(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    answer = {"messages": []}
    monkeypatch.setattr(
        window.collaboration, "inventory", lambda query, section, channel, done: done(answer)
    )
    window.show()
    window._render_pages()
    window.select_tab(3)
    panel = window.pages.widget(3)

    assert panel.section == "files" and not panel.isWindow()
    assert panel.findChild(QLineEdit).accessibleName() == "Search files"
    qtbot.waitUntil(lambda: "Attach one from the message box" in panel.notice.text())
    assert not panel.results.isVisible()  # no empty box

    answer["messages"] = [
        {
            "author": "Priya",
            "created_at": "2026-11-29T10:00:00",
            "channel": "general",
            "filename": "Lesson plan.pdf",
            "body": "",
        }
    ]
    panel.load()

    first, second = panel.results.item(0).text().splitlines()
    assert panel.results.isVisible() and first == "Lesson plan.pdf"
    assert second == "Priya · #general · 2026-11-29 10:00"


def test_redrawing_the_files_tab_keeps_what_you_typed(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.show()
    window._render_pages()
    window.pages.widget(3).search.setText("plan")

    window._render_pages()

    assert window.pages.widget(3).search.text() == "plan"
