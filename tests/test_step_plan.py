import threading

import pytest

from aedrova.agents import step_plan


def test_parse_keeps_every_step_in_order_without_bullets():
    text = """1. Reading the onboarding thread
- Comparing the three sign-up screens
* **Drafting a calmer welcome step**
4) Writing the recommendation
"""
    assert step_plan.parse_steps(text) == [
        "Reading the onboarding thread",
        "Comparing the three sign-up screens",
        "Drafting a calmer welcome step",
        "Writing the recommendation",
    ]


def test_parse_is_not_capped_at_a_small_number():
    text = "\n".join(f"Adding part {n}" for n in range(1, 10))
    assert len(step_plan.parse_steps(text)) == 9


def test_parse_drops_prose_duplicates_and_protocol():
    text = (
        "Here is my plan:\nAdding the keypad\nAdding the keypad\n\nAEDROVA_BUILD\n"
        + "x" * 200
        + "\nWiring the arithmetic."
    )
    assert step_plan.parse_steps(text) == ["Adding the keypad", "Wiring the arithmetic"]


def test_parse_returns_nothing_for_a_single_vague_line():
    # One line is not a checklist; the standard steps stay.
    assert step_plan.parse_steps("Working on it") == []


def test_prompt_carries_the_request_and_never_asks_for_an_answer():
    prompt = step_plan.plan_prompt("Create a calculator in this empty project", "build")
    assert "Create a calculator in this empty project" in prompt
    assert "Do not do the work" in prompt
    assert "copy" in prompt  # build plans leave the safety rows to Aedrova


def test_steps_for_uses_included_ai_and_closes_the_run(monkeypatch):
    calls = {}

    class Client:
        def __init__(self, origin, token):
            calls["origin"] = origin

        def begin(self, workspace, provider, request_id):
            calls["begin"] = (workspace, provider)
            return "access"

        def close(self):
            calls["closed"] = True

    def reply(access, prompt, cancelled, emit=None, **options):
        calls["reply"] = (access, options.get("effort"))
        return "Reading the request\nAdding the keypad\nChecking the sums"

    monkeypatch.setattr(step_plan, "ManagedClient", Client)
    monkeypatch.setattr(step_plan, "reply", reply)
    steps = step_plan.steps_for(
        "https://aedrova.test",
        "token",
        "w",
        "codex",
        "Build a calculator",
        "build",
        threading.Event(),
    )
    assert steps == ["Reading the request", "Adding the keypad", "Checking the sums"]
    assert calls["begin"] == ("w", "codex") and calls["closed"]
    assert calls["reply"] == ("access", "low")


@pytest.mark.parametrize("problem", [RuntimeError("down"), TimeoutError()])
def test_steps_for_fails_quietly(monkeypatch, problem):
    class Client:
        def __init__(self, *a):
            pass

        def begin(self, *a):
            raise problem

        def close(self):
            pass

    monkeypatch.setattr(step_plan, "ManagedClient", Client)
    assert step_plan.steps_for("o", "t", "w", "codex", "x", "chat", threading.Event()) == []


def test_steps_for_refuses_credentials(monkeypatch):
    monkeypatch.setattr(step_plan, "ManagedClient", lambda *a: pytest.fail("no call"))
    secret = "use key sk-ant-api03-" + "a" * 90
    assert step_plan.steps_for("o", "t", "w", "codex", secret, "chat", threading.Event()) == []
