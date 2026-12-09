import threading
from types import SimpleNamespace

import httpx
import pytest

from aedrova.agents import replies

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
        "This request exceeds the beta model context limit. "
        "Narrow the build or start a fresh run."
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
