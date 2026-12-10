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


def _serve(monkeypatch, answer):
    seen = []
    real = httpx.AsyncClient

    def handler(request):
        seen.append(request)
        return answer(request)

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(replies.httpx, "AsyncClient", client)
    monkeypatch.setattr(replies, "RETRY_DELAYS", (0, 0))
    return seen


def _ask(prompt="what is the repo looking like"):
    return replies.reply(_access(), prompt, threading.Event())


FIREWALL_PAGE = (
    "<!DOCTYPE html><html><head><title>Attention Required</title></head>"
    "<body>Sorry, you have been blocked. Cloudflare Ray ID: cf-ray: 9a8b7c6d5e4f3a2b-SJC</body>"
    "</html>"
)


def test_a_firewall_page_is_named_with_its_reference(monkeypatch):
    _serve(monkeypatch, lambda _r: httpx.Response(403, text=FIREWALL_PAGE))
    with pytest.raises(RuntimeError) as caught:
        _ask()
    message = str(caught.value)
    assert "hosting blocked this request" in message
    assert "9a8b7c6d5e4f3a2b-SJC" in message
    assert "could not authorize" not in message


@pytest.mark.parametrize(
    "status,expected",
    [
        (401, "was refused without a reason"),
        (403, "was refused without a reason"),
        (429, "busy"),
        (500, "had a problem"),
        (502, "had a problem"),
        (503, "had a problem"),
        (418, "could not answer this time"),
    ],
)
def test_a_refusal_without_a_reason_says_what_kind_it_was(monkeypatch, status, expected):
    _serve(monkeypatch, lambda _r: httpx.Response(status, json={"detail": "nope"}))
    with pytest.raises(RuntimeError) as caught:
        _ask()
    assert expected in str(caught.value)
    assert "Check your team’s plan" not in str(caught.value)


def test_the_service_reason_still_wins_when_it_gives_one(monkeypatch):
    _serve(monkeypatch, lambda _r: httpx.Response(403, json={"error": "Build access expired."}))
    with pytest.raises(RuntimeError, match="Build access expired."):
        _ask()
