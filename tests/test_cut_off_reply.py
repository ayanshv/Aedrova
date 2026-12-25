"""A reply that hits the service's length limit is carried on in smaller pieces, not failed."""

from types import SimpleNamespace

import pytest

from aedrova.agents import runtime
from aedrova.agents.runtime import LocalRunner

CUT = (
    "{'message': 'stream disconnected before completion: Incomplete response returned, "
    "reason: max_output_tokens', 'codexErrorInfo': 'other'}"
)
DROPPED = "{'message': 'stream disconnected before completion: stream closed before response'}"


@pytest.fixture
def runner(monkeypatch, tmp_path):
    kept = []
    monkeypatch.setattr(runtime, "remember_failure", kept.append)
    runner = LocalRunner(lambda _: None, lambda *_: False)
    runner.managed = SimpleNamespace(token="secret-token", capabilities={"router": True}, limits={})
    runner.session_home, runner.thread_id, runner.kept = tmp_path, "thread", kept
    return runner


def attempts(runner, monkeypatch, *messages, progress=True):
    prompts, left = [], list(messages)

    def once(project, prompt, *, plan):
        prompts.append(prompt)
        if left:
            raise runner.failure(left.pop(0))
        return "Done"

    monkeypatch.setattr(runner, "_run_codex", once)
    monkeypatch.setattr(runner, "made_progress", lambda _: progress)
    return prompts


def test_a_cut_off_reply_carries_on_in_smaller_files(runner, monkeypatch, tmp_path):
    prompts = attempts(runner, monkeypatch, CUT)
    assert runner.codex(tmp_path, "Build", plan=False) == "Done"
    assert len(prompts) == 2 and "too long" in prompts[1] and "smaller" in prompts[1]
    assert runner.resume_thread == "thread"
    assert runner.kept == [CUT]  # the real reason is kept on this computer


def test_it_carries_on_once_even_when_nothing_was_done_yet(runner, monkeypatch, tmp_path):
    prompts = attempts(runner, monkeypatch, CUT, CUT, CUT, progress=False)
    with pytest.raises(RuntimeError, match="longer than the AI service allows"):
        runner.codex(tmp_path, "Build", plan=False)
    assert len(prompts) == 2  # each one costs money, so never a loop


def test_a_dropped_connection_carries_on_too(runner, monkeypatch, tmp_path):
    prompts = attempts(runner, monkeypatch, DROPPED)
    assert runner.codex(tmp_path, "Build", plan=False) == "Done"
    assert len(prompts) == 2 and "too long" not in prompts[1]


def test_a_refusal_is_still_final(runner, monkeypatch, tmp_path):
    refused = 'unexpected status 403 Forbidden: {"error":"Shared AI capacity reached"}, url: x'
    prompts = attempts(runner, monkeypatch, refused)
    with pytest.raises(RuntimeError, match="Shared AI capacity reached"):
        runner.codex(tmp_path, "Build", plan=False)
    assert len(prompts) == 1


@pytest.mark.parametrize("standalone", [True, False])
def test_the_agent_is_told_to_write_in_small_pieces(standalone):
    text = runtime.instructions("x", "/e", plan=False, approved_plan="p", standalone=standalone)
    assert "one file per command" in text and "250 lines" in text
