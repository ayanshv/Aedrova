"""How quickly a reply starts: parallel reads, the run opening early, streaming, kinds."""

import json
import threading
import time
from threading import local
from types import SimpleNamespace

import pytest
from test_connected import snapshot

from aedrova.agents import latency, managed
from aedrova.agents.managed import BuildAccess, ManagedClient, ServiceRefused
from aedrova.agents.parallel import run_all
from aedrova.agents.replies import reply_kind
from aedrova.agents.runtime import LocalRunner


@pytest.mark.parametrize(
    ("question", "sources", "bud", "kind"),
    [
        ("What is the difference between TCP and UDP?", False, False, "general"),
        ("Draft a launch email", False, False, "general"),
        ("What did we decide about pricing?", True, False, "context"),
        ("Summarize the messages in this channel", True, False, "context"),
        ("Explain that again", True, False, "context"),
        ("Research our onboarding decisions and compare them", True, False, "research"),
        ("Check GitHub issues from this week", True, False, "research"),
        ("what changed?", True, True, "research"),
    ],
)
def test_reply_kind_is_decided_without_a_model_call(question, sources, bud, kind):
    assert reply_kind(question, sources=sources, bud=bud) == kind


def test_run_all_overlaps_reads_keeps_order_and_reports_the_first_failure():
    def slow(value):
        time.sleep(0.1)
        return value

    started = time.monotonic()
    assert run_all(None, [lambda v=v: slow(v) for v in range(8)]) == list(range(8))
    assert time.monotonic() - started < 0.5  # eight 100 ms reads, not 800 ms

    def fail(message):
        time.sleep(0.05 if message == "first" else 0)
        raise ValueError(message)

    with pytest.raises(ValueError, match="first"):
        run_all(None, [lambda: fail("first"), lambda: fail("second")])


def test_run_all_workers_join_the_callers_read_session_and_leave_it():
    service = SimpleNamespace(_read_state=local())
    service._read_state.batch = ("user", lambda: False)
    seen = []

    def read():
        seen.append(getattr(service._read_state, "batch", None))
        return threading.get_ident()

    threads = run_all(service, [read, read, read])
    assert seen == [("user", seen[0][1])] * 3
    assert threading.get_ident() not in threads
    assert service._read_state.batch[0] == "user"


def test_gather_reads_channels_at_the_same_time(monkeypatch):
    from aedrova.agents.context import gather

    active, peak = 0, 0
    lock = threading.Lock()

    def read(rows):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return rows

    inventory = snapshot()
    channels = [c["id"] for c in inventory["channels"]]
    service = SimpleNamespace(
        user=SimpleNamespace(id="u"),
        context_snapshot=lambda *args: inventory,
        context_revision=lambda channel: read(1),
        search_context=lambda *_: [],
        recent_context=lambda channel: read([]),
        attachments_for=lambda _: [],
    )
    context = gather(service, "w", query="what changed", preferred_channel=channels[0])
    assert context.channel_ids == set(channels)
    assert len(channels) < 2 or peak > 1


def _access():
    return BuildAccess(
        "run-1",
        "codex",
        "or-openai.gpt-6.2-sol",
        "https://aedrova.test/gateway/codex/v1",
        "t" * 40,
        {"output_tokens": 4096, "run_seconds": 600},
        {"reasoning_efforts": ["low", "medium", "high"]},
    )


def test_reply_opens_its_run_while_context_is_read_streams_sources_and_closes_after(
    monkeypatch,
):
    from aedrova.desktop.dot_analysis import QueryJob

    events = []
    began = threading.Event()

    def context_snapshot(*args):
        # The run is already being opened while the workspace is still being read.
        assert began.wait(2)
        events.append("context")
        return snapshot()

    service = SimpleNamespace(
        user=SimpleNamespace(id="u"),
        context_snapshot=context_snapshot,
        search_context=lambda *_: [],
        recent_context=lambda channel: [],
        attachments_for=lambda _: [],
        realtime_credentials=lambda: ("", "", "token", "u"),
        close_context=lambda: events.append("context closed"),
    )

    def begin(self, workspace, provider, request_id, cancelled=None, **kwargs):
        events.append(("begin", kwargs.get("task_kind")))
        began.set()
        return _access()

    monkeypatch.setattr(ManagedClient, "begin", begin)
    monkeypatch.setattr(ManagedClient, "close", lambda self: events.append("closed"))
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.application_ai_origin", lambda: "https://a.test"
    )
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.client", lambda *_: pytest.fail("No connector read")
    )

    def answer(self, provider, project, prompt, **kwargs):
        assert kwargs["emit"] is not None  # sourced replies stream too
        kwargs["emit"]("We chose")
        return "We chose annual pricing."

    monkeypatch.setattr(LocalRunner, "answer", answer)
    job = QueryJob(service, "w", "c", "what were we building", "codex", model=("codex", "auto"))
    streamed, results = [], []
    job.signals.reply.connect(streamed.append)
    job.signals.finished.connect(
        lambda result: (events.append("delivered"), results.append(result))
    )
    job.run()
    assert results and not results[0].get("error"), results
    assert streamed == ["We chose"]
    assert events[0] == ("begin", "context")
    # The answer is shown first; giving the run back happens right after.
    assert events.index("delivered") < events.index("closed")
    assert {"context", "run_ready", "asked", "first_words", "delivered"} <= {
        key.removesuffix("_ms") for key in job.trace.marks
    }


def test_a_failed_context_read_still_closes_the_run_it_opened(monkeypatch):
    from aedrova.desktop.dot_analysis import QueryJob

    events = []

    def begin(self, *args, **kwargs):
        time.sleep(0.05)
        events.append("began")
        return _access()

    def broken(*args):
        raise PermissionError("You no longer have access to this workspace.")

    service = SimpleNamespace(
        user=SimpleNamespace(id="u"),
        context_snapshot=broken,
        realtime_credentials=lambda: ("", "", "token", "u"),
        close_context=lambda: None,
    )
    monkeypatch.setattr(ManagedClient, "begin", begin)
    monkeypatch.setattr(ManagedClient, "close", lambda self: events.append("closed"))
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.application_ai_origin", lambda: "https://a.test"
    )
    job = QueryJob(service, "w", "c", "what changed", "codex", model=("codex", "auto"))
    results = []
    job.signals.finished.connect(results.append)
    job.run()
    assert results[0]["error"]
    assert events == ["began", "closed"]


def test_a_sourced_reply_names_its_kind_even_without_a_model_choice(monkeypatch):
    from aedrova.desktop.dot_analysis import QueryJob

    seen = []
    monkeypatch.setattr(ManagedClient, "begin", lambda self, *a, **kw: seen.append(kw))
    job = QueryJob(None, "w", "c", "what did we decide about pricing", "codex")
    job._begin(ManagedClient("https://aedrova.test", "token"))
    assert seen == [{"task_kind": "context"}]


def test_an_older_service_without_context_replies_gets_research(monkeypatch):
    sent = []

    def request_run(self, body, cancelled=None):
        sent.append(body["task_kind"])
        if body["task_kind"] == "context":
            raise ServiceRefused("Some request fields are invalid. Check your input.", 422)
        return {
            "id": "r" * 24,
            "token": "t" * 40,
            "provider": "codex",
            "model": "or-openai.gpt-6.2-sol",
            "base_url": "https://aedrova.test/gateway/codex/v1",
            "limits": {},
            "model_capabilities": {},
        }

    monkeypatch.setattr(ManagedClient, "request_run", request_run)
    access = ManagedClient("https://aedrova.test", "token").begin(
        "w", "codex", "request-0000000001", model="auto", task_kind="context"
    )
    assert sent == ["context", "research"] and access.model == "or-openai.gpt-6.2-sol"


def test_a_busy_slot_is_checked_again_soon(monkeypatch):
    attempts, pauses = [], []

    def request(self, path, body=None, **kwargs):
        attempts.append(path)
        if len(attempts) < 3:
            raise ServiceRefused(managed.BUSY_SLOT + " Wait a moment and ask again.", 409)
        return {"ok": True}

    monkeypatch.setattr(ManagedClient, "request", request)
    monkeypatch.setattr(managed.time, "sleep", pauses.append)
    assert ManagedClient("https://aedrova.test", "token").request_run({}) == {"ok": True}
    assert pauses == [0.25, 0.5]


def test_chat_replies_do_not_ask_for_a_written_checklist():
    import inspect

    from aedrova.desktop import dot_analysis

    assert "request_steps(" not in inspect.getsource(dot_analysis.start_analysis)


def test_latency_record_keeps_only_timings(tmp_path, monkeypatch):
    path = tmp_path / "latency.jsonl"
    monkeypatch.setenv("AEDROVA_LATENCY_LOG", str(path))
    trace = latency.Trace("context")
    trace.model = "or-openai.gpt-6.2-sol"
    trace.mark("context")
    trace.mark("context")  # the first time counts
    record = trace.finish()
    saved = json.loads(path.read_text().splitlines()[-1])
    assert saved == record
    assert set(saved) == {"at", "kind", "model", "error", "context_ms", "closed_ms"}
