import json
import threading
from types import SimpleNamespace

import httpx
import pytest

from aedrova.agents import replies, step_plan, turns

TOKEN = "run-token-secret-123"


def _access():
    return SimpleNamespace(
        provider="codex",
        model="gpt-5.3-codex",
        base_url="https://gateway.test/gateway/codex/v1",
        token=TOKEN,
        limits={"output_tokens": 2048},
    )


def _refuse(monkeypatch, body, status=403):
    real = httpx.AsyncClient

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(
            lambda _request: httpx.Response(status, json=body)
        )
        return real(*args, **kwargs)

    monkeypatch.setattr(replies.httpx, "AsyncClient", client)


def _ask():
    return replies.reply(_access(), "build me a calculator", threading.Event())


def test_gateway_refusal_reason_is_shown(monkeypatch):
    reason = (
        "This request exceeds the beta model context limit. Narrow the build or start a fresh run."
    )
    _refuse(monkeypatch, {"error": reason})
    with pytest.raises(RuntimeError) as caught:
        _ask()
    assert str(caught.value) == reason


def test_gateway_refusal_never_echoes_the_token(monkeypatch):
    _refuse(monkeypatch, {"error": "Bad token " + TOKEN})
    with pytest.raises(RuntimeError) as caught:
        _ask()
    assert TOKEN not in str(caught.value)
    assert "could not authorize" in str(caught.value)


def test_gateway_refusal_without_reason_stays_generic(monkeypatch):
    _refuse(monkeypatch, {"detail": "nope"}, status=500)
    with pytest.raises(RuntimeError) as caught:
        _ask()
    assert "could not authorize" in str(caught.value)


BUSY = "This build already has a model request running. Wait before retrying."


def _stream():
    events = [
        {"type": "response.output_text.delta", "delta": "Done."},
        {"type": "response.completed", "response": {"status": "completed"}},
    ]
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events)


def _busy_then(monkeypatch, busy_times):
    calls = []
    real = httpx.AsyncClient

    def answer(_request):
        calls.append(1)
        if busy_times is None or len(calls) <= busy_times:
            return httpx.Response(403, json={"error": BUSY})
        return httpx.Response(200, text=_stream(), headers={"content-type": "text/event-stream"})

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(answer)
        return real(*args, **kwargs)

    monkeypatch.setattr(replies.httpx, "AsyncClient", client)
    monkeypatch.setattr(turns, "POLL_SECONDS", 0.01)
    return calls


def test_reply_waits_its_turn_behind_the_checklist(monkeypatch):
    calls = _busy_then(monkeypatch, 2)
    assert _ask() == "Done."
    assert len(calls) == 3


def test_checklist_never_waits_for_a_turn(monkeypatch):
    calls = _busy_then(monkeypatch, 2)
    with pytest.raises(RuntimeError, match="already has a model request running"):
        replies.reply(_access(), "steps", threading.Event(), wait_for_turn=False)
    assert len(calls) == 1


def test_reply_gives_up_after_the_turn_wait(monkeypatch):
    calls = _busy_then(monkeypatch, None)
    monkeypatch.setattr(turns, "WAIT_SECONDS", 0.05)
    with pytest.raises(RuntimeError, match="already has a model request running"):
        _ask()
    assert len(calls) > 1


def test_step_plan_does_not_wait_for_a_turn(monkeypatch):
    seen = {}

    def fake(*args, **kwargs):
        seen.update(kwargs)
        return "Adding the keypad\nAdding the display"

    monkeypatch.setattr(step_plan, "reply", fake)
    assert step_plan.steps_for(_access(), "build me a calculator", "build", threading.Event())
    assert seen.get("wait_for_turn") is False
