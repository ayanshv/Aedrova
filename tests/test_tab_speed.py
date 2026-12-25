"""Files and People open from what is already known, and no request is ever dropped."""

from test_connected import setup

ANSWER = {
    "messages": [
        {
            "author": "Priya",
            "created_at": "2026-11-29T10:00:00",
            "channel": "general",
            "filename": "Lesson plan.pdf",
            "body": "",
        }
    ],
    "people": [{"user_id": "p", "display_name": "Priya", "role": "member"}],
    "channels": [],
}


def ready(qtbot, tmp_path, monkeypatch):
    window, service = setup(qtbot, tmp_path)
    queued, calls = [], []
    service.chat_inventory = lambda *args: calls.append(args) or ANSWER

    def enqueue(key, operation, completed, *, priority=False):
        if any(k == key for k, *_ in queued):
            return None  # as the real queue does with a duplicate
        queued.append((key, operation, completed, priority))
        return True

    monkeypatch.setattr(window.connected, "enqueue", enqueue)
    window.show()
    return window, queued, calls


def run(queued):
    while queued:
        _, operation, completed, _ = queued.pop(0)
        completed(operation())


def test_two_screens_asking_the_same_thing_both_get_an_answer(qtbot, tmp_path, monkeypatch):
    window, queued, calls = ready(qtbot, tmp_path, monkeypatch)
    got = []

    window.collaboration.inventory("", "files", None, lambda data: got.append("first"))
    window.collaboration.inventory("", "files", None, lambda data: got.append("second"))
    run(queued)

    assert got == ["first", "second"] and len(calls) == 1


def test_a_second_visit_shows_at_once_then_refreshes(qtbot, tmp_path, monkeypatch):
    window, queued, calls = ready(qtbot, tmp_path, monkeypatch)
    window.collaboration.inventory("", "files", None, lambda data: None)
    run(queued)

    assert window.collaboration.known_inventory("", "files", None) == ANSWER
    window._render_pages()
    window.select_tab(3)
    panel = window.pages.widget(3)
    qtbot.waitUntil(lambda: panel.results.count() == 1)  # before any server answer
    assert "Lesson plan.pdf" in panel.results.item(0).text()
    assert any(key[2] == "files" or "files" in key for key, *_ in queued)  # and refreshing


def files_shown(qtbot, window, queued):
    window.collaboration.inventory("", "files", None, lambda data: None)
    run(queued)
    window._render_pages()
    window.select_tab(3)
    panel = window.pages.widget(3)
    qtbot.waitUntil(lambda: panel.results.count() == 1)
    return panel


def test_another_request_failing_leaves_the_files_on_screen(qtbot, tmp_path, monkeypatch):
    window, queued, _ = ready(qtbot, tmp_path, monkeypatch)
    panel = files_shown(qtbot, window, queued)

    window.connected.current_action = (("typing", "c"), None, None)
    window.account_dialog.operation_failed.emit()

    assert panel.results.count() == 1
    assert "Could not refresh" not in panel.notice.text()


def test_the_files_request_itself_failing_clears_the_list(qtbot, tmp_path, monkeypatch):
    window, queued, _ = ready(qtbot, tmp_path, monkeypatch)
    panel = files_shown(qtbot, window, queued)

    key = next(key for key, *_ in queued if "files" in key)
    window.connected.current_action = (key, None, None)
    window.account_dialog.operation_failed.emit()

    assert panel.results.count() == 0
    assert "Could not refresh" in panel.notice.text()


def test_opening_a_tab_goes_ahead_of_background_work(qtbot, tmp_path, monkeypatch):
    window, queued, _ = ready(qtbot, tmp_path, monkeypatch)

    window.collaboration.inventory("", "people", "c", lambda data: None)

    assert queued[-1][3] is True


def test_files_and_people_are_fetched_before_they_are_opened(qtbot, tmp_path, monkeypatch):
    window, queued, _ = ready(qtbot, tmp_path, monkeypatch)
    queued.clear()
    window.collaboration.scope_workspace = None

    window.collaboration.sync({"chat": {"workspace_id": "w"}, "channels": [{"id": "c"}]})

    sections = {key[3] for key, *_ in queued if key[0] == "inventory"}
    assert sections == {"files", "people"}
    assert all(priority is False for key, _, _, priority in queued if key[0] == "inventory")


def test_a_failed_request_does_not_block_the_next_one(qtbot, tmp_path, monkeypatch):
    window, queued, _ = ready(qtbot, tmp_path, monkeypatch)
    window.collaboration.inventory("", "files", None, lambda data: None)
    queued.clear()  # it failed: nothing will call back
    window.account_dialog.operation_failed.emit()
    got = []

    window.collaboration.inventory("", "files", None, got.append)
    run(queued)

    assert got == [ANSWER]


def test_losing_a_channel_or_signing_out_forgets_what_was_kept(qtbot, tmp_path, monkeypatch):
    window, queued, _ = ready(qtbot, tmp_path, monkeypatch)
    team = window.collaboration
    team.sync({"chat": {"workspace_id": "w"}, "channels": [{"id": "c"}, {"id": "secret"}]})
    team.inventory("", "files", None, lambda data: None)
    run(queued)
    assert team.known_inventory("", "files", None)

    team.sync({"chat": {"workspace_id": "w"}, "channels": [{"id": "c"}]})  # access removed

    assert team.known_inventory("", "files", None) is None
    run(queued)
    window.account_dialog.session_closed.emit()
    assert team.known_inventory("", "files", None) is None
