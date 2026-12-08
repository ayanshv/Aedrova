"""The design brief and the polish rounds that make a build feel finished."""

import subprocess

import pytest

from aedrova.agents import craft


def test_the_brief_sets_a_premium_bar_for_anything_a_person_will_look_at():
    brief = craft.BUILD_BRIEF.lower()
    for need in ("every screen", "empty", "loading", "error", "responsive", "palette", "type"):
        assert need in brief
    assert "existing" in brief  # a project's own design wins over the brief


def test_a_plan_is_told_to_list_every_screen_and_state():
    assert "screen" in craft.PLAN_BRIEF.lower() and "state" in craft.PLAN_BRIEF.lower()


def test_a_polish_round_names_the_request_the_round_and_what_to_do():
    text = craft.polish_prompt("Build an onboarding flow", 1, 2)
    assert "Build an onboarding flow" in text
    assert "round 1 of 2" in text.lower()
    for step in ("app_start", "screenshot", "fix"):
        assert step in text.lower()
    assert "nothing to improve" in text.lower()  # the way to finish early, honestly


def test_the_number_of_polish_rounds_is_small_and_fixed():
    assert 1 <= craft.POLISH_ROUNDS <= 3


@pytest.fixture
def repo(tmp_path):
    def sh(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    sh("init", "-q", "-b", "main")
    sh("config", "user.name", "T")
    sh("config", "user.email", "t@example.com")
    (tmp_path / "a.txt").write_text("one\n")
    sh("add", ".")
    sh("commit", "-qm", "first")
    return tmp_path


def test_the_fingerprint_changes_with_edits_and_new_files_but_not_with_nothing(repo):
    start = craft.fingerprint(repo)
    assert craft.fingerprint(repo) == start
    (repo / "a.txt").write_text("two\n")
    edited = craft.fingerprint(repo)
    assert edited != start
    (repo / "new.txt").write_text("x\n")
    assert craft.fingerprint(repo) != edited


def test_the_agents_instructions_carry_the_brief_for_the_phase(tmp_path):
    from aedrova.agents.runtime import instructions

    context = tmp_path / "context.jsonl"
    planning = instructions("Make an onboarding", context, plan=True)
    building = instructions("Make an onboarding", context, plan=False, approved_plan="Plan")
    assert craft.PLAN_BRIEF in planning and craft.BUILD_BRIEF not in planning
    assert craft.BUILD_BRIEF in building and craft.PLAN_BRIEF not in building
    assert planning.endswith("Make an onboarding") and building.endswith("Make an onboarding")


def test_the_brief_keeps_the_agent_fast_and_off_workaround_tooling():
    brief = craft.BUILD_BRIEF.lower()
    assert "never build your own preview" in brief  # no native windows or compilers to look
    assert "write whole files" in brief  # few large edits, not many small ones
    assert "review the code instead" in craft.polish_prompt("x", 1, 2).lower()
