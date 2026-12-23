"""A loopback relay that lets the included AI service carry Aedrova's tool servers.

Codex sends every tool server's tools as one grouped "namespace" tool. The included AI
service accepts only plain function tools and refuses the group, so a build with browser or
run tools failed. This relay sits between Codex and the service on this computer only: it
turns each group into plain functions on the way out, and puts a called tool's group name
back on the way in. Nothing else in the request or the reply changes, and the person's
token passes through untouched; the service still decides what is allowed.
"""

from __future__ import annotations

import http.client
import http.server
import json
import threading
import time
from urllib.parse import urlsplit

from aedrova.agents import edge_safe, turns

SEPARATOR = "__"
HOP_BY_HOP = {"host", "content-length", "connection", "transfer-encoding", "accept-encoding"}


def flatten_request(body):
    """Return the request with groups turned into functions, and how to undo their names."""
    names = {}
    if not isinstance(body, dict):
        return body, names
    tools = []
    for tool in body.get("tools") or []:
        group = tool.get("name") if isinstance(tool, dict) else None
        children = tool.get("tools") if isinstance(tool, dict) else None
        plain = (
            isinstance(group, str)
            and tool.get("type") == "namespace"
            and isinstance(children, list)
            and all(
                isinstance(child, dict) and child.get("type") == "function" for child in children
            )
        )
        if not plain:
            tools.append(tool)  # left as it is, so the service judges it
            continue
        for child in children:
            flat = group + SEPARATOR + child["name"]
            names[flat] = (group, child["name"])
            tools.append({**child, "name": flat})
    flattened = {**body, "tools": tools} if "tools" in body else dict(body)
    history = flattened.get("input")
    if isinstance(history, list):
        flattened["input"] = [flatten_call(item) for item in history]
    return flattened, names


def flatten_call(item):
    if (
        isinstance(item, dict)
        and item.get("type") == "function_call"
        and isinstance(item.get("namespace"), str)
        and isinstance(item.get("name"), str)
    ):
        flat = {key: value for key, value in item.items() if key != "namespace"}
        flat["name"] = item["namespace"] + SEPARATOR + item["name"]
        return flat
    return item


def restore_names(value, names):
    """Give every flattened call in a reply (or a streamed event) its group name back."""
    if not names:
        return value
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            found = (
                names.get(current.get("name")) if current.get("type") == "function_call" else None
            )
            if found:
                current["namespace"], current["name"] = found
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    return value


class Relay(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"  # the reply ends when the connection closes, so streams work

    def do_POST(self):
        upstream = self.server.upstream
        try:
            raw = self.rfile.read(int(self.headers.get("content-length") or 0))
            self.patch = False
            try:
                body, names = flatten_request(json.loads(raw))
                self.patch = self.server.portable and portable_patch(body)
                raw = edge_safe.encode(body)
            except (KeyError, AttributeError, TypeError):
                self.send_error(400)
                return
            except ValueError:
                names = {}  # not JSON: the service will refuse it itself
            headers = {
                key: value for key, value in self.headers.items() if key.lower() not in HOP_BY_HOP
            }
            headers["Content-Length"] = str(len(raw))
            headers["Accept-Encoding"] = "identity"
            connection_class = (
                http.client.HTTPSConnection
                if upstream.scheme == "https"
                else http.client.HTTPConnection
            )
            give_up = time.monotonic() + turns.WAIT_SECONDS
            while True:
                refused = None
                connection = connection_class(upstream.netloc, timeout=900)
                connection.request("POST", self.path, body=raw, headers=headers)
                response = connection.getresponse()
                if response.status != 403 or time.monotonic() >= give_up:
                    break
                refused = response.read()
                try:
                    message = json.loads(refused).get("error")
                except (ValueError, AttributeError):
                    message = None
                if not turns.is_busy(message):
                    break
                # The step checklist holds this run's one request; the build waits its turn.
                connection.close()
                time.sleep(turns.POLL_SECONDS)
            try:
                self.send_response(response.status)
                streaming = "text/event-stream" in (response.getheader("content-type") or "")
                for key, value in response.getheaders():
                    if key.lower() not in HOP_BY_HOP and key.lower() != "content-encoding":
                        self.send_header(key, value)
                if streaming:
                    self.end_headers()
                    self.relay_events(response, names)
                else:
                    # A refusal already read above passes through as it came.
                    payload = response.read() if refused is None else refused
                    try:
                        obj = restore_names(json.loads(payload), names)
                        payload = json.dumps(restore_patch(obj) if self.patch else obj).encode()
                    except ValueError:
                        if self.patch:
                            self.close_connection = True
                            return
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
            finally:
                connection.close()
        except (OSError, http.client.HTTPException):
            self.close_connection = True  # Codex sees a dropped connection and reports it

    def relay_events(self, response, names):
        for line in response:
            if line.startswith(b"data:"):
                try:
                    event = restore_names(json.loads(line[5:]), names)
                    if self.patch:
                        restore_patch(event)
                    line = b"data: " + json.dumps(event).encode() + b"\n"
                except ValueError:
                    if self.patch and line[5:].strip() != b"[DONE]":
                        self.close_connection = True
                        return
            self.wfile.write(line)
            self.wfile.flush()

    def log_message(self, *_args):
        pass  # never write request details anywhere


class FlattenProxy:
    def __init__(self, upstream_base_url, *, portable=False):
        self.portable = portable
        self.upstream_url = upstream_base_url.rstrip("/")
        self.server = None

    def start(self):
        """Begin relaying and return the address Codex should use in place of the service's."""
        parts = urlsplit(self.upstream_url)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Relay)
        self.server.daemon_threads = True
        self.server.upstream = parts
        self.server.portable = self.portable
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.server.server_port}{parts.path}"

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


def portable_patch(body):
    """Express the local patch grammar as a JSON function for Responses-compatible models."""
    if not isinstance(body, dict):
        return False
    found = False
    for tool in body.get("tools") or []:
        if tool.get("type") == "custom" and tool.get("name") == "apply_patch":
            tool.pop("format", None)
            tool.update(
                type="function",
                parameters={
                    "type": "object",
                    "properties": {
                        "input": {
                            "type": "string",
                            "description": "Full patch from *** Begin Patch to *** End Patch.",
                        }
                    },
                    "required": ["input"],
                    "additionalProperties": False,
                },
            )
            found = True
    if not found:
        return False
    for item in body.get("input", []) if isinstance(body.get("input"), list) else []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "custom_tool_call" and item.get("name") == "apply_patch":
            item.update(type="function_call", arguments=json.dumps({"input": item.pop("input")}))
        elif item.get("type") == "custom_tool_call_output":
            item["type"] = "function_call_output"
    return True


def restore_patch(value):
    """Return only complete, validated patch arguments to the existing local tool handler."""
    if not isinstance(value, dict):
        return value
    items = [value.get("item"), *value.get("output", [])]
    if isinstance(value.get("response"), dict):
        items.extend(value["response"].get("output", []))
    for item in items:
        if (
            not isinstance(item, dict)
            or item.get("type") != "function_call"
            or item.get("name") != "apply_patch"
        ):
            continue
        args = item.get("arguments")
        if value.get("type") == "response.output_item.added":
            patch = ""
        else:
            try:
                data = json.loads(args)
            except (TypeError, ValueError):
                data = None
            if (
                not isinstance(data, dict)
                or not isinstance(data.get("input"), str)
                or set(data) != {"input"}
            ):
                raise ValueError("Invalid patch arguments")
            patch = data["input"]
        item.pop("arguments", None)
        item.update(type="custom_tool_call", input=patch)
    return value
