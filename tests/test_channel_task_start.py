"""A Bud mentioned in a channel can start a task: it decides, the run closes, then it starts."""

from types import SimpleNamespace

import pytest
from test_bud_brief import bud as bud_row
from test_connected import snapshot

from aedrova.agents import decision
from aedrova.agents.context import WorkspaceContext
from aedrova.agents.managed import BuildAccess, ManagedClient, ServiceRefused
from aedrova.agents.runtime import LocalRunner
from aedrova.dots.tasks import TaskClient

QUESTION = "@Pixel create a new google document with the text hello world"
MENTION = "11111111-1111-4111-8111-111111111111"
LIVE = {**bud_row(), "version": 1}


def test_only_a_bare_marker_starts_a_task():
    assert decision.chose_task("AEDROVA_TASK") and decision.chose_task("`aedrova_task`.")
    for reply in (
        "",
        'The message says "AEDROVA_TASK" somewhere.',
        "AEDROVA_BUILD",
        "AEDROVA_TASK now",
    ):
        assert not decision.chose_task(reply)
    assert not decision.chose_to_build("AEDROVA_TASK")
    assert decision.may_be_marker("AEDROVA_TA") and decision.TASK in decision.MARKERS


def test_the_task_instructions_say_when_to_use_the_marker():
    text = decision.TASK_INSTRUCTIONS
    assert decision.TASK in text and "Question line only" in text
    assert "advice" in text and "later" in text


class Api:
    """A fake service client: features, the Bud's live row and the task route."""

    def __init__(self, *, feature=True, conflicts=0, refusal=None, events=None):
        self.feature, self.conflicts, self.refusal = feature, conflicts, refusal
        self.events = events if events is not None else []
        self.created = []

    def request(self, path, body=None, **_kwargs):
        if path == "/api/buds/features":
            return {"tasks": True, "channel_tasks": self.feature}
        if path.startswith("/api/dots"):
            return {"items": [LIVE]}
        if path == "/api/buds/tasks/channel":
            self.events.append("create")
            self.created.append(body)
            if self.conflicts:
                self.conflicts -= 1
                raise ServiceRefused("That message is still being sent.", 409)
            if self.refusal:
                raise ServiceRefused(self.refusal, 403)
            return {"task": {"id": "t1", "state": "assigned"}}
        raise AssertionError(path)


def run_job(
    monkeypatch, *, api=None, reply="AEDROVA_TASK", prompt_id=MENTION, bud=True, cancel=False
):
    from aedrova.desktop.dot_analysis import QueryJob

    api = api or Api()
    events, prompts, streamed, results = api.events, [], [], []
    service = SimpleNamespace(
        user=SimpleNamespace(id="u"),
        context_snapshot=lambda *a: snapshot(),
        search_context=lambda *_: [],
        recent_context=lambda channel: [],
        attachments_for=lambda _: [],
        realtime_credentials=lambda: ("", "", "token", "u"),
        close_context=lambda: events.append("context closed"),
    )

    def answer(self, provider, project, prompt, **kwargs):
        prompts.append(prompt)
        kwargs["emit"]("AEDROVA_")
        kwargs["emit"](reply)
        return reply

    access = BuildAccess("run-1", "codex", "m", "https://a.test/gateway/codex/v1", "t" * 40, {}, {})
    monkeypatch.setattr(ManagedClient, "begin", lambda self, *a, **kw: access)
    monkeypatch.setattr(ManagedClient, "close", lambda self: events.append("closed"))
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.application_ai_origin", lambda: "https://a.test"
    )
    monkeypatch.setattr("aedrova.desktop.dot_analysis.client", lambda *_: api)
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.retrieve", lambda api, context, *a, **kw: context
    )
    monkeypatch.setattr("aedrova.desktop.dot_analysis.recheck", lambda *a, **kw: None)
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.gather",
        lambda *a, **kw: WorkspaceContext("w", "u", frozenset({"c"}), "", 0, "Aedrova", "codex"),
    )
    monkeypatch.setattr("aedrova.desktop.dot_analysis.TASK_RETRY_SECONDS", 0)
    monkeypatch.setattr(LocalRunner, "answer", answer)
    job = QueryJob(
        service,
        "w",
        "c",
        QUESTION if bud else "what did we decide about pricing",
        "codex",
        bud={"id": LIVE["id"], "name": "Pixel", "version": 1} if bud else None,
        prompt_id=prompt_id,
        model=("codex", "auto"),
    )
    if cancel:
        job.runner.cancelled.set()
    job.signals.reply.connect(streamed.append)
    job.signals.finished.connect(results.append)
    job.run()
    return job, prompts, streamed, results, api


def test_a_bud_in_a_channel_is_offered_the_task_marker_not_the_build_marker(monkeypatch):
    _, prompts, _, _, _ = run_job(monkeypatch, reply="Sure.")
    assert decision.TASK in prompts[0] and decision.INSTRUCTIONS not in prompts[0]


@pytest.mark.parametrize(
    "options",
    [{"api": Api(feature=False)}, {"prompt_id": None}, {"bud": False}],
    ids=["feature off", "mention not saved yet", "the main agent"],
)
def test_without_the_feature_or_a_mention_the_prompt_is_as_before(monkeypatch, options):
    _, prompts, _, _, api = run_job(monkeypatch, reply="Sure.", **options)
    assert decision.TASK not in prompts[0] and decision.NO_BUILDS in prompts[0]


def test_the_marker_is_never_streamed_and_the_task_starts(monkeypatch):
    _, _, streamed, results, api = run_job(monkeypatch)
    assert streamed == [] and results == [{"task": {"id": "t1", "state": "assigned"}}]
    [body] = api.created
    assert body["message"] == MENTION and body["workspace"] == "w" and body["dot"] == LIVE["id"]
    assert set(body) == {"workspace", "dot", "message", "avatar"}


def test_the_run_is_given_back_before_the_task_is_created(monkeypatch):
    _, _, _, _, api = run_job(monkeypatch)
    assert api.events.index("closed") < api.events.index("create")


def test_a_message_still_being_sent_is_retried_three_times_then_shown(monkeypatch):
    _, _, _, results, api = run_job(monkeypatch, api=Api(conflicts=2))
    assert len(api.created) == 3 and results[0]["task"]["id"] == "t1"
    _, _, _, results, api = run_job(monkeypatch, api=Api(conflicts=9))
    assert len(api.created) == 4  # the first try and three retries
    assert results[0]["error"] and "still being sent" in results[0]["text"]
    assert "Pixel couldn’t start this" in results[0]["text"]


def test_a_refusal_is_shown_in_plain_words(monkeypatch):
    _, _, _, results, api = run_job(monkeypatch, api=Api(refusal="You can no longer read this."))
    assert len(api.created) == 1
    assert results == [
        {"text": "Pixel couldn’t start this: You can no longer read this.", "error": True}
    ]


def test_a_stopped_request_starts_nothing(monkeypatch):
    _, _, _, results, api = run_job(monkeypatch, cancel=True)
    assert api.created == []
    assert not results or results[0].get("error")


def test_the_task_client_creates_a_channel_task_and_reads_the_feature():
    api = Api()
    client = TaskClient(api)
    assert (
        client.channel_tasks() is True and TaskClient(Api(feature=False)).channel_tasks() is False
    )
    task = client.create_channel("w", "d", MENTION, {"appearance": "finance"})
    assert task["id"] == "t1"
    assert api.created[0] == {
        "workspace": "w",
        "dot": "d",
        "message": MENTION,
        "avatar": {"appearance": "finance"},
    }
