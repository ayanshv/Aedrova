"""A passing server hiccup or a busy slot must never reach the person as an error."""

import threading
from types import SimpleNamespace

import httpx
import pytest

from aedrova.agents import managed, replies
from aedrova.agents.managed import ManagedClient, ServiceRefused

TOKEN = "run-token-secret-123"
DONE = (
    'data: {"type":"response.output_text.delta","delta":"Hello"}\n\n'
    'data: {"type":"response.completed","response":{"status":"completed"}}\n\n'
)


def _access():
    return SimpleNamespace(
        provider="codex",
        model="gpt-5.3-codex",
        base_url="https://gateway.test/gateway/codex/v1",
        token=TOKEN,
        limits={"output_tokens": 2048},
    )


def _serve(monkeypatch, answers):
    real, calls = httpx.AsyncClient, []

    def handler(request):
        calls.append(request)
        return answers[min(len(calls), len(answers)) - 1]()

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(replies.httpx, "AsyncClient", client)
    monkeypatch.setattr(replies, "RETRY_DELAYS", (0, 0))
    return calls


def ok():
    return httpx.Response(200, text=DONE, headers={"content-type": "text/event-stream"})


@pytest.mark.parametrize("status", [500, 502, 503, 504, 429])
def test_a_passing_server_error_is_retried_quietly(monkeypatch, status):
    calls = _serve(monkeypatch, [lambda: httpx.Response(status, text="Internal Server Error"), ok])
    assert replies.reply(_access(), "hi", threading.Event()) == "Hello"
    assert len(calls) == 2


def test_a_dropped_connection_is_retried_quietly(monkeypatch):
    def drop():
        raise httpx.ConnectError("reset")

    calls = _serve(monkeypatch, [drop, ok])
    assert replies.reply(_access(), "hi", threading.Event()) == "Hello"
    assert len(calls) == 2


def test_a_refusal_with_a_reason_is_not_retried(monkeypatch):
    calls = _serve(
        monkeypatch, [lambda: httpx.Response(403, json={"error": "Build access expired."})]
    )
    with pytest.raises(RuntimeError, match="Build access expired"):
        replies.reply(_access(), "hi", threading.Event())
    assert len(calls) == 1


def test_a_busy_workspace_waits_for_its_slot(monkeypatch):
    client = ManagedClient("https://aedrova.example", "session")
    tries = []

    def request(*a, **kw):
        tries.append(1)
        if len(tries) < 3:
            raise ServiceRefused(managed.BUSY_SLOT + " Wait a moment and ask again.", 429)
        return {"ok": True}

    monkeypatch.setattr(client, "request", request)
    monkeypatch.setattr(managed, "SLOT_POLL_SECONDS", 0)
    assert client.request_run({"x": 1}) == {"ok": True}
    assert len(tries) == 3


def test_closing_a_run_is_retried_so_its_slot_is_not_held(monkeypatch):
    client = ManagedClient("https://aedrova.example", "session")
    client._run_id = "run"
    tries = []

    def request(*a, **kw):
        tries.append(a[0])
        if len(tries) == 1:
            raise RuntimeError("Could not reach Aedrova’s included AI service.")
        return {"ok": True}

    monkeypatch.setattr(client, "request", request)
    monkeypatch.setattr(managed, "CLOSE_RETRY_SECONDS", 0)
    client.close()
    assert tries == ["/api/runs/run/close"] * 2
