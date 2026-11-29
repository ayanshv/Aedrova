import pytest

from aedrova.agents.replies import WEB_INSTRUCTION, reply_request, wants_web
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


def test_a_service_without_web_search_still_answers(monkeypatch):
    import threading
    from types import SimpleNamespace

    from aedrova.agents import replies
    from aedrova.agents.runtime import HOSTED_TOOLS_REFUSED

    asked = []

    async def respond(access, prompt, cancelled, emit, timeout, web, effort):
        asked.append(web)
        if web:
            raise RuntimeError(HOSTED_TOOLS_REFUSED + " in this beta gateway.")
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


@pytest.mark.parametrize("managed", [True, False])
def test_included_ai_builds_never_send_the_browser_tools_it_would_refuse(
    monkeypatch, tmp_path, managed
):
    from types import SimpleNamespace

    from aedrova.agents import runtime

    seen, events = {}, []
    monkeypatch.setattr(runtime, "executable", lambda name: str(tmp_path / "codex"))
    monkeypatch.setattr(
        "aedrova.agents.codex_approvals.run",
        lambda runner, project, prompt, **kw: seen.update(kw) or "plan",
    )
    runner = runtime.LocalRunner(events.append)
    runner.permission_mode = "ask"
    runner.browser = {"command": "tool-server", "args": [], "env": {"AEDROVA_BROWSER_PORT": "1"}}
    if managed:
        runner.managed = SimpleNamespace(
            provider="codex",
            model="m",
            base_url="https://x/gateway/codex/v1",
            token="t" * 40,
            limits={},
        )
    project = tmp_path / "project"
    project.mkdir()

    assert runner.run("codex", project, "plan it", plan=True) == "plan"

    has_browser = any("mcp_servers.aedrova_browser" in part for part in seen["command"])
    assert has_browser is not managed
    assert any("browser" in e for e in events) is managed
    runner.run("codex", project, "build it", plan=False)
    assert sum("browser" in e for e in events) == int(managed)  # said once
