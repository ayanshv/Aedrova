"""A build started from the Build tab is watched and steered on the Build tab."""

from test_build_on_this import ready


def working(window, monkeypatch, sent=None):
    def start(text, composer=None, pinned=()):
        if sent is not None:
            sent.append(text)
        window.agent_feed.add_narration("Reading the channel first.")
        window.messages.set_agent_visible(True)
        composer and composer.clear()
        return True

    monkeypatch.setattr(window, "start_agent_request", start)


def send(window, qtbot, monkeypatch, text="add a signup form"):
    working(window, monkeypatch)
    window.show()
    window.set_mode("build")
    window.build_page.submit(text)
    qtbot.wait(30)
    return window.build_page


def test_sending_from_build_shows_the_agent_working_there(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    page = send(window, qtbot, monkeypatch)
    feed = window.agent_feed
    assert page.isAncestorOf(feed) and feed.isVisible() and feed.height() > 20
    assert page.prompt.text() == "add a signup form"
    assert page.home.isHidden() and not page.run_area.isHidden()
    assert window.pages.currentWidget() is page


def test_the_run_moves_back_to_the_chat_and_returns(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    page = send(window, qtbot, monkeypatch)
    window.select_tab(0)  # as a click on a channel does
    qtbot.wait(30)
    assert window.messages.isAncestorOf(window.agent_feed)
    window.set_mode("build")
    qtbot.wait(30)
    assert page.isAncestorOf(window.agent_feed)
    window.set_mode("collaborate")
    qtbot.wait(30)
    assert window.messages.isAncestorOf(window.agent_feed)


def test_new_build_returns_to_the_prompt_and_the_run_can_be_reopened(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    page = send(window, qtbot, monkeypatch)
    page.new_build.click()
    assert not page.home.isHidden() and page.run_area.isHidden()
    assert not page.current.isHidden()
    page.current.click()
    assert page.home.isHidden() and page.isAncestorOf(window.agent_feed)


def test_the_finished_answer_stays_on_the_build_page(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    page = send(window, qtbot, monkeypatch)
    window.finish_conversation_response(
        window.workspace_id, window.channel_id, None, "Added the form.", "Aedrova", None
    )
    assert page.result.text() == "Added the form." and not page.result.isHidden()


def test_a_refused_request_keeps_the_draft_and_the_prompt_page(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    notes = []
    monkeypatch.setattr(window, "notify", notes.append)
    monkeypatch.setattr(window, "start_agent_request", lambda *a, **k: False)
    window.set_mode("build")
    page = window.build_page
    page.composer.editor.setPlainText("one more")
    page.submit("one more")
    assert page.run_area.isHidden() and page.composer.editor.toPlainText() == "one more"
    assert not any("demo mode" in n for n in notes)


def test_a_long_prompt_is_not_clipped(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    page = send(window, qtbot, monkeypatch, "add a signup form that remembers the plan " * 4)
    prompt = page.prompt
    assert prompt.height() >= prompt.heightForWidth(prompt.width()) > 30


def test_the_build_page_shows_the_run_without_mascot_or_ornament(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.agent_components import StepIcon
    from aedrova.desktop.ai_teammates import Character

    window = ready(qtbot, tmp_path)
    feed = window.agent_feed
    from aedrova.desktop.dots import shelf_rows

    look = {"color": "blue", "shape": "round", "face": "happy", "accessory": "none"}
    bud = shelf_rows([{"id": "b", "name": "Bud", "workspace_id": "w", **look}])[0]
    feed.character_config = bud["config"]
    feed.set_status("Bud", "Working on it")
    feed.add_event("Running: pytest -q")
    card = feed.add_approval("Bash", {"command": "npm install zod"})
    page = send(window, qtbot, monkeypatch)
    qtbot.wait(50)
    assert not any(a.isVisible() for a in feed.findChildren(Character))
    assert feed.tail.dots.isHidden() and feed.tail.spot.isVisible()  # one spot, at the foot
    checklist = feed.status_row.checklist
    assert checklist.spot is None or checklist.spot.isHidden()
    assert all(icon.quiet for icon in checklist.findChildren(StepIcon))
    assert card.layout().contentsMargins().left() == 0  # one column, nothing indented
    assert feed.run_card.layout().contentsMargins().left() == 0
    window.select_tab(0)  # the chat keeps the Bud
    qtbot.wait(50)
    assert any(a.isVisible() for a in feed.findChildren(Character))
    assert not feed.tail.dots.isHidden() and feed.tail.spot.isHidden()
    assert page.isHidden()
