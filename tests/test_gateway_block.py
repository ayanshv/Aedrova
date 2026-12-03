"""A firewall page from the hosting edge must be explained, retried once and remembered."""

import pytest

from aedrova.agents import runtime
from aedrova.agents.ledger import RunLedger
from aedrova.agents.runtime import BuildCancelled

PAGE = (
    'unexpected status 403 Forbidden: <!DOCTYPE html>\n<html lang="en">\n <head>\n '
    '<meta charset="utf-8" />\n <title>Blocked</title>\n <style>@font-face {font-family: '
    '"Roobert";}</style></head><body>Blocked</body></html>, url: '
    "https://example.onrender.com/gateway/codex/v1/responses, cf-ray: a6262bea1eecceb5-SJC"
)


class Access:
    provider = "codex"
    token = "secret-token-value"


def runner(managed=True):
    value = runtime.LocalRunner(lambda text: None)
    value.managed = Access() if managed else None
    return value


def test_the_block_page_is_explained_without_any_html():
    message = str(runner().failure(PAGE))

    assert "<" not in message and "Roobert" not in message
    assert "blocked this request" in message and "403" in message
    assert "a6262bea1eecceb5-SJC" in message  # what the host needs to find the rule


def test_a_block_page_without_a_reference_still_reads_plainly():
    message = str(runner().failure(PAGE.split(", cf-ray")[0]))

    assert "<" not in message and "Reference" not in message


def test_the_same_page_inside_an_event_is_recognised():
    event = {"message": PAGE, "codexErrorInfo": "other"}

    assert "blocked this request" in str(runner().failure(event))


def test_an_ordinary_refusal_still_shows_what_the_service_said():
    message = str(
        runner().failure('unexpected status 403 Forbidden: {"error":"Out of allowance"}, url: x')
    )

    assert "Out of allowance" in message


def test_a_blocked_run_is_tried_once_more(monkeypatch, tmp_path):
    value, said, attempts = runner(), [], []
    value.emit = said.append

    def run(project, prompt, *, plan):
        attempts.append(1)
        if len(attempts) == 1:
            raise value.failure(PAGE)
        return "done"

    monkeypatch.setattr(value, "_run_codex", run)

    assert value.codex(tmp_path, "build", plan=False) == "done"
    assert len(attempts) == 2 and any("Trying once more" in line for line in said)


def test_a_second_block_is_reported_and_not_retried_again(monkeypatch, tmp_path):
    value, attempts = runner(), []

    def run(project, prompt, *, plan):
        attempts.append(1)
        raise value.failure(PAGE)

    monkeypatch.setattr(value, "_run_codex", run)

    with pytest.raises(RuntimeError, match="blocked this request"):
        value.codex(tmp_path, "build", plan=False)
    assert len(attempts) == 2


def test_a_cancelled_run_is_not_retried(monkeypatch, tmp_path):
    value, attempts = runner(), []
    value.cancelled.set()

    def run(project, prompt, *, plan):
        attempts.append(1)
        raise value.failure(PAGE)

    monkeypatch.setattr(value, "_run_codex", run)

    with pytest.raises(BuildCancelled):  # a stopped run reads as cancelled
        value.codex(tmp_path, "build", plan=False)
    assert len(attempts) == 1


def test_the_reason_a_build_stopped_is_kept_on_this_computer(tmp_path):
    ledger = RunLedger(tmp_path)
    run, _ = ledger.enqueue("u", "w", "Add hints", {})

    ledger.set_problem(run, "The AI service blocked this request. " + "x" * 900)

    kept = ledger.rows("u", "w")[0]["problem"]
    assert kept.startswith("The AI service blocked") and len(kept) <= 500


def test_no_other_error_page_ever_shows_its_html():
    message = str(
        runner().failure(
            "unexpected status 502 Bad Gateway: "
            "<html><head><title>502</title></head></html>, url: x"
        )
    )

    assert "<" not in message and "502" in message
