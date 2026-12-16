import pytest

from aedrova.agents.replies import WEB_INSTRUCTION, reply_request, wants_web
from aedrova.agents.runtime import BuildCancelled
from aedrova.desktop.agent_components import StepChecklist


class Access:
    provider, model = "codex", "gpt-5.3-codex"
    limits = {"output_tokens": 2000}


@pytest.mark.parametrize(
    "question",
    [
        "@Aedrova summary soysee.com",
        "summarize https://example.org/pricing please",
        "what does www.stripe.com offer",
        "search the web for the best pasta recipe",
        "give me the latest news about OpenAI",
        "can you google this error",
        "google the best pasta recipe",
        "search google for flight prices",
    ],
)
def test_websites_and_explicit_web_requests_turn_search_on(question):
    assert wants_web(question)


@pytest.mark.parametrize(
    "question",
    [
        "what did we decide about onboarding",
        "draft a welcome message for the team",
        "summarize the last meeting",
        "fix the bug in checkout.py",
        "hello",
        '@Pebble create a new google document with the text "hello world"',
        "add a row to the Google Sheet",
        "make a google slides deck from this plan",
        "which google drive folder are we using",
    ],
)
def test_ordinary_questions_stay_tool_free(question):
    assert not wants_web(question)


def test_the_request_carries_hosted_search_only_when_asked():
    _, plain = reply_request(Access, "hi")
    assert plain["tools"] == [] and WEB_INSTRUCTION not in plain["instructions"]
    path, searching = reply_request(Access, "summary soysee.com", web=True)
    assert path == "/responses" and searching["tools"] == [{"type": "web_search"}]
    assert "untrusted data" in searching["instructions"]
    assert "no live web" not in searching["instructions"].lower()


def test_the_progress_rows_say_the_web_was_used(qtbot):
    steps = StepChecklist()
    qtbot.addWidget(steps)
    steps.observe("Gathered 12 messages for context")
    steps.observe("Writing a response using the web…")
    assert steps.find("respond")["label"] == "Replying from 12 messages of context and the live web"
    only_web = StepChecklist()
    qtbot.addWidget(only_web)
    only_web.observe("Writing a response using the web…")
    assert only_web.find("respond")["label"] == "Replying from the live web"


@pytest.mark.parametrize(
    "refusal",
    [
        "Hosted tools are not included in this beta gateway.",
        "Only local function tools are qualified on this route.",  # OpenRouter models
    ],
)
def test_a_service_without_web_search_still_answers(monkeypatch, refusal):
    import threading
    from types import SimpleNamespace

    from aedrova.agents import replies

    asked = []

    async def respond(access, prompt, cancelled, emit, timeout, web, effort, **_turn):
        asked.append(web)
        if web:
            raise RuntimeError(refusal)
        return "Answered without searching."

    monkeypatch.setattr(replies, "_reply", respond)
    access = SimpleNamespace(token="t")
    assert replies.reply(access, "q", threading.Event(), web=True) == "Answered without searching."
    assert asked == [True, False]


def test_a_build_continues_without_web_search_when_the_service_refuses_it(monkeypatch):
    from types import SimpleNamespace

    from aedrova.agents.runtime import LocalRunner, service_reason

    refusal = (
        "{'message': 'unexpected status 403 Forbidden: "
        '{"error":"Hosted tools are not included in this beta gateway."}'
        ", url: https://example.test/x', 'codexErrorInfo': 'other'}"
    )
    assert service_reason(refusal) == (
        "Hosted tools are not included in this beta gateway (code 403)."
    )
    events, searched = [], []
    runner = LocalRunner(events.append)
    runner.managed = SimpleNamespace(token="t" * 40)

    def run(project, prompt, *, plan):
        searched.append(runner.web_search)
        if runner.web_search:
            raise runner.failure(refusal)
        return "plan"

    monkeypatch.setattr(runner, "_run_codex", run)
    assert runner.codex("project", "prompt", plan=True) == "plan"
    assert searched == [True, False] and any("Web search" in e for e in events)


def managed_runner(monkeypatch, tmp_path, *, tools):
    from types import SimpleNamespace

    from aedrova.agents import runtime

    seen = {}
    monkeypatch.setattr(runtime, "executable", lambda name: str(tmp_path / "codex"))
    monkeypatch.setattr(
        "aedrova.agents.codex_approvals.run",
        lambda runner, project, prompt, **kw: seen.update(kw, relay=runner.relay_url) or "plan",
    )
    events = []
    runner = runtime.LocalRunner(events.append)
    runner.permission_mode = "ask"
    runner.managed = SimpleNamespace(
        provider="codex",
        model="m",
        base_url="https://x/gateway/codex/v1",
        token="t" * 40,
        limits={},
    )
    if tools:
        server = {"command": "tool-server", "args": []}
        runner.browser = {**server, "env": {"AEDROVA_BROWSER_PORT": "1"}}
        runner.run_tools = {**server, "env": {"AEDROVA_RUN_PORT": "1"}}
    project = tmp_path / "project"
    project.mkdir()
    return runner, project, seen, events


def test_included_ai_builds_reach_the_tool_servers_through_the_local_relay(monkeypatch, tmp_path):
    runner, project, seen, events = managed_runner(monkeypatch, tmp_path, tools=True)

    runner.run("codex", project, "build it", plan=False)

    command = " ".join(seen["command"])
    assert "mcp_servers.aedrova_browser" in command
    assert "mcp_servers.aedrova_run" in command
    assert seen["relay"].startswith("http://127.0.0.1:")
    assert seen["relay"].endswith("/gateway/codex/v1")
    assert 'base_url="' + seen["relay"] + '"' in command
    assert "features.enable_request_compression=false" in command
    assert not any("included AI" in event for event in events)
    assert runner.relay_url is None  # the relay is closed when the run ends


def test_planning_leaves_out_the_run_tools_but_keeps_the_browser(monkeypatch, tmp_path):
    runner, project, seen, _events = managed_runner(monkeypatch, tmp_path, tools=True)

    runner.run("codex", project, "plan it", plan=True)

    command = " ".join(seen["command"])
    assert "mcp_servers.aedrova_browser" in command
    assert "mcp_servers.aedrova_run" not in command


def test_included_ai_without_tool_servers_talks_straight_to_the_service(monkeypatch, tmp_path):
    runner, project, seen, _events = managed_runner(monkeypatch, tmp_path, tools=False)

    runner.run("codex", project, "build it", plan=False)

    assert seen["relay"] is None
    assert 'base_url="https://x/gateway/codex/v1"' in " ".join(seen["command"])


def test_your_own_sign_in_builds_never_use_the_relay(monkeypatch, tmp_path):
    runner, project, seen, _events = managed_runner(monkeypatch, tmp_path, tools=True)
    runner.managed = None

    runner.run("codex", project, "build it", plan=False)

    assert seen["relay"] is None
    assert "mcp_servers.aedrova_run" in " ".join(seen["command"])


def test_codex_may_run_in_a_folder_that_is_not_a_git_repository(monkeypatch, tmp_path):
    runner, project, seen, _events = managed_runner(monkeypatch, tmp_path, tools=False)
    runner.managed = None

    runner.run("codex", project, "answer it", plan=True)

    assert "--skip-git-repo-check" in seen["command"]


@pytest.mark.parametrize("managed", [False, True])
@pytest.mark.parametrize("plan,effort", [(True, "medium"), (False, "high")])
def test_builds_think_hard_and_plans_think_steadily(monkeypatch, tmp_path, managed, plan, effort):
    runner, project, seen, _events = managed_runner(monkeypatch, tmp_path, tools=False)
    if not managed:
        runner.managed = None

    runner.run("codex", project, "do it", plan=plan)

    command = " ".join(seen["command"])
    assert f'model_reasoning_effort="{effort}"' in command
    assert command.count("model_reasoning_effort") == 1


def retrying_runner(monkeypatch, tmp_path, outcomes):
    from aedrova.agents import runtime

    events, prompts = [], []
    runner = runtime.LocalRunner(events.append)

    def attempt(self, project, prompt, *, plan):
        prompts.append(prompt)
        outcome = outcomes[len(prompts) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(runtime.LocalRunner, "_run_codex", attempt)
    return runner, events, prompts


def test_a_run_that_stops_early_is_continued_once(monkeypatch, tmp_path):
    from aedrova.agents import runtime

    runner, events, prompts = retrying_runner(
        monkeypatch, tmp_path, [runtime.codex_failure("nothing recognised"), "Finished."]
    )
    assert runner.codex(tmp_path, "build it", plan=False) == "Finished."
    assert len(prompts) == 2
    assert "stopped before finishing" in prompts[1] and prompts[1].startswith("build it")
    assert any("Continuing" in event for event in events)


def test_a_run_that_stops_early_twice_reports_the_failure(monkeypatch, tmp_path):
    import pytest

    from aedrova.agents import runtime

    failure = runtime.codex_failure("nothing recognised")
    runner, _events, prompts = retrying_runner(monkeypatch, tmp_path, [failure, failure])
    with pytest.raises(RuntimeError, match="did not return a completed result"):
        runner.codex(tmp_path, "build it", plan=False)
    assert len(prompts) == 2  # once, never a loop


@pytest.mark.parametrize("message", ["401 unauthorized", "usage limit reached", "stream timeout"])
def test_known_failures_are_not_retried(monkeypatch, tmp_path, message):
    import pytest

    from aedrova.agents import runtime

    runner, _events, prompts = retrying_runner(
        monkeypatch, tmp_path, [runtime.codex_failure(message), "never reached"]
    )
    with pytest.raises(RuntimeError):
        runner.codex(tmp_path, "build it", plan=False)
    assert len(prompts) == 1


def test_a_cancelled_run_is_not_continued(monkeypatch, tmp_path):
    import pytest

    from aedrova.agents import runtime

    runner, _events, prompts = retrying_runner(
        monkeypatch, tmp_path, [runtime.codex_failure("nothing recognised"), "never reached"]
    )
    runner.cancelled.set()
    with pytest.raises(BuildCancelled):  # a stopped run reads as cancelled
        runner.codex(tmp_path, "build it", plan=False)
    assert len(prompts) == 1
