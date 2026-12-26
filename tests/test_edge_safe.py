import json
import threading
from types import SimpleNamespace

import httpx
import pytest

from aedrova.agents import edge_safe, replies

TOKEN = "run-token-secret-123"
# What the hosting's firewall reads as an attack when it finds it in a request body.
SQL = "run this migration; DROP TABLE users;"
TRAVERSAL = "read ../../../etc/passwd"
PROMPT = {
    "input": f"{SQL}\n{TRAVERSAL}\nprint('hi') < 3 && x | y",
    "max_output_tokens": 2048,
    "temperature": 0.5,
    "stream": True,
    "tools": [],
    "note": 'quotes " and \\ backslashes and ünïcode ✓',
}


def test_the_body_means_the_same_after_encoding():
    assert json.loads(edge_safe.encode(PROMPT)) == PROMPT


def test_nothing_a_firewall_scans_for_is_left_in_the_text():
    raw = edge_safe.encode(PROMPT).decode()
    for pattern in ("; DROP", "../", "/etc/passwd", ";", "&&", "<"):
        assert pattern not in raw
    assert "0.5" in raw  # numbers are not text and stay as they were


@pytest.mark.parametrize("value", [None, 3, 1.25, True, [], {}, "", ["a;b", {"k.e/y": "v"}]])
def test_any_json_value_survives(value):
    assert json.loads(edge_safe.encode(value)) == value


def _access():
    return SimpleNamespace(
        provider="codex",
        model="gpt-5.3-codex",
        base_url="https://gateway.test/gateway/codex/v1",
        token=TOKEN,
        limits={"output_tokens": 2048},
    )


def test_a_reply_sends_no_firewall_triggers_and_the_service_reads_it_unchanged(monkeypatch):
    seen = []
    real = httpx.AsyncClient

    def answer(request):
        seen.append(request)
        events = [
            {"type": "response.output_text.delta", "delta": "Fine."},
            {"type": "response.completed", "response": {"status": "completed"}},
        ]
        text = "".join(f"data: {json.dumps(e)}\n\n" for e in events)
        return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(answer)
        return real(*args, **kwargs)

    monkeypatch.setattr(replies.httpx, "AsyncClient", client)
    prompt = f"summarise {SQL} and {TRAVERSAL}"
    assert replies.reply(_access(), prompt, threading.Event()) == "Fine."
    request = seen[0]
    assert request.headers["content-type"].startswith("application/json")
    raw = request.content.decode()
    assert "; DROP" not in raw and "../" not in raw
    assert prompt in json.loads(raw)["input"]


# A real build ended here: Ctrl+D in a terminal draws two backspaces, and the service refuses
# text that holds one.
TERMINAL = "calc > ^D\b\b\r\nCalculator closed.\r\n"


def test_control_characters_are_spelled_out_in_the_copy_that_is_sent():
    step = {"type": "function_call_output", "call_id": "c1", "output": TERMINAL}
    body = {"input": [step], "tools": []}
    sent = json.loads(edge_safe.encode(body))
    assert sent["input"][0]["output"] == "calc > ^D^H^H\r\nCalculator closed.\r\n"
    assert step["output"] == TERMINAL  # the app's own record keeps what the terminal said


@pytest.mark.parametrize("code", [c for c in range(32) if chr(c) not in "\t\n\r"])
def test_no_control_character_is_sent_and_none_is_lost(code):
    sent = json.loads(edge_safe.encode({"output": f"a{chr(code)}b"}))
    assert sent["output"] == f"a^{chr(code + 64)}b"


def test_a_backspace_never_erases_or_joins_text():
    assert json.loads(edge_safe.encode("key-ab\bcd")) == "key-ab^Hcd"


def test_half_a_character_is_replaced_and_a_whole_one_is_kept():
    assert json.loads(edge_safe.encode(["\ud83d", "\ud83d\ude00", "😀 é\t✓"])) == [
        "\ufffd",
        "😀",
        "😀 é\t✓",
    ]


def test_tool_arguments_stay_valid_json():
    arguments = json.dumps({"session_id": 1, "chars": "\u0004"})
    sent = json.loads(edge_safe.encode({"arguments": arguments}))["arguments"]
    assert json.loads(sent) == {"session_id": 1, "chars": "\u0004"}
