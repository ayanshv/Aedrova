"""A build that outgrows the AI service's request limit is shortened and carries on."""

import http.server
import json
import threading
import urllib.error
import urllib.request

import pytest

from aedrova.agents.context_fit import LIMIT, OVERHEAD, fit, size
from aedrova.agents.flatten_proxy import FlattenProxy


def conversation(steps=12, chars=9000):
    items = [{"type": "message", "role": "user", "content": "Build a premium calculator"}]
    for n in range(steps):
        items.append(
            {
                "type": "function_call",
                "call_id": f"c{n}",
                "name": "exec_command",
                "arguments": json.dumps({"cmd": f"step {n}"}),
            }
        )
        items.append(
            {"type": "function_call_output", "call_id": f"c{n}", "output": f"{n}:" + "x" * chars}
        )
    return {"model": "m", "instructions": "Follow the plan", "input": items}


def test_the_oldest_output_goes_first_and_the_task_and_latest_stay():
    body = conversation()
    small = fit(body, 60_000)
    assert size(small) <= 60_000
    assert small["instructions"] == body["instructions"] and small["input"][0] == body["input"][0]
    assert small["input"][-1] == body["input"][-1]
    assert "again if you need it" in small["input"][2]["output"]
    assert [i.get("call_id") for i in small["input"]] == [i.get("call_id") for i in body["input"]]


def test_one_enormous_output_and_a_large_patch_still_fit():
    body = conversation(steps=1, chars=900_000)
    body["input"].append(
        {
            "type": "function_call",
            "call_id": "p",
            "name": "apply_patch",
            "arguments": json.dumps({"input": "y" * 300_000}),
        }
    )
    small = fit(body, 60_000)
    assert size(small) <= 60_000
    assert "input" in json.loads(small["input"][-1]["arguments"])


def test_old_screenshots_become_a_note():
    body = conversation(steps=5, chars=10)
    body["input"][2]["output"] = [
        {"type": "input_image", "image_url": "data:image/png;base64," + "A" * 200_000}
    ]
    small = fit(body, 60_000)
    assert size(small) <= 60_000
    assert small["input"][2]["output"][0]["type"] == "input_text"


def test_a_very_long_build_drops_whole_old_steps_and_says_so():
    body = conversation(steps=300, chars=4000)
    body["input"].insert(1, {"type": "reasoning", "encrypted_content": "e" * 500})
    small = fit(body, 60_000)
    assert size(small) <= 60_000
    items = small["input"]
    assert items[0] == body["input"][0] and "left out" in items[1]["content"][0]["text"]
    calls = [i["call_id"] for i in items if i["type"] == "function_call"]
    assert calls == [i["call_id"] for i in items if i["type"] == "function_call_output"]
    assert calls[-1] == "c299" and not any(i["type"] == "reasoning" for i in items)


def test_old_private_reasoning_goes_before_any_step_does():
    body = conversation(steps=6, chars=200)
    for place in (11, 9, 7, 5, 3, 1):
        body["input"].insert(place, {"type": "reasoning", "encrypted_content": "e" * 9000})
    small = fit(body, 40_000)
    assert size(small) <= 40_000
    kinds = [i["type"] for i in small["input"]]
    assert kinds.count("function_call") == 6 and 1 <= kinds.count("reasoning") < 6
    assert small["input"][-1] == body["input"][-1]


def test_a_request_with_room_is_untouched():
    body = conversation(steps=2, chars=20)
    assert fit(body, 60_000) == body


@pytest.fixture
def service():
    """Refuses anything over its limit exactly as the staging service does."""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append(size(body))
            refused = size(body) + 8192 > self.server.limit
            if not refused:
                self.server.accepted.append(body)
            answer = {"error": LIMIT + " Narrow the build."} if refused else {"output": []}
            data = json.dumps(answer).encode()
            self.send_response(403 if refused else 200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.limit, server.seen, server.accepted = 96_000, seen, []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def post(url, body):
    request = urllib.request.Request(
        url + "/responses", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.status


@pytest.mark.parametrize("known", [96_000, 200_000, None])
def test_the_relay_recovers_from_the_limit_and_remembers_it(service, known):
    relay = FlattenProxy(f"http://127.0.0.1:{service.server_port}/v1", limit=known)
    url = relay.start()
    try:
        assert post(url, conversation(steps=30)) == 200
        tries = len(service.seen)
        assert tries >= 2
        assert post(url, conversation(steps=31)) == 200
        assert len(service.seen) == tries + 1  # straight in the second time
        assert service.seen[-1] <= 96_000 - 8192
    finally:
        relay.stop()


def test_a_shortened_history_stays_the_same_from_step_to_step(service):
    """The provider only discounts a request that starts exactly like the one before it."""
    relay = FlattenProxy(f"http://127.0.0.1:{service.server_port}/v1", limit=96_000)
    url = relay.start()
    try:
        for steps in range(30, 36):
            assert post(url, conversation(steps=steps, chars=2500)) == 200
    finally:
        relay.stop()
    sent = [body["input"] for body in service.accepted]
    same = sum(new[: len(old)] == old for old, new in zip(sent, sent[1:], strict=False))
    assert same >= 4


def test_a_request_that_cannot_fit_is_reported_and_does_not_loop(service):
    service.limit = 9000
    relay = FlattenProxy(f"http://127.0.0.1:{service.server_port}/v1", limit=9000 + OVERHEAD)
    url = relay.start()
    try:
        with pytest.raises(urllib.error.HTTPError) as refusal:
            post(url, {**conversation(), "instructions": "z" * 50_000})
        assert refusal.value.code == 403 and LIMIT in refusal.value.read().decode()
        assert len(service.seen) <= 5
    finally:
        relay.stop()
