"""A build in an empty folder is planned in one streamed call, on a model it can afford."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from aedrova.agents import new_project
from aedrova.agents.context import WorkspaceContext
from aedrova.agents.routing import CodingAdapter
from aedrova.desktop.builds import BuildJob

ASKED = "Calculator should keep a history of past sums"
PLAN = "A calculator with a history. 1. Build it [message:m1]."
HIDDEN = '\nAEDROVA_REQUESTS [{"title":"Keeps past sums","source":"message:m1"}]'


def context(extra=0):
    lines = [{"channel": "c", "name": "general"}]
    bodies = [ASKED] + [f"Unrelated chatter {n} " + "x" * 900 for n in range(extra)]
    for n, body in enumerate(bodies, 1):
        lines.append(
            {
                "message": {
                    "id": f"m{n}",
                    "channel_id": "c",
                    "sender_id": "sam",
                    "body": body,
                    "created_at": f"2026-12-{1 + n // 60:02}T10:{n % 60:02}:00Z",
                }
            }
        )
    text = "\n".join(json.dumps(line) for line in lines)
    return WorkspaceContext("w", "u", frozenset({"c"}), text, len(bodies), "Aedrova", "codex")


class Client:
    def __init__(self):
        self.asked = []

    def begin(self, *_args, **kwargs):
        self.asked.append(kwargs)
        return SimpleNamespace(
            provider="codex",
            model="or-openai.gpt-6.2-sol",
            limits={"input_tokens": 96_000},
            capabilities={"router": True},
            token="t" * 40,
            base_url="http://127.0.0.1:9",
        )

    def finish(self, *_args, **_kwargs):
        pass

    close = finish


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "calculator"
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=a", "-c", "user.email=a@b.c"]
        + ["commit", "-q", "--allow-empty", "-m", "start"],
        check=True,
    )
    return path


def job_for(folder, monkeypatch, task="the calculator we discussed", choice=None, answers=()):
    job = BuildJob(context(), str(folder), task, "codex", True)
    job.managed_client, job.model_choice = Client(), choice
    job.catalog_version = 1
    prompts, tools, live, done = [], [], [], []
    replies = list(answers) or [PLAN + HIDDEN]

    def answer(_provider, _project, prompt, *, emit=None, **options):
        prompts.append((prompt, options))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        emit("A calculator")
        emit(reply)
        return reply

    monkeypatch.setattr(job.runner, "answer", answer)
    monkeypatch.setattr(
        CodingAdapter, "execute", lambda self, *a, **k: tools.append(a) or PLAN + HIDDEN
    )
    monkeypatch.setattr(job, "start_workspace_tools", lambda *_: None)
    job.signals.live.connect(live.append)
    job.signals.finished.connect(done.append)
    job.run()
    return SimpleNamespace(job=job, prompts=prompts, tools=tools, live=live, result=done[0])


def test_an_empty_folder_is_planned_in_one_call_with_the_chat_in_it(folder, monkeypatch, qtbot):
    ran = job_for(folder, monkeypatch)
    assert ran.result["ok"], ran.result["text"]
    assert len(ran.prompts) == 1 and not ran.tools
    assert ASKED in ran.prompts[0][0] and "message:m1" in ran.prompts[0][0]
    assert "with rg or head" not in ran.prompts[0][0]
    assert ran.result["requests"][0]["message_id"] == "m1"


def test_the_plan_streams_and_never_shows_the_hidden_line(folder, monkeypatch, qtbot):
    ran = job_for(folder, monkeypatch)
    assert ("message", "A calculator") in [(kind, text) for kind, _, text in ran.live]
    assert not any("AEDROVA_" in text for _, _, text in ran.live)
    assert ran.live[-1][0] == "end"


def test_the_plan_runs_on_the_balanced_tier_and_the_build_keeps_its_model(
    folder, monkeypatch, qtbot
):
    ran = job_for(folder, monkeypatch)
    asked = ran.job.managed_client.asked[0]
    assert asked["workflow"] == "reply" and asked["task_kind"] == "context"
    assert ran.result["new_project_model"] == "or-openai.gpt-6.2-sol"


def test_a_model_picked_by_hand_is_never_replaced(folder, monkeypatch, qtbot):
    ran = job_for(folder, monkeypatch, choice=("codex", "or-openai.gpt-6.3-astra"))
    assert ran.job.managed_client.asked[0]["model"] == "or-openai.gpt-6.3-astra"
    assert not ran.result.get("new_project_model")


def test_a_folder_with_code_is_still_inspected(folder, monkeypatch, qtbot):
    (folder / "app.py").write_text("print(1)\n")
    subprocess.run(["git", "-C", str(folder), "add", "."], check=True)
    ran = job_for(folder, monkeypatch)
    assert ran.tools and not ran.prompts
    assert ran.job.managed_client.asked[0]["workflow"] == "build"
    assert not ran.result.get("new_project_model")


@pytest.mark.parametrize(
    "task", ["build a page like https://example.com", "build the dashboard from our Figma file"]
)
def test_a_request_that_needs_tools_keeps_them(folder, monkeypatch, qtbot, task):
    ran = job_for(folder, monkeypatch, task=task)
    assert ran.tools and not ran.prompts


def test_a_wrong_citation_is_corrected_without_tools(folder, monkeypatch, qtbot):
    ran = job_for(folder, monkeypatch, answers=["Plan [message:zzz]", PLAN + HIDDEN])
    assert ran.result["ok"] and len(ran.prompts) == 2 and not ran.tools


def test_running_out_of_reply_room_thinks_less_once(folder, monkeypatch, qtbot):
    full = RuntimeError("AI reached its reply limit. Ask for a shorter answer.")
    ran = job_for(folder, monkeypatch, answers=[full, PLAN + HIDDEN])
    assert ran.result["ok"] and ran.prompts[1][1]["effort"] == "low"


def test_evidence_is_bounded_and_the_matching_message_survives():
    text = new_project.evidence(context(extra=400), "the calculator we discussed")
    assert len(text) <= new_project.ROOM and ASKED in text
    assert "more" in text.splitlines()[-1]


def test_the_build_phase_asks_for_the_planned_model(folder, monkeypatch, qtbot):
    job = BuildJob(context(), str(folder), "x", "codex", False, folder, "Plan", "")
    job.baseline = subprocess.run(
        ["git", "-C", str(folder), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    job.managed_client, job.new_project_model = Client(), "or-openai.gpt-6.2-sol"
    monkeypatch.setattr(CodingAdapter, "execute", lambda *a, **k: "BLOCKED: stop here")
    job.run()
    asked = job.managed_client.asked[0]
    assert asked["model"] == "or-openai.gpt-6.2-sol" and asked["workflow"] == "build"


def build_job(folder, monkeypatch, **flags):
    job = BuildJob(context(), str(folder), "x", "codex", False, folder, "The approved plan", "")
    job.baseline = subprocess.run(
        ["git", "-C", str(folder), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    job.managed_client = Client()
    for name, value in flags.items():
        setattr(job, name, value)
    prompts, started = [], []
    monkeypatch.setattr(
        CodingAdapter,
        "execute",
        lambda self, project, prompt, **k: prompts.append(prompt) or "BLOCKED: stop here",
    )
    monkeypatch.setattr(job, "start_workspace_tools", lambda *_: started.append(1))
    job.run()
    return prompts[0], started


def test_building_a_new_project_does_not_read_the_chat_again(folder, monkeypatch, qtbot):
    prompt, tools = build_job(folder, monkeypatch, new_project=True)
    assert "The approved plan" in prompt and "with rg or head" not in prompt and not tools
    assert "Quality bar" in prompt and "Keep the person informed" in prompt
    full, tools = build_job(folder, monkeypatch)
    assert "with rg or head" in full and tools and len(prompt) < len(full) * 0.75


def test_the_plan_says_the_project_is_new(folder, monkeypatch, qtbot):
    assert job_for(folder, monkeypatch).result["new_project"] is True
    (folder / "app.py").write_text("x = 1\n")
    subprocess.run(["git", "-C", str(folder), "add", "."], check=True)
    assert job_for(folder, monkeypatch).result["new_project"] is False


def settings(monkeypatch, tmp_path, capabilities):
    from aedrova.agents import codex_approvals, runtime
    from aedrova.agents.runtime import LocalRunner

    monkeypatch.setattr(runtime, "executable", lambda name: name)  # nothing is started here
    seen = []
    monkeypatch.setattr(
        codex_approvals, "run", lambda runner, *a, command, **k: seen.extend(command) or "done"
    )
    runner = LocalRunner(lambda _: None, lambda *_: False)
    runner.managed = SimpleNamespace(**vars(Client().begin()))
    runner.managed.capabilities = capabilities
    runner.permission_mode, runner.web_search = "auto", True
    runner._run_codex_on(tmp_path, "Build", plan=False)
    values = {}
    for flag, value in zip(seen, seen[1:], strict=False):
        if flag == "-c":  # the last one wins, as it does in Codex
            values[value.partition("=")[0]] = value.partition("=")[2]
    return values


def test_a_build_request_carries_no_personal_skills_or_repeated_rules(monkeypatch, tmp_path):
    values = settings(monkeypatch, tmp_path, {"router": True})
    assert values["skills.include_instructions"] == "false"
    assert values["include_environment_context"] == "false"


def test_a_kept_conversation_adds_no_goal_tools_to_every_step(monkeypatch, tmp_path):
    assert settings(monkeypatch, tmp_path, {"router": True})["features.goals"] == "false"


def test_search_is_never_offered_to_a_service_that_refuses_it(monkeypatch, tmp_path):
    assert settings(monkeypatch, tmp_path, {"router": True})["web_search"] == '"disabled"'
    assert settings(monkeypatch, tmp_path, {})["web_search"] == '"live"'


@pytest.mark.parametrize("standalone", [True, False])
def test_the_agent_is_told_how_to_write_files(standalone):
    from aedrova.agents.runtime import instructions

    text = instructions("x", "/tmp/evidence", plan=False, approved_plan="p", standalone=standalone)
    assert "no apply_patch program" in text
