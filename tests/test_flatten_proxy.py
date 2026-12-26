import http.server
import json
import threading
import urllib.error
import urllib.request

import pytest

from aedrova.agents import turns
from aedrova.agents.flatten_proxy import FlattenProxy, flatten_request, restore_names


def namespace(name="mcp__aedrova_run", children=("app_start", "app_stop")):
    return {
        "type": "namespace",
        "name": name,
        "description": "Run tools",
        "tools": [
            {
                "type": "function",
                "name": child,
                "description": child,
                "parameters": {"type": "object", "properties": {}},
            }
            for child in children
        ],
    }


def test_namespace_tools_become_plain_functions():
    body = {"tools": [{"type": "function", "name": "exec_command"}, namespace()]}
    flat, names = flatten_request(body)
    assert [tool["type"] for tool in flat["tools"]] == ["function"] * 3
    assert [tool["name"] for tool in flat["tools"]] == [
        "exec_command",
        "mcp__aedrova_run__app_start",
        "mcp__aedrova_run__app_stop",
    ]
    assert names == {
        "mcp__aedrova_run__app_start": ("mcp__aedrova_run", "app_start"),
        "mcp__aedrova_run__app_stop": ("mcp__aedrova_run", "app_stop"),
    }
    assert flat["tools"][1]["parameters"] == {"type": "object", "properties": {}}


def test_hosted_and_unknown_tools_are_left_for_the_service_to_judge():
    body = {
        "tools": [
            {"type": "web_search"},
            {"type": "namespace", "name": "x", "tools": [{"type": "custom", "name": "c"}]},
        ]
    }
    flat, names = flatten_request(body)
    assert flat["tools"] == body["tools"]
    assert names == {}


def test_earlier_calls_in_the_history_are_flattened_too():
    body = {
        "tools": [namespace()],
        "input": [
            {
                "type": "function_call",
                "name": "app_start",
                "namespace": "mcp__aedrova_run",
                "call_id": "c1",
            },
            {"type": "function_call", "name": "exec_command", "call_id": "c2"},
            {"type": "function_call_output", "call_id": "c1", "output": "ok"},
        ],
    }
    flat, _ = flatten_request(body)
    assert flat["input"][0] == {
        "type": "function_call",
        "name": "mcp__aedrova_run__app_start",
        "call_id": "c1",
    }
    assert flat["input"][1]["name"] == "exec_command"


def test_calls_in_a_reply_get_their_group_back():
    names = {"mcp__aedrova_run__app_start": ("mcp__aedrova_run", "app_start")}
    event = {
        "type": "response.output_item.done",
        "item": {"type": "function_call", "name": "mcp__aedrova_run__app_start", "call_id": "c1"},
    }
    restore_names(event, names)
    assert event["item"]["name"] == "app_start"
    assert event["item"]["namespace"] == "mcp__aedrova_run"
    done = {
        "response": {"output": [{"type": "function_call", "name": "mcp__aedrova_run__app_start"}]}
    }
    restore_names(done, names)
    assert done["response"]["output"][0]["namespace"] == "mcp__aedrova_run"


class Upstream(http.server.BaseHTTPRequestHandler):
    seen = []
    raw = []
    mode = "stream"

    def do_POST(self):
        body = self.rfile.read(int(self.headers["content-length"]))
        Upstream.raw.append(body)
        Upstream.seen.append((self.path, dict(self.headers), json.loads(body)))
        if Upstream.mode == "busy" and len(Upstream.seen) == 1:
            self.send_response(403)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": turns.BUSY + " Wait before retrying."}).encode())
            return
        if Upstream.mode == "error":
            self.send_response(403)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error": "nope"}')
            return
        item = {"type": "function_call", "name": "mcp__aedrova_run__app_start", "call_id": "c1"}
        if Upstream.mode == "json":
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"output": [item]}).encode())
            return
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        for event in (
            {"type": "response.created"},
            {"type": "response.output_item.done", "item": item},
        ):
            self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
            self.wfile.flush()

    def log_message(self, *args):
        pass


@pytest.fixture
def proxy():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Upstream.seen, Upstream.raw, Upstream.mode = [], [], "stream"
    running = FlattenProxy(f"http://127.0.0.1:{server.server_port}/api/v1")
    local = running.start()
    yield local
    running.stop()
    server.shutdown()
    server.server_close()


def post(url, body):
    request = urllib.request.Request(
        url + "/responses",
        data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer token-1", "Content-Type": "application/json"},
    )
    return urllib.request.urlopen(request, timeout=10)


def test_the_local_address_keeps_the_service_path(proxy):
    assert proxy.endswith("/api/v1")
    assert proxy.startswith("http://127.0.0.1:")


def test_requests_reach_the_service_flat_with_the_token(proxy):
    post(proxy, {"tools": [namespace()]}).read()
    path, headers, body = Upstream.seen[0]
    assert path == "/api/v1/responses"
    assert headers["Authorization"] == "Bearer token-1"
    assert all(tool["type"] == "function" for tool in body["tools"])


def test_streamed_calls_come_back_with_their_group(proxy):
    text = post(proxy, {"tools": [namespace()]}).read().decode()
    events = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]
    item = events[1]["item"]
    assert (item["name"], item["namespace"]) == ("app_start", "mcp__aedrova_run")


def test_plain_json_replies_are_restored_too(proxy):
    Upstream.mode = "json"
    data = json.loads(post(proxy, {"tools": [namespace()]}).read())
    assert data["output"][0]["namespace"] == "mcp__aedrova_run"


def test_service_errors_pass_through_unchanged(proxy):
    Upstream.mode = "error"
    with pytest.raises(urllib.error.HTTPError) as caught:
        post(proxy, {"tools": []})
    assert caught.value.code == 403
    assert json.loads(caught.value.read()) == {"error": "nope"}


def test_a_busy_run_is_retried_until_its_turn(proxy, monkeypatch):
    monkeypatch.setattr(turns, "POLL_SECONDS", 0.01)
    Upstream.mode = "busy"
    response = post(proxy, {"tools": []})
    assert response.status == 200
    response.read()
    assert len(Upstream.seen) == 2


def test_requests_reach_the_service_without_firewall_triggers(proxy):
    text = "migrate; DROP TABLE users; read ../../../etc/passwd"
    request = urllib.request.Request(
        proxy + "/responses",
        data=json.dumps({"input": text}).encode(),
        headers={"Authorization": "Bearer token-1", "Content-Type": "application/json"},
    )
    urllib.request.urlopen(request, timeout=10).read()
    _path, _headers, body = Upstream.seen[0]
    assert body["input"] == text
    assert b"; DROP" not in Upstream.raw[0] and b"../" not in Upstream.raw[0]


def test_portable_patch_round_trip():
    from aedrova.agents.flatten_proxy import portable_patch, restore_patch

    patch = "*** Begin Patch\n*** Add File: hello.txt\n+hello\n*** End Patch"
    call = {"type": "custom_tool_call", "name": "apply_patch", "input": patch, "call_id": "p1"}
    body = {
        "tools": [{"type": "custom", "name": "apply_patch", "format": {"type": "grammar"}}],
        "input": [dict(call), {"type": "custom_tool_call_output", "call_id": "p1", "output": "ok"}],
    }
    assert portable_patch(body)
    assert body["tools"][0]["type"] == "function"
    assert body["input"][1]["type"] == "function_call_output"
    assert restore_patch({"item": body["input"][0]})["item"] == call
    with pytest.raises(ValueError):
        restore_patch({"item": {"type": "function_call", "name": "apply_patch", "arguments": "{}"}})


def test_terminal_output_with_backspaces_reaches_the_service_as_plain_text(proxy):
    output = "calc > ^D\b\b\r\nCalculator closed.\r\n"
    step = {"type": "function_call_output", "call_id": "c1", "output": output}
    post(proxy, {"input": [step], "tools": []}).read()
    assert Upstream.seen[0][2]["input"][0]["output"] == ("calc > ^D^H^H\r\nCalculator closed.\r\n")
    assert b"\\b" not in Upstream.raw[0] and b"\\u0008" not in Upstream.raw[0]
