"""A failed included AI run says what really went wrong, without showing private text.

Codex drops or rewrites some of the service's answers. The local relay sees them all.
"""

import http.server
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from aedrova.agents import runtime
from aedrova.agents.flatten_proxy import FlattenProxy
from aedrova.agents.ledger import RunLedger
from aedrova.agents.runtime import CutOff, Dropped, LocalRunner

TOKEN = "t" * 40
CLOSED = (
    "{'message': 'stream disconnected before completion: stream closed', 'codexErrorInfo': 'other'}"
)
BUSY = "{'message': 'We’re currently experiencing high demand.', 'codexErrorInfo': 'serverError'}"
CUT = "{'message': 'stream disconnected before completion: reason: max_output_tokens'}"


def stream(*events):
    lines = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
    return 200, "text/event-stream", lines


CREATED = {"type": "response.created", "response": {"id": "r"}}
DONE = {"type": "response.completed", "response": {"id": "r", "status": "completed"}}


@pytest.fixture
def answered():
    """Send one request through the relay to a service that gives each answer in turn."""
    answers = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            answer = answers.pop(0)
            if answer is None:
                self.connection.close()
                return
            status, kind, text = answer
            data = text.encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    relay = FlattenProxy(f"http://127.0.0.1:{server.server_port}/v1")
    url = relay.start()

    def send(*replies):
        runner = LocalRunner(lambda _: None)
        runner.managed = SimpleNamespace(token=TOKEN, limits={}, capabilities={})
        runner.relay = relay
        for reply in replies:
            answers.append(reply)
            request = urllib.request.Request(
                url + "/responses", b'{"input": []}', {"Content-Type": "application/json"}
            )
            try:
                urllib.request.urlopen(request, timeout=10).read()
            except (urllib.error.HTTPError, OSError, http.client.HTTPException):
                pass
        return runner

    yield send
    relay.stop()
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(
    "text",
    [
        "The provider rejected Test Model (HTTP 429). Check model access.",
        "Managed model connection interrupted. Review partial work before retrying.",
    ],
)
def test_a_reason_sent_inside_the_stream_is_kept(answered, text):
    runner = answered(stream(CREATED, {"error": {"message": text, "type": "provider_error"}}))
    failure = runner.failure(CLOSED)
    assert isinstance(failure, Dropped)  # a kept session can still carry on
    assert text.rstrip(".") in str(failure)


def test_a_server_error_keeps_its_code(answered):
    runner = answered((500, "text/plain", "Traceback: private detail"))
    text = str(runner.failure(BUSY))
    assert "code 500" in text and "private detail" not in text


def test_a_structured_server_error_keeps_its_words(answered):
    body = json.dumps({"error": "The service is temporarily unavailable. Retry shortly."})
    assert "temporarily unavailable" in str(answered((503, "application/json", body)).failure(BUSY))


def test_a_model_error_keeps_its_code_and_never_its_text(answered):
    failed = {
        "type": "response.failed",
        "response": {"error": {"code": "server_error", "message": "private prompt text"}},
    }
    text = str(answered(stream(CREATED, failed)).failure(CLOSED))
    assert "server_error" in text and "private prompt text" not in text


def test_a_reply_stopped_early_says_why(answered):
    stopped = {
        "type": "response.incomplete",
        "response": {"incomplete_details": {"reason": "content_filter"}},
    }
    assert "content_filter" in str(answered(stream(CREATED, stopped)).failure(CLOSED))


def test_a_reply_that_is_too_long_is_still_carried_on(answered):
    stopped = {
        "type": "response.incomplete",
        "response": {"incomplete_details": {"reason": "max_output_tokens"}},
    }
    assert isinstance(answered(stream(CREATED, stopped)).failure(CUT), CutOff)


def test_a_stream_that_just_ends_is_told_apart(answered):
    assert "before the reply was complete" in str(answered(stream(CREATED)).failure(CLOSED))


def test_a_lost_connection_is_told_apart(answered):
    assert "could not be reached" in str(answered(None).failure(CLOSED))


def test_a_reason_never_outlives_the_request_it_belongs_to(answered):
    runner = answered(stream(CREATED), stream(CREATED, DONE))
    assert "before the reply was complete" not in str(runner.failure("Incomplete run"))


def test_a_model_that_says_nothing_is_named_as_that():
    runner = LocalRunner(lambda _: None)
    runner.managed = SimpleNamespace(token=TOKEN)
    assert "ended without a reply" in str(runner.failure("Incomplete run"))


@pytest.mark.parametrize("secret", [TOKEN, "https://example.test/x", "AKIA" + "ABCDEFGHIJKLMNOP"])
def test_a_reason_never_shows_a_token_address_or_credential(answered, secret):
    event = {"error": {"message": f"Refused for {secret} today."}}
    text = str(answered(stream(CREATED, event)).failure(CLOSED))
    assert secret not in text


def test_a_run_left_open_when_the_app_closed_says_so(tmp_path):
    ledger = RunLedger(tmp_path)
    run_id, _ = ledger.enqueue("u", "w", "Build", {})
    ledger.update(run_id, "running")
    ledger.recover()
    row = ledger.rows("u", "w")[0]
    assert row["state"] == "interrupted" and "closed" in row["problem"]


def test_tests_never_write_the_persons_own_failure_record():
    assert not runtime.FAILURE_FOLDER.is_relative_to(Path.home())
