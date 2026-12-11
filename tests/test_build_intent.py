"""The agent decides whether a mention is a build; a build starts in the person's project."""

import pytest
from test_connected import setup, snapshot

from aedrova.agents import decision
from aedrova.agents.runtime import LocalRunner
from aedrova.desktop.projects import binding, ensure_project, project_slug, save_binding


def test_only_the_bare_marker_counts_as_a_decision_to_build():
    for reply in ("AEDROVA_BUILD", "`AEDROVA_BUILD`", "**AEDROVA_BUILD**.\n", "aedrova_build"):
        assert decision.chose_to_build(reply)
    for reply in ("", "Here is how AEDROVA_BUILD works.", "AEDROVA_BUILD then more text"):
        assert not decision.chose_to_build(reply)
    assert decision.may_be_marker("AEDRO") and decision.may_be_marker("`AEDROVA_BUILD")
    assert not decision.may_be_marker("Sure, here is the answer")


def decided(window, qtbot, monkeypatch, reply):
    """Send a mention through the real reply job, with the model's answer given."""
    prompts, started, shown = [], [], []
    service = window.account_dialog.service

    def inventory(_workspace, *_):
        return snapshot()

    service.context_snapshot = inventory
    service.fork_for_context = lambda: service
    service.close_context = lambda: None
    service.conversation_snapshot = inventory
    monkeypatch.setattr("aedrova.desktop.dot_analysis.application_ai_origin", lambda: "")

    def answer(self, provider, project, prompt, *, emit=None, **kwargs):
        prompts.append(prompt)
        if emit:
            for end in range(1, len(reply) + 1):
                emit(reply[:end])
        return reply

    monkeypatch.setattr(LocalRunner, "answer", answer)
    monkeypatch.setattr(
        "aedrova.desktop.builds.start_background_build",
        lambda win, request, **options: started.append(request) or True,
    )
    monkeypatch.setattr("aedrova.desktop.projects.projects_root", lambda: window.made)
    monkeypatch.setattr(window.agent_feed, "set_reply", shown.append)
    return prompts, started, shown


def test_the_agent_can_start_a_build_for_any_wording(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.made = tmp_path / "made"
    prompts, started, shown = decided(window, qtbot, monkeypatch, decision.BUILD)
    request = "got an idea: flashcards for kids learning fractions, get going"

    assert window.start_agent_request("@Aedrova " + request)
    qtbot.waitUntil(lambda: bool(started), timeout=10000)

    assert started == [request] and len(prompts) == 1
    assert decision.INSTRUCTIONS in prompts[0] and request in prompts[0]
    assert not shown  # the marker is never put in the chat
    assert binding(window)["folder"].startswith(str(tmp_path / "made"))
    assert window.dot_query is None


def test_an_answer_from_the_agent_stays_an_answer(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.made = tmp_path / "made"
    text = "A calculator like that could ask a guiding question first."
    _, started, shown = decided(window, qtbot, monkeypatch, text)
    finished = []
    monkeypatch.setattr(
        window, "finish_conversation_response", lambda *a, **k: finished.append(a[3])
    )

    assert window.start_agent_request("@Aedrova build me an opinion: is this a good idea?")
    qtbot.waitUntil(lambda: bool(finished), timeout=10000)

    assert finished == [text] and not started and not binding(window).get("folder")
    assert shown and shown[-1] == text


def test_standalone_calculator_request_enters_build_without_a_chat_reply(
    qtbot, tmp_path, monkeypatch
):
    window, _ = setup(qtbot, tmp_path)
    window.made = tmp_path / "made"
    prompts, started, shown = decided(window, qtbot, monkeypatch, "")
    existing = tmp_path / "existing"
    existing.mkdir()
    save_binding(window, {"folder": str(existing)})

    assert window.start_agent_request("@Aedrova build me a calculator")

    assert started == ["build me a calculator"]
    assert not prompts and not shown
    assert binding(window)["folder"] != str(existing)


def test_project_names_come_from_the_request():
    assert project_slug("Can you build a python only calculator locally?") == "python-calculator"
    assert project_slug("!!!") == "new-project"


def test_first_build_gets_a_fresh_project_and_never_replaces_an_existing_one(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    root = tmp_path / "projects"
    first = ensure_project(window, "build a python calculator", root)
    assert first == root / "python-calculator" and first.is_dir() and not any(first.iterdir())
    saved = binding(window)
    assert saved["folder"] == str(first) and saved["background_build"] is True
    assert ensure_project(window, "build another thing", root) is None  # already connected
    assert binding(window)["folder"] == str(first)
    save_binding(window, {})
    second = ensure_project(window, "build a python calculator", root)
    assert second == root / "python-calculator-2"


@pytest.mark.usefixtures("agent_decides_to_build")
def test_asking_for_a_calculator_without_a_project_starts_a_build(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    monkeypatch.setattr("aedrova.desktop.projects.projects_root", lambda: tmp_path / "made")
    started = []
    monkeypatch.setattr(
        "aedrova.desktop.builds.start_background_build",
        lambda win, request, **options: started.append(request) or True,
    )
    window.send_message("@Aedrova can you build a python only calculator locally?")
    assert len(started) == 1 and "calculator" in started[0]
    folder = binding(window)["folder"]
    assert folder.startswith(str(tmp_path / "made")) and binding(window)["background_build"]
    assert "new project folder" in window.notice.text()


def test_a_plain_question_to_the_agent_is_still_answered_not_built(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    started, analysed = [], []
    monkeypatch.setattr(
        "aedrova.desktop.builds.start_background_build",
        lambda *a, **k: started.append(a) or True,
    )
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.start_analysis",
        lambda win, request, **k: analysed.append(request) or True,
    )
    window.send_message("@Aedrova what did we decide about the launch?")
    assert not started and len(analysed) == 1
    assert not binding(window).get("folder")


def test_an_explicit_manual_workflow_choice_is_never_overridden(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    save_binding(window, {"provider": "codex", "background_build": False})
    folder = ensure_project(window, "build a page", tmp_path / "projects")
    assert folder and binding(window)["folder"] == str(folder)
    assert binding(window)["background_build"] is False


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            'create a project folder in my documents folder called "Soysee" and add a page',
            ("Soysee", "documents"),
        ),
        ("make a folder named Notes on my desktop", ("Notes", "desktop")),
        ("create a project folder called Soy See, then build a UI", ("Soy See", "documents")),
        ("create a folder called Work in my home folder", ("Work", "home")),
        ("build me a calculator", None),
        ("what is a folder called", None),
        ("create a folder called ../escape", None),
    ],
)
def test_a_named_project_folder_is_understood(text, expected):
    from aedrova.agents.intent import requested_project

    assert requested_project(text) == expected


def test_named_project_is_created_in_documents_and_connected(qtbot, tmp_path):
    from aedrova.desktop.projects import use_named_project

    window, _ = setup(qtbot, tmp_path)
    (tmp_path / "Documents").mkdir()
    save_binding(window, {"folder": str(tmp_path / "old-project"), "provider": "codex"})
    folder = use_named_project(window, "Soysee", "documents", home=tmp_path)
    assert folder == tmp_path / "Documents" / "Soysee" and folder.is_dir()
    assert binding(window)["folder"] == str(folder)
    assert use_named_project(window, "Soysee", "documents", home=tmp_path) == folder  # reuse


@pytest.mark.usefixtures("agent_decides_to_build")
def test_asking_for_a_named_project_moves_the_build_there(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    (tmp_path / "Documents").mkdir()
    monkeypatch.setattr("pathlib.Path.home", classmethod(lambda cls: tmp_path))
    save_binding(window, {"folder": str(tmp_path / "other"), "provider": "codex"})
    started = []
    monkeypatch.setattr(
        "aedrova.desktop.builds.start_background_build",
        lambda win, request, **options: started.append(request) or True,
    )
    window.send_message(
        '@Aedrova create a project folder in my documents folder called "Soysee" '
        "and create the basic MVP UI"
    )
    assert binding(window)["folder"] == str(tmp_path / "Documents" / "Soysee")
    assert (tmp_path / "Documents" / "Soysee").is_dir() and len(started) == 1


def test_what_is_left_after_the_folder_clause_decides_between_direct_and_build():
    from aedrova.agents.intent import (
        only_makes_a_folder,
        wants_folder_opened,
        without_folder_request,
    )

    assert only_makes_a_folder("create a folder called Test Calc in my Documents folder.")
    assert only_makes_a_folder("create a folder called Notes on my desktop and open it in finder")
    assert wants_folder_opened("create a folder called Notes and open it in finder")
    mixed = (
        'ok, now create a project folder in my documents folder called "Soysee" '
        "and create the basic MVP UI. Then open locally on my computer."
    )
    assert not only_makes_a_folder(mixed)
    assert without_folder_request(mixed).startswith("create the basic MVP UI")
    assert not only_makes_a_folder("create a folder called X and tell me a joke")


def test_a_folder_only_request_is_answered_directly_with_no_build(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    (tmp_path / "Documents").mkdir()
    monkeypatch.setattr("pathlib.Path.home", classmethod(lambda cls: tmp_path))
    started, answers = [], []
    monkeypatch.setattr(
        "aedrova.desktop.builds.start_background_build",
        lambda *a, **k: started.append(a) or True,
    )
    monkeypatch.setattr(
        "aedrova.desktop.builds.open_build", lambda *a, **k: started.append(a) or True
    )
    window.connected.complete_agent_reply = lambda *args, **kw: answers.append(args[2])
    window.send_message("@Aedrova create a folder called Test Calc in my Documents folder.")
    qtbot.waitUntil(lambda: bool(answers), timeout=2000)
    assert not started
    assert (tmp_path / "Documents" / "Test Calc").is_dir()
    assert "Test Calc" in answers[0] and str(tmp_path / "Documents" / "Test Calc") in answers[0]
    assert binding(window)["folder"] == str(tmp_path / "Documents" / "Test Calc")


@pytest.mark.usefixtures("agent_decides_to_build")
def test_a_mixed_request_tells_the_builder_the_folder_already_exists(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    (tmp_path / "Documents").mkdir()
    monkeypatch.setattr("pathlib.Path.home", classmethod(lambda cls: tmp_path))
    started = []
    monkeypatch.setattr(
        "aedrova.desktop.builds.start_background_build",
        lambda win, request, **options: started.append(request) or True,
    )
    window.send_message(
        '@Aedrova create a project folder in my documents folder called "Soysee" '
        "and create the basic MVP UI"
    )
    assert len(started) == 1
    assert "already exists" in started[0] and "do not try to create it" in started[0]
    assert "create the basic MVP UI" in started[0]


def test_something_new_gets_its_own_folder_not_the_connected_project(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.made = tmp_path / "made"
    existing = tmp_path / "company app"
    existing.mkdir()
    save_binding(
        window,
        {
            "folder": str(existing),
            "provider": "codex",
            "repository": "a/b",
            "background_build": True,
        },
    )
    _, started, shown = decided(window, qtbot, monkeypatch, decision.NEW_PROJECT)

    assert window.start_agent_request("@Aedrova start a new project, a maths calculator")
    qtbot.waitUntil(lambda: bool(started), timeout=10000)

    saved = binding(window)
    assert saved["folder"].startswith(str(tmp_path / "made")) and "repository" not in saved
    assert not any(existing.iterdir()) and not shown


def test_a_change_to_the_current_project_stays_in_it(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.made = tmp_path / "made"
    existing = tmp_path / "company app"
    existing.mkdir()
    save_binding(window, {"folder": str(existing), "provider": "codex", "background_build": True})
    _, started, _ = decided(window, qtbot, monkeypatch, decision.BUILD)

    assert window.start_agent_request("@Aedrova the save button does nothing, sort it out")
    qtbot.waitUntil(lambda: bool(started), timeout=10000)
    assert binding(window)["folder"] == str(existing)


def test_a_failed_included_run_says_why_without_secrets_or_addresses():
    from types import SimpleNamespace

    from aedrova.agents.runtime import service_reason

    raw = (
        "{'message': 'unexpected status 403 Forbidden: Your allowance is used up. "
        + "t" * 40
        + ", url: https://example.test/gateway/codex/v1/responses', 'codexErrorInfo': 'other'}"
    )
    reason = service_reason(raw, "t" * 40)
    assert reason == "Your allowance is used up (code 403)."
    runner = LocalRunner(lambda _: None)
    runner.managed = SimpleNamespace(token="t" * 40)
    assert "Your allowance is used up" in str(runner.failure(raw))
    assert "Check your workspace plan" in str(runner.failure("Incomplete run"))


def test_the_agent_can_choose_to_run_or_stop_the_app_with_a_marker():
    assert decision.chose_app_action("AEDROVA_RUN_APP") == "run"
    assert decision.chose_app_action("`aedrova_stop_app`.") == "stop"
    for reply in ("", "Run it like this: AEDROVA_RUN_APP", "AEDROVA_BUILD", "AEDROVA_RUN_APP now"):
        assert decision.chose_app_action(reply) is None
    assert not decision.chose_to_build("AEDROVA_RUN_APP")  # running is not building
    assert decision.may_be_marker("AEDROVA_RUN") and decision.may_be_marker("AEDROVA_STOP_A")


def connected(window, tmp_path):
    folder = tmp_path / "forma"
    folder.mkdir()
    (folder / "index.html").write_text("x")
    save_binding(window, {"folder": str(folder), "provider": "codex", "background_build": True})
    return folder


def test_the_agent_decides_to_open_the_app_whatever_the_wording(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.made = tmp_path / "made"
    connected(window, tmp_path)
    prompts, started, shown = decided(window, qtbot, monkeypatch, decision.RUN_APP)
    acted = []
    monkeypatch.setattr(
        "aedrova.desktop.open_app.act", lambda win, action: acted.append(action) or True
    )
    request = "let me see what forma looks like right now"

    assert window.start_agent_request("@Aedrova " + request)
    qtbot.waitUntil(lambda: bool(acted), timeout=10000)

    assert acted == ["run"] and started == []  # it opened the app; it did not build anything
    assert (
        request in prompts[0] and decision.RUN_APP in prompts[0] and decision.STOP_APP in prompts[0]
    )
    assert not shown  # the marker is never put in the chat
    assert window.dot_query is None


def test_the_agent_decides_to_stop_the_app_it_was_told_is_running(qtbot, tmp_path, monkeypatch):
    from types import SimpleNamespace

    window, _ = setup(qtbot, tmp_path)
    window.made = tmp_path / "made"
    connected(window, tmp_path)
    window.running_app = SimpleNamespace(
        name="forma", url="http://localhost:5555", stop=lambda: None
    )
    prompts, started, shown = decided(window, qtbot, monkeypatch, decision.STOP_APP)
    service = window.account_dialog.service
    service.context_page = lambda channel, after: []
    service.attachments_for = lambda ids: []
    acted = []
    monkeypatch.setattr(
        "aedrova.desktop.open_app.act", lambda win, action: acted.append(action) or True
    )

    assert window.start_agent_request("@Aedrova I'm finished looking, close it for now")
    qtbot.waitUntil(lambda: bool(acted), timeout=10000)

    assert acted == ["stop"] and started == []
    assert "forma" in prompts[0] and "http://localhost:5555" in prompts[0]


def test_with_no_project_the_agent_is_not_offered_the_app_markers(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.made = tmp_path / "made"
    prompts, _started, _shown = decided(window, qtbot, monkeypatch, "Which project do you mean?")

    assert window.start_agent_request("@Aedrova open forma")
    qtbot.waitUntil(lambda: bool(prompts), timeout=10000)

    assert decision.RUN_APP not in prompts[0]


def test_the_agent_is_told_the_project_by_name_with_file_names_only(tmp_path):
    folder = tmp_path / "forma"
    (folder / "src").mkdir(parents=True)
    (folder / "index.html").write_text("<h1>secret contents</h1>")
    (folder / ".env").write_text("TOKEN=abc")
    (folder / "node_modules").mkdir()
    (folder / "src" / "main.tsx").write_text("x")
    summary = decision.project_summary(folder)
    assert "forma" in summary and "index.html" in summary and "src" in summary
    assert ".env" not in summary and "node_modules" not in summary
    assert "secret contents" not in summary and "abc" not in summary
    assert "main.tsx" not in summary  # top level only


def test_a_request_is_acknowledged_in_the_conversation_the_instant_it_is_accepted(
    qtbot, tmp_path, monkeypatch
):
    window, _ = setup(qtbot, tmp_path)
    window.made = tmp_path / "made"
    connected(window, tmp_path)
    decided(window, qtbot, monkeypatch, "A plain answer.")

    assert window.start_agent_request("@Aedrova what does this do")
    # No waiting for the model or the event loop: the first line is already there.
    first = [row.text() for row in window.agent_feed.rows if hasattr(row, "is_update")]
    assert first and first[0].startswith("Got it")
    assert "forma" in first[0]  # it names the connected project
    qtbot.waitUntil(lambda: bool(window.connected.agent_replies), timeout=10000)  # let it finish


def test_the_acknowledgement_is_replaced_by_the_answer(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.made = tmp_path / "made"
    decided(window, qtbot, monkeypatch, "A plain answer.")
    assert window.start_agent_request("@Aedrova what does this do")
    qtbot.waitUntil(lambda: bool(window.connected.agent_replies), timeout=10000)
    assert window.connected.agent_replies[("w", "c")][-1]["body"] == "A plain answer."
    assert not any(hasattr(row, "is_update") for row in window.agent_feed.rows)
