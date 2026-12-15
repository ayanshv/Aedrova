"""Conversation routing, tool-free managed replies, cancellation and evidence boundaries."""

import asyncio
import json
import threading
import time
from types import SimpleNamespace

import httpx
import pytest
from test_connected import setup, snapshot
from test_dots import dot

from aedrova.agents.managed import BuildAccess
from aedrova.agents.replies import needs_sources, reply
from aedrova.agents.runtime import BuildCancelled, LocalRunner


@pytest.mark.parametrize(
    "question",
    [
        "hello",
        "Hi!",
        "Thank you",
        "Who are you?",
        "Explain Python list comprehensions",
        "Draft a launch plan",
        "Let’s make a calculator 👍",
    ],
)
def test_general_conversation_needs_no_sources(question):
    assert not needs_sources(question)


@pytest.mark.parametrize(
    "question",
    [
        "What changed?",
        "Summarize our team decisions",
        "What is our revenue?",
        "Read the Notion file",
        "Explain that",
        "Check GitHub issues",
        "What were we building?",
        "What are we working on?",
        "Where did we leave off?",
        "What was the last thing we were building?",
    ],
)
def test_evidence_questions_keep_retrieval(question):
    assert needs_sources(question)


def test_build_recap_uses_recent_chat_and_shared_review_without_keyword_matches(monkeypatch):
    from aedrova.desktop.dot_analysis import QueryJob

    context_reads = []
    message = {
        "id": "recent1",
        "channel_id": "c",
        "sequence": 10,
        "parent_id": None,
        "body": "The beta needs offline notebook editing and queued sync.",
    }
    review = {
        "id": "review1",
        "workspace_id": "w",
        "channel_id": "c",
        "source_channels": ["c"],
        "evidence": {"task": "Offline notebook editing", "checks": ["Sync test pending"]},
        "current": True,
        "updated_at": "2026-11-07",
    }

    def recent(channel):
        context_reads.append(channel)
        return [message]

    service = SimpleNamespace(
        user=SimpleNamespace(id="u"),
        context_snapshot=lambda *args: snapshot(),
        search_context=lambda *_: [],
        recent_context=recent,
        attachments_for=lambda _: [],
        build_reviews=lambda _: {"items": [review]},
        close_context=lambda: None,
    )
    monkeypatch.setattr("aedrova.desktop.dot_analysis.application_ai_origin", lambda: "")
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.client",
        lambda *_: pytest.fail("A basic recap should not need a connector request."),
    )

    def answer(self, provider, project, prompt, **kwargs):
        records = [json.loads(line) for line in kwargs["context"].splitlines()]
        assert {"message": message} in records
        assert {"shared_build_review": review} in records
        assert 'Current channel ID: "c"' in prompt
        return (
            "We were building offline notebook editing [message:recent1]. "
            "Sync testing was still pending [build-review:review1]."
        )

    monkeypatch.setattr(LocalRunner, "answer", answer)
    job = QueryJob(service, "w", "c", "what were we building", "codex")
    results = []
    job.signals.finished.connect(results.append)
    job.run()
    assert context_reads == ["c"]
    assert results and not results[0].get("error"), results
    assert "offline notebook editing" in results[0]["text"]


@pytest.mark.parametrize("name", ["Aedrova", "Atlas"])
def test_main_agent_greeting_never_builds_without_buds(qtbot, tmp_path, monkeypatch, name):
    window, _ = setup(qtbot, tmp_path)
    window.account_dialog.snapshot["dots"] = []
    window.account_dialog.snapshot["agent_preferences"] = [{"workspace_id": "w", "nickname": name}]
    answers = []
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.start_analysis",
        lambda w, task, **kw: answers.append(task) or True,
    )
    monkeypatch.setattr(
        "aedrova.desktop.builds.start_background_build",
        lambda *a, **k: pytest.fail("Greeting must never create a build"),
    )
    assert window.start_agent_request("@" + name + " hello")
    assert answers == ["hello"]
    assert not window.start_agent_request("ordinary human chat")


def test_prd_mention_posts_before_requesting_a_chat_draft(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    events = []
    task = "build me a prd for a mobile app which gives automatic descriptions for images"
    prompt = "@Aedrova " + task

    def send(text, parent, *, composer):
        events.append(("chat", text, parent))
        return "posted-prompt"

    monkeypatch.setattr(window.connected, "send", send)
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.start_analysis",
        lambda _, request, **kw: events.append(("draft", request)) or True,
    )
    window.send_message(prompt)
    assert events == [("chat", prompt, None), ("draft", task)]
    assert window.agent_request_origin[-1] == "posted-prompt"


@pytest.mark.usefixtures("agent_decides_to_build")
def test_declined_agent_work_does_not_swallow_thread_message(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.thread_id = "thread-root"
    prior = window.agent_request_origin = ("w", "c", "thread-root", "running-prompt")
    sent = []

    def send(text, parent, *, composer):
        sent.append((text, parent, composer))
        return "new-prompt"

    monkeypatch.setattr(window.connected, "send", send)
    monkeypatch.setattr("aedrova.desktop.builds.start_background_build", lambda *_: False)
    window.send_reply("@Aedrova build a status page")
    assert sent == [("@Aedrova build a status page", "thread-root", window.thread_composer)]
    assert window.agent_request_origin == prior


def access(provider="codex"):
    return BuildAccess(
        "run",
        provider,
        "gpt-5.3-codex",
        "https://gateway.example/gateway/" + provider + ("/v1" if provider == "codex" else ""),
        "scoped-run-token",
        {"output_tokens": 1024, "run_seconds": 90},
    )


def install_transport(monkeypatch, events=None, status=200, stream=None):
    requests = []
    client = httpx.AsyncClient

    def handle(request):
        requests.append(request)
        if stream:
            return httpx.Response(status, stream=stream)
        body = "".join("data: " + json.dumps(e) + "\n\n" for e in events or [])
        return httpx.Response(status, text=body)

    monkeypatch.setattr(
        "aedrova.agents.replies.httpx.AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(handle), **kw),
    )
    return requests


def test_managed_answer_streams_once_without_runtime_or_tools(monkeypatch, tmp_path):
    events = [
        {"type": "response.output_text.delta", "delta": "Hello"},
        {"type": "response.output_text.delta", "delta": "!"},
        {"type": "response.completed", "response": {"status": "completed"}},
    ]
    requests = install_transport(monkeypatch, events)
    monkeypatch.setattr(LocalRunner, "run", lambda *a, **k: pytest.fail("No CLI"))
    runner, updates = LocalRunner(lambda _: None), []
    runner.managed = access()
    result = runner.answer("codex", tmp_path, "Say hello", emit=updates.append)
    assert result == "Hello!" and updates == ["Hello", "Hello!"]
    assert len(requests) == 1
    request = requests[0]
    body = json.loads(request.content)
    assert body["tools"] == [] and body["store"] is False and body["stream"] is True
    assert body["max_output_tokens"] == 1024
    # A reply leaves effort to the service, which applies the person's choice or Auto's.
    assert "reasoning" not in body
    runner.answer("codex", tmp_path, "Pick tools", effort="low")
    assert json.loads(requests[-1].content)["reasoning"] == {"effort": "low"}
    assert request.headers["authorization"] == "Bearer scoped-run-token"
    assert request.url.path == "/gateway/codex/v1/responses"


@pytest.mark.parametrize(
    "events,status",
    [
        ([{"type": "response.output_text.delta", "delta": "partial"}], 200),
        ([{"type": "error", "error": {"message": "private-provider-detail"}}], 200),
        ([{"type": "response.incomplete"}], 200),
        ([], 403),
        ([], 429),
        ([], 502),
    ],
)
def test_failed_or_incomplete_reply_never_counts_as_success(monkeypatch, events, status):
    from aedrova.agents import replies

    monkeypatch.setattr(replies, "RETRY_DELAYS", (0, 0))
    requests = install_transport(monkeypatch, events, status)
    with pytest.raises(RuntimeError) as error:
        reply(access(), "Hello", threading.Event())
    assert "private-provider-detail" not in str(error.value)
    # A passing server error (429, 5xx) is retried quietly; anything else is asked once.
    transient = status == 429 or status >= 500
    assert len(requests) == (1 + len(replies.RETRY_DELAYS) if transient else 1)


@pytest.mark.parametrize(
    "event,message",
    [
        (
            {
                "type": "response.incomplete",
                "response": {"incomplete_details": {"reason": "max_output_tokens"}},
            },
            "reached its reply limit",
        ),
        (
            {
                "error": {
                    "message": (
                        "Managed model connection interrupted. Review partial work before retrying."
                    )
                }
            },
            "provider connection was interrupted",
        ),
    ],
)
def test_known_stream_failures_explain_what_happened(monkeypatch, event, message):
    requests = install_transport(monkeypatch, [event])
    with pytest.raises(RuntimeError, match=message):
        reply(access(), "Hello", threading.Event())
    assert len(requests) == 1


class WaitingStream(httpx.AsyncByteStream):
    def __init__(self):
        self.closed = False

    async def __aiter__(self):
        await asyncio.sleep(10)
        yield b""

    async def aclose(self):
        self.closed = True


def test_stop_closes_stream_even_before_first_token(monkeypatch):
    stream, cancelled = WaitingStream(), threading.Event()
    requests = install_transport(monkeypatch, stream=stream)
    timer = threading.Timer(0.15, cancelled.set)
    timer.start()
    started = time.monotonic()
    try:
        with pytest.raises(BuildCancelled):
            reply(access(), "Hello", cancelled)
    finally:
        timer.cancel()
    assert time.monotonic() - started < 2
    assert stream.closed and len(requests) == 1


def test_claude_reply_uses_selected_provider_and_requires_completion(monkeypatch):
    requests = install_transport(
        monkeypatch,
        [
            {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hi"}},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
            {"type": "message_stop"},
        ],
    )
    assert reply(access("claude_code"), "Hello", threading.Event()) == "Hi"
    assert requests[0].url.path == "/gateway/claude_code/v1/messages"
    assert json.loads(requests[0].content)["messages"][0]["content"] == "Hello"


@pytest.mark.parametrize("addressed_bud", [False, True])
def test_greeting_skips_evidence_and_tools_but_rechecks_identity(monkeypatch, addressed_bud):
    from aedrova.desktop.dot_analysis import QueryJob

    bud = dot()
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.gather",
        lambda *a, **k: pytest.fail("No chat history scan for hello"),
    )
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.retrieve",
        lambda *a, **k: pytest.fail("No tool selection for hello"),
    )
    monkeypatch.setattr("aedrova.desktop.dot_analysis.application_ai_origin", lambda: "")
    requests, checks, closed = [], [], []

    def request(path):
        requests.append(path)
        return {"items": [bud]}

    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.client", lambda _: SimpleNamespace(request=request)
    )

    def authorize(_):
        checks.append(True)
        return snapshot()

    service = SimpleNamespace(
        user=SimpleNamespace(id="u"),
        context_snapshot=authorize,
        close_context=lambda: closed.append(True),
    )
    monkeypatch.setattr(LocalRunner, "run", lambda *a, **kw: "Hello!")
    job = QueryJob(service, "w", "c", "hello", "codex", bud=bud if addressed_bud else None)
    result = []
    job.signals.finished.connect(result.append)
    job.run()
    assert result == (
        [{"text": "Hello!", "source_channels": ["c"], "shareable": True}]
        if addressed_bud
        else [{"text": "Hello! How can I help?"}]
    )
    assert len(checks) == 2 and closed == [True]
    assert len(requests) == int(addressed_bud)


def test_provider_named_bud_greeting_does_not_trigger_its_connector():
    from aedrova.desktop.dot_analysis import QueryJob

    bud = dot("GitHub")
    for greeting in ("@GitHub hello", "<@dot:" + bud["id"] + "|GitHub> hello"):
        assert not QueryJob(None, "w", "c", greeting, "codex", bud=bud).sources
    assert QueryJob(None, "w", "c", "@GitHub what changed?", "codex", bud=bud).sources


def test_stream_updates_replace_one_message(qtbot):
    from aedrova.desktop.agent_stream import AgentStream

    feed = AgentStream()
    qtbot.addWidget(feed)
    feed.set_reply("Hel")
    feed.set_reply("Hello")
    assert len(feed.rows) == 1 and feed.toPlainText() == "Hello"
    feed.set_reply("Hello\nAEDROVA_CH")
    assert "AEDROVA_CH" not in feed.reply_row.message.text()
    feed.finish_with_result("Hello!")
    assert len(feed.rows) == 1 and feed.toPlainText() == "Hello!"


def test_greeting_denied_after_membership_changes(monkeypatch):
    from aedrova.desktop.dot_analysis import QueryJob

    checks = []

    def current(_):
        value = snapshot()
        if checks:
            value["members"] = []
        checks.append(True)
        return value

    service = SimpleNamespace(
        user=SimpleNamespace(id="u"), context_snapshot=current, close_context=lambda: None
    )
    monkeypatch.setattr("aedrova.desktop.dot_analysis.application_ai_origin", lambda: "")
    monkeypatch.setattr(LocalRunner, "run", lambda *a, **kw: "Must not be published")
    job = QueryJob(service, "w", "c", "hello", "codex")
    result = []
    job.signals.finished.connect(result.append)
    job.run()
    assert result[0]["error"] and result[0]["text"] != "Must not be published"


def test_included_setup_error_is_distinct_from_network_failure(monkeypatch):
    from aedrova.agents.managed import ManagedClient

    real = httpx.Client

    def handle(request):
        assert request.method == "POST"
        return httpx.Response(403, json={"error": "Included AI access is not configured yet."})

    monkeypatch.setattr(
        "aedrova.agents.managed.httpx.Client",
        lambda **kw: real(transport=httpx.MockTransport(handle), **kw),
    )
    with pytest.raises(RuntimeError, match="hasn’t been enabled"):
        ManagedClient("https://example.test", "private-test-session-000000000001").begin(
            "w", "codex", "request"
        )


def test_general_reply_uses_membership_check_without_channel_inventory(monkeypatch):
    from aedrova.desktop.dot_analysis import QueryJob

    checks = []

    def inventory(_):
        checks.append(True)
        return snapshot()

    service = SimpleNamespace(
        user=SimpleNamespace(id="u"),
        conversation_snapshot=inventory,
        context_snapshot=lambda _: pytest.fail("No channel enumeration for hello"),
        close_context=lambda: None,
    )
    monkeypatch.setattr("aedrova.desktop.dot_analysis.application_ai_origin", lambda: "")
    monkeypatch.setattr(LocalRunner, "run", lambda *a, **kw: "Hello")
    job = QueryJob(service, "w", "c", "hello", "codex")
    results = []
    job.signals.finished.connect(results.append)
    job.run()
    assert checks == [True, True] and results == [{"text": "Hello! How can I help?"}]


def test_lightweight_inventory_is_authenticated_and_user_scoped(monkeypatch):
    from unittest.mock import Mock

    from aedrova.identity.service import Connection, IdentityService

    client = Mock()
    service = IdentityService(
        Connection("https://example.supabase.co", "sb_publishable_abcdefghijk1234567890"),
        client=client,
    )
    service.user = SimpleNamespace(id="u")
    checked = []
    monkeypatch.setattr(service, "_authenticated", lambda: checked.append(True))
    workspaces, members = Mock(), Mock()
    client.table.side_effect = [workspaces, members]
    workspaces.select.return_value.eq.return_value.execute.return_value.data = [{"id": "w"}]
    members.select.return_value.eq.return_value.eq.return_value.execute.return_value.data = [
        {"workspace_id": "w", "user_id": "u", "role": "member"}
    ]
    result = service.conversation_snapshot("w")
    assert checked == [True] and result["channels"] == []
    assert [c.args[0] for c in client.table.call_args_list] == ["workspaces", "workspace_members"]
    members.select.return_value.eq.return_value.eq.assert_called_once_with("user_id", "u")


@pytest.mark.parametrize("use_bud", [False, True])
def test_mention_acknowledges_immediately_and_jumps_background_queue(qtbot, tmp_path, use_bud):
    window, service = setup(qtbot, tmp_path)
    qtbot.waitUntil(
        lambda: (
            not window.account_dialog.busy
            and not window.connected.current_action
            and not window.connected.queue
        )
    )
    bud = dot("Orbit") if use_bud else None
    window.account_dialog.snapshot["dots"] = [bud] if bud else []
    dashboard = window.connected

    window.account_dialog.busy = True
    dashboard.enqueue(("inventory", "old-search"), lambda: None, lambda _: None)
    dashboard.enqueue(("heartbeat", "old"), lambda: None, lambda _: None)
    text = "@Orbit hello" if bud else "@Aedrova explain Python lists"
    window.agent_clock.started = window.agent_clock.now() - 900
    window.composer.editor.setPlainText(text)
    window.send_message(text)
    keys = [action[0][0] for action in dashboard.queue]
    assert keys == ["send", "agent-start", "inventory", "heartbeat"]
    assert window.composer.editor.toPlainText() == ""
    assert window.agent_feed.author_name == ("Orbit" if bud else "Aedrova")
    assert window.build_activity.isVisible()
    assert "Preparing response" in window.build_activity.text()
    assert window.agent_clock.text() == "0:00"
    assert window.dot_query is not None
    assert any(row["body"] == text for row in dashboard.outbox.values())
    assert (
        window.agent_feed.character_config is not None
        if bud
        else (window.agent_feed.character_config is None)
    )
    dashboard.queue.clear()
    window.dot_query = None
    window.account_dialog.busy = False


@pytest.mark.parametrize(
    "text", ["hey there", "Hey there!", "hi there", "hello again", "HEY", "hiya"]
)
def test_local_greetings_need_no_queue_auth_provider_or_workspace_reads(
    qtbot, tmp_path, monkeypatch, text
):
    window, service = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: not window.account_dialog.busy)
    window.account_dialog.busy = True
    service.fork_for_context = lambda: pytest.fail("A local greeting needs no auth network call")
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.QueryJob",
        lambda *a, **k: pytest.fail("Do not start an AI job for a greeting"),
    )
    window.composer.editor.setPlainText("@Aedrova " + text)
    window.send_message("@Aedrova " + text)
    qtbot.waitUntil(lambda: window.dot_query is None, timeout=250)
    replies = window.connected.agent_replies[("w", "c")]
    assert replies[-1]["body"] == "Hello! How can I help?"
    assert replies[-1]["_reply_to"] in window.connected.outbox
    assert all(row[0][0] != "agent-start" for row in window.connected.queue)
    assert window.composer.editor.toPlainText() == ""
    assert not window.build_activity.isVisible()
    window.account_dialog.busy = False


@pytest.mark.parametrize(
    "text",
    [
        "hey there, fix my app",
        "hello show our revenue",
        "hi there\nread my files",
        "hey again and run tests",
    ],
)
def test_greeting_shortcut_never_swallow_real_instructions(text):
    from aedrova.agents.replies import greeting_reply

    assert greeting_reply(text) is None


def test_thinking_stays_mounted_through_auth_handoff_and_slow_reply(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.dot_analysis import start_analysis

    window, service = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: not window.account_dialog.busy)
    window.account_dialog.busy = True
    jobs = []
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.QThreadPool.start", lambda self, job: jobs.append(job)
    )
    assert start_analysis(window, "Explain Python lists")
    before = window.agent_feed.status_row
    assert before is not None
    ready = next(a[2] for a in window.connected.queue if a[0][0] == "agent-start")
    ready({"service": service})
    assert jobs and window.agent_feed.status_row is before
    assert window.build_activity.text() == "Thinking…"
    assert window.build_activity.isVisible()

    jobs[0].signals.progress.emit("Checking workspace access…")
    jobs[0].signals.progress.emit("Reading shared work…")
    # The first line ("Got it. I'm reading your request…") sits beside the status row.
    assert [r for r in window.agent_feed.rows if not hasattr(r, "is_update")] == [before]
    assert window.build_activity.text() == "Reading shared work…"
    assert before.checklist.states() == [
        ("access", "done"),
        ("context", "running"),
        ("respond", "pending"),
    ]

    window._load_channel()
    qtbot.wait(5200)
    window._load_channel()
    assert window.agent_feed.status_row is before
    assert window.build_activity.isVisible()
    assert window.agent_feed.isVisible()
    assert window.messages.agent_visible
    jobs[0].signals.finished.emit({"text": "A list stores ordered values."})
    assert not window.build_activity.isVisible()
    assert window.dot_query is None
    assert window.agent_feed.status_row is None
    assert "A list stores ordered values." in window.agent_feed.toPlainText() or any(
        m.body == "A list stores ordered values." for m in window.messages.source_messages
    )
    window.connected.queue.clear()
    window.account_dialog.busy = False
