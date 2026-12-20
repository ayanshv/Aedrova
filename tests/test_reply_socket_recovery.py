"""Exercise real TCP disconnects with an isolated loopback gateway."""

import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from aedrova.agents.replies import reply


@pytest.mark.parametrize("partial", [False, True])
def test_broken_stream_retries_only_before_visible_text(partial):
    calls = []
    updates = []
    delay = float(os.environ.get("AEDROVA_STREAM_TEST_SECONDS", "0.15"))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            calls.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()

            def send(data):
                self.wfile.write(b"%x\r\n" % len(data) + data + b"\r\n")
                self.wfile.flush()

            if len(calls) == 1 and not partial:
                return
            send(b'data: {"type":"response.output_text.delta","delta":"Hello"}\n\n')
            deadline = time.monotonic() + delay
            while time.monotonic() < deadline:
                send(b": heartbeat\n\n")
                time.sleep(0.05)
            if partial:
                return
            send(b'data: {"type":"response.completed","response":{"status":"completed"}}\n\n')
            send(b"")

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        access = SimpleNamespace(
            provider="codex",
            model="gpt-5.3-codex",
            token="fixture",
            limits={},
            base_url=f"http://127.0.0.1:{server.server_port}",
        )
        try:
            args = (access, "Hello", threading.Event(), updates.append)
            if partial:
                with pytest.raises(RuntimeError):
                    reply(*args, timeout=delay + 10)
                assert len(calls) == 1
            else:
                assert reply(*args, timeout=delay + 10) == "Hello"
                assert len(calls) == 2
            assert updates == ["Hello"]
        finally:
            server.shutdown()
            thread.join()
