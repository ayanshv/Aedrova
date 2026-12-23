"""The report lists the checks Aedrova saw run, with their real results."""

from aedrova.agents import checks


def result(command, code):
    return {"command": command, "exit_code": code}


def test_commands_are_recognised_by_kind():
    assert checks.kind("pytest -q") == "test"
    assert checks.kind("/bin/zsh -lc 'uv run pytest tests/test_x.py'") == "test"
    assert checks.kind("npm test") == "test"
    assert checks.kind("npm run build") == "build"
    assert checks.kind("npx tsc --noEmit") == "typecheck"
    assert checks.kind("ruff check .") == "lint"
    assert checks.kind("npm run lint") == "lint"
    assert checks.kind("cargo test") == "test"
    assert checks.kind("ls -la") is None
    assert checks.kind("cat package.json") is None
    assert checks.kind("rg pytest") is None


def test_the_report_gives_each_check_its_real_result():
    text = checks.report([result("pytest -q", 0), result("npm run build", 1), result("ls", 0)])
    assert "`pytest -q` passed" in text
    assert "`npm run build` failed (exit 1)" in text
    assert "`ls`" not in text


def test_the_last_run_of_a_command_wins():
    text = checks.report([result("npm run build", 1), result("npm run build", 0)])
    assert "`npm run build` passed" in text
    assert "failed" not in text


def test_a_build_that_changed_files_but_ran_no_checks_says_so():
    assert "No project checks ran" in checks.report([result("ls", 0)], changed=True)
    assert checks.report([], changed=False) == ""


def test_a_command_with_no_exit_code_was_not_run():
    text = checks.report([result("pytest", None)])
    assert "did not run" in text


def test_looking_for_a_tool_is_not_running_a_check():
    assert checks.kind("/bin/zsh -c 'command -v bun; command -v tsc; ls src'") is None
    assert checks.kind("which pytest") is None
    assert checks.kind("printf '%s' \"$PATH\"; npm --version") is None


def test_make_targets_and_file_writes_are_named_correctly():
    assert checks.kind("make test") == "test"
    assert checks.kind("/bin/zsh -c 'make check'") == "test"
    assert checks.kind("make build") == "build"
    writing = "/bin/zsh -c \"cat > tests/test_store.py <<'EOF'\nimport unittest\nEOF\n\""
    assert checks.kind(writing) is None


def test_powershell_and_cmd_wrapped_commands_are_read_like_zsh_ones():
    pwsh = '"C:\\Program Files\\PowerShell\\7\\pwsh.exe" -NoProfile -Command "npm test"'
    assert checks.kind(pwsh) == "test"
    assert checks.kind("powershell.exe -Command 'npx tsc --noEmit'") == "typecheck"
    assert checks.kind('C:\\Windows\\System32\\cmd.exe /c "npm run build"') == "build"
    looking = 'powershell.exe -NoProfile -Command "Select-String -Path *.py -Pattern pytest"'
    assert checks.kind(looking) is None
    assert checks.kind("pwsh -Command 'Get-Content package.json'") is None
    assert checks.kind("pwsh -Command 'Get-Command npm; where.exe tsc'") is None
    text = checks.report([{"command": pwsh, "exit_code": 0}])
    assert "`npm test` passed" in text


def test_probe_commands_never_establish_success():
    for cmd in (
        "pytest --version",
        "pytest --collect-only",
        "make clean",
        "pytest || true",
        "npm test; echo done",
        "echo pytest",
        "git add pytest",
        "pytest --help",
    ):
        assert checks.kind(cmd) is None, cmd


def test_delivery_requires_current_passing_evidence(tmp_path):
    from aedrova.agents.runtime import LocalRunner

    runner = LocalRunner(lambda _: None)
    runner.evidence_project = tmp_path
    records = runner.command_results
    assert checks.assess(tmp_path, records, False) == "unchanged"
    runner.observe_command("ls", "", 0)
    assert checks.assess(tmp_path, records, True) == "missing"
    runner.observe_command("pytest", "", 1)
    for i in range(120):
        runner.observe_command(f"ls {i}", "", 0)
    assert checks.assess(tmp_path, records, True) == "failed"
    runner.observe_command("pytest", "", 0)
    assert checks.assess(tmp_path, records, True) == "passed"
    (tmp_path / "app.py").write_text("new")
    assert checks.assess(tmp_path, records, True) == "stale"
