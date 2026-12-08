"""Always allow: what can be remembered for a project, and what never can."""

import pytest

from aedrova.agents import allow_rules as rules


def bash(command):
    return {"command": command}


def test_a_plain_search_can_be_remembered_by_its_program():
    rule = rules.rule_for("Bash", bash("/bin/zsh -c 'rg --files -g \"src/**\"'"))
    assert rule == {"kind": "command", "segments": [{"program": "rg", "sub": ""}]}


def test_tools_with_subcommands_are_remembered_by_program_and_subcommand():
    rule = rules.rule_for("Bash", bash("/bin/zsh -c 'npm test -- --watch=false'"))
    assert rule["segments"] == [{"program": "npm", "sub": "test"}]


def test_chains_are_remembered_one_segment_at_a_time():
    rule = rules.rule_for("Bash", bash("/bin/zsh -c 'pwd && rg --files | head -n 5'"))
    assert [s["program"] for s in rule["segments"]] == ["pwd", "rg", "head"]


@pytest.mark.parametrize(
    "command",
    [
        "/bin/zsh -c 'curl https://example.com'",
        "/bin/zsh -c 'sudo ls'",
        "/bin/zsh -c 'rm -rf build'",
        "/bin/zsh -c 'cat a > b'",
        "/bin/zsh -c 'echo $(whoami)'",
        "/bin/zsh -c 'echo `id`'",
        "/bin/zsh -c 'python3 -c \"import os\"'",
        "/bin/zsh -c 'node -e \"1\"'",
        "/bin/zsh -c 'git push origin main'",
        "/bin/zsh -c 'git config user.name x'",
        "/bin/zsh -c 'ls; rm x'",
        "",
        "   ",
    ],
)
def test_risky_or_unclear_commands_can_never_be_remembered(command):
    assert rules.rule_for("Bash", bash(command)) is None


def test_edits_inside_the_build_copy_can_be_remembered_as_a_kind():
    assert rules.rule_for("Edit", {"paths": ["/p/a.py"]}) == {"kind": "edit"}


def test_other_tools_cannot_be_remembered():
    assert rules.rule_for("RunApp", {"command": "python3 app.py"}) is None
    assert rules.rule_for("WebFetch", {}) is None


def test_a_remembered_rule_matches_the_same_kind_of_command_only():
    stored = [rules.rule_for("Bash", bash("/bin/zsh -c 'rg --files'"))]
    assert rules.matches(stored, "Bash", bash("/bin/zsh -c 'rg TODO src'"))
    assert not rules.matches(stored, "Bash", bash("/bin/zsh -c 'rg TODO | xargs rm'"))
    assert not rules.matches(stored, "Bash", bash("/bin/zsh -c 'ls'"))
    assert not rules.matches(stored, "Bash", bash("/bin/zsh -c 'rg --files && ls'"))


def test_a_chain_matches_only_when_every_segment_was_allowed():
    stored = [rules.rule_for("Bash", bash("/bin/zsh -c 'pwd && rg --files'"))]
    assert rules.matches(stored, "Bash", bash("/bin/zsh -c 'pwd && rg --files'"))
    assert rules.matches(stored, "Bash", bash("/bin/zsh -c 'rg x && pwd'"))
    assert not rules.matches(stored, "Bash", bash("/bin/zsh -c 'pwd && cat secrets'"))


def test_subcommands_must_match_too():
    stored = [rules.rule_for("Bash", bash("/bin/zsh -c 'npm test'"))]
    assert rules.matches(stored, "Bash", bash("/bin/zsh -c 'npm test -- -u'"))
    assert not rules.matches(stored, "Bash", bash("/bin/zsh -c 'npm publish'"))


def test_a_risky_command_never_matches_even_if_its_shape_was_stored():
    stored = [{"kind": "command", "segments": [{"program": "rm", "sub": ""}]}]
    assert not rules.matches(stored, "Bash", bash("/bin/zsh -c 'rm -rf x'"))


def test_the_edit_rule_matches_edits_inside_the_project_only(tmp_path):
    stored = [{"kind": "edit"}]
    inside = {"paths": [str(tmp_path / "a.py")]}
    assert rules.matches(stored, "Edit", inside, tmp_path)
    assert not rules.matches(stored, "Edit", {"paths": ["/etc/hosts"]}, tmp_path)
    assert not rules.matches(stored, "Edit", {"paths": [str(tmp_path / ".env")]}, tmp_path)
    assert not rules.matches(stored, "Edit", inside)  # no project to check against
    assert not rules.matches(stored, "Bash", bash("/bin/zsh -c 'ls'"), tmp_path)


@pytest.mark.parametrize(
    "command",
    [
        "cat /etc/passwd",
        "cat ../outside.txt",
        "cat ~/.ssh/id_rsa",
        "cat .env",
        "head -n 5 config/.env.local",
        "rg token ~/.aws/credentials",
        "ls /",
    ],
)
def test_a_remembered_reader_never_reaches_outside_the_project_or_at_secrets(tmp_path, command):
    stored = [rules.rule_for("Bash", bash("/bin/zsh -c 'cat README.md'"))]
    stored += [rules.rule_for("Bash", bash("/bin/zsh -c 'ls README.md'"))]
    stored += [rules.rule_for("Bash", bash("/bin/zsh -c 'head README.md'"))]
    stored += [rules.rule_for("Bash", bash("/bin/zsh -c 'rg x'"))]
    assert not rules.matches(stored, "Bash", bash(f"/bin/zsh -c '{command}'"), tmp_path)
    assert rules.matches(stored, "Bash", bash("/bin/zsh -c 'cat README.md'"), tmp_path)


def test_malformed_stored_rules_match_nothing():
    for bad in ([None], [{}], [{"kind": "command"}], ["x"], [{"kind": "command", "segments": 5}]):
        assert not rules.matches(bad, "Bash", bash("/bin/zsh -c 'ls'"))
    assert not rules.matches("not a list", "Bash", bash("/bin/zsh -c 'ls'"))


def test_remembered_rules_are_described_in_plain_words():
    stored = [
        {"kind": "edit"},
        rules.rule_for("Bash", bash("/bin/zsh -c 'npm test'")),
        rules.rule_for("Bash", bash("/bin/zsh -c 'rg --files | head -n 3'")),
    ]
    assert rules.describe_rules(stored) == [
        "Edit files in the build copy",
        "Run npm test",
        "Run rg, head",
    ]
    assert rules.describe_rules([]) == []
    assert rules.describe_rules([{"kind": "unknown"}, None, {"kind": "command"}]) == []


@pytest.mark.parametrize(
    "value",
    [
        "/etc/passwd",
        "\\Windows\\System32",
        "C:\\Users\\me\\.ssh\\id_rsa",
        "c:/temp/x",
        "\\\\server\\share",
    ],
)
def test_paths_that_leave_the_project_on_any_system_count_as_absolute(value):
    assert rules.looks_absolute(value)


@pytest.mark.parametrize("value", ["README.md", "src/app.py", "src\\app.py", "./notes.txt"])
def test_project_paths_do_not_count_as_absolute(value):
    assert not rules.looks_absolute(value)
