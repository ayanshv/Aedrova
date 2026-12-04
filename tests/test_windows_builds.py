"""Agent builds in the Windows app. The platform is simulated; Codex itself is not run."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from aedrova.agents import runtime, windows_sandbox
from aedrova.agents.checkout import git

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import windows_runtime  # noqa: E402


@pytest.fixture
def windows(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))


def packaged(monkeypatch, tmp_path):
    agents = tmp_path / "agents"
    monkeypatch.setattr(runtime, "__file__", str(agents / "runtime.py"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    for name in windows_runtime.FILES:
        path = agents / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"synthetic")
        path.chmod(0o700)
    return agents


def test_packaged_app_finds_the_bundled_windows_runtime(windows, monkeypatch, tmp_path):
    agents = packaged(monkeypatch, tmp_path)

    assert runtime.executable("codex") == str(agents / "bin/codex.exe")

    (agents / "codex-resources/codex-windows-sandbox-setup.exe").unlink()
    with pytest.raises(ValueError, match="bundled"):
        runtime.executable("codex")


def test_agent_process_gets_windows_variables_but_no_secrets(windows, monkeypatch):
    for name in ("USERPROFILE", "TEMP", "APPDATA", "COMSPEC", "PATHEXT"):
        monkeypatch.setenv(name, "value-" + name)
    monkeypatch.setenv("GITHUB_TOKEN", "synthetic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic")
    # The host's own PATH is passed on; on a Mac runner it holds Homebrew, which Windows has not.
    monkeypatch.setenv("PATH", "C:\\Windows\\System32")

    result = runtime.environment()

    assert result["USERPROFILE"] == "value-USERPROFILE"
    assert {"TEMP", "APPDATA", "COMSPEC", "PATHEXT"} <= set(result)
    assert "GITHUB_TOKEN" not in result and "ANTHROPIC_API_KEY" not in result
    assert "/opt/homebrew/bin" not in result["PATH"]


def test_windows_build_is_sandboxed_and_limited_to_the_project_copy(windows, monkeypatch, tmp_path):
    packaged(monkeypatch, tmp_path)
    home = tmp_path / "home"
    project = home / "builds/one/project"
    project.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("COMSPEC", "cmd.exe")
    seen = {}
    monkeypatch.setattr(
        "aedrova.agents.codex_approvals.run",
        lambda runner, folder, prompt, **kw: seen.update(kw) or "done",
    )
    runner = runtime.LocalRunner(lambda _: None)
    runner.permission_mode = "full"  # the other modes start read-only

    assert runner.run("codex", project, "request", plan=False) == "done"

    settings = dict(
        value.split("=", 1)
        for flag, value in zip(seen["command"], seen["command"][1:], strict=False)
        if flag == "-c"
    )
    assert settings["windows.sandbox"] == '"elevated"'
    # Offline sandbox; the same allowlist as the Mac through Aedrova's proxy on loopback.
    assert settings["permissions.aedrova.network.enabled"] == "false"
    assert 'HTTPS_PROXY="http://127.0.0.1:' in settings["shell_environment_policy.set"]
    files = settings["permissions.aedrova.filesystem"]
    assert json.dumps(str(project.resolve())) + '="write"' in files
    assert json.dumps(str(home.resolve())) + "=" not in files  # no grant on the whole profile
    # Codex's elevated sandbox refuses to start without reading the whole disk (seen on a real
    # Windows runner), so credential folders are denied instead.
    assert '":root"="read"' in files and '":minimal"' not in files
    for private in (".ssh", "AppData/Roaming/GitHub CLI", "AppData/Local/Google/Chrome"):
        assert json.dumps(str(home.resolve() / private)) + '="deny"' in files
    # Per-user Python and Node.js live under AppData, so AppData itself stays readable.
    assert json.dumps(str(home.resolve() / "AppData")) + "=" not in files
    scratch = windows_sandbox.scratch_folder(project)
    assert json.dumps(str(scratch)) + '="write"' in files
    shell = settings["shell_environment_policy.set"]
    assert "TEMP=" + json.dumps(str(scratch)) in shell and 'COMSPEC="cmd.exe"' in shell
    assert "USERPROFILE" not in shell


def test_sandbox_setup_is_kept_between_runs_and_sign_in_is_not(windows):
    with runtime.codex_home("unused") as first:
        home = Path(first)
        (home / ".sandbox").mkdir()
        (home / ".sandbox/setup_marker.json").write_text("{}", encoding="utf-8")
        (home / "cap_sid").write_text("sid", encoding="utf-8")
        (home / "auth.json").write_text("synthetic", encoding="utf-8")
        (home / "sessions").mkdir()

    with runtime.codex_home("unused") as second:
        assert second == first
        # Saved build sessions stay so a stopped build can resume; sign-in and logs go.
        assert sorted(p.name for p in Path(second).iterdir()) == [".sandbox", "cap_sid", "sessions"]


def test_other_platforms_still_use_a_temporary_codex_home(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    with runtime.codex_home("aedrova-test-") as home:
        assert Path(home).is_dir()
    assert not Path(home).exists()


@pytest.mark.parametrize(
    "command",
    [
        "curl.exe https://example.com",
        "C:\\Windows\\System32\\curl.exe x",
        'powershell.exe -Command "iwr https://example.com"',
        'powershell.exe -Command "curl https://example.com"',
        "Invoke-WebRequest https://example.com",
        "$r = (irm https://example.com)",
        "Start-BitsTransfer -Source x",
    ],
)
def test_windows_network_clients_are_rejected_early(windows, command):
    assert runtime.network_command(command)


@pytest.mark.parametrize(
    "command",
    ["python -m pytest", "git diff", "cat curl.txt", "echo 'curling'", "type confirm.txt"],
)
def test_ordinary_windows_commands_are_allowed(windows, command):
    assert not runtime.network_command(command)


def test_sandbox_failure_explains_the_windows_approval(windows):
    runner = runtime.LocalRunner(lambda _: None)
    runner.managed = SimpleNamespace()

    assert str(runner.failure("windows sandbox setup failed")) == windows_sandbox.SETUP_FAILED


def test_a_sandbox_refusal_that_is_not_setup_is_shown_in_codex_words(windows):
    runner = runtime.LocalRunner(lambda _: None)
    runner.managed = SimpleNamespace()
    message = str(
        runner.failure(
            "windows sandbox failed: elevated Windows sandbox requires effective `:root` read"
        )
    )
    assert "administrator" not in message
    assert "requires effective `:root` read" in message and "Nothing was applied" in message


def test_windows_private_folders_name_the_credential_stores_not_all_of_appdata():
    from aedrova.agents.runtime import PRIVATE_HOME_PATHS
    from aedrova.runner.policy import windows_private_paths

    private = windows_private_paths(PRIVATE_HOME_PATHS)
    assert "AppData" not in private and not any(p.startswith("Library/") for p in private)
    assert {".ssh", ".aws", "AppData/Roaming/Microsoft/Credentials"} <= set(private)


def test_missing_git_says_what_to_install(monkeypatch, tmp_path):
    def missing(*args, **kwargs):
        raise FileNotFoundError(2, "No such file", "git")

    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(ValueError, match="Install it from git-scm.com"):
        git(tmp_path, "status")


def test_windows_opens_the_editor_program_directly(windows, monkeypatch, tmp_path):
    from aedrova.desktop import projects

    program = tmp_path / "local/Programs/Microsoft VS Code/Code.exe"
    program.parent.mkdir(parents=True)
    program.write_bytes(b"synthetic")
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path / "files"))
    opened = []
    monkeypatch.setattr(projects.subprocess, "Popen", opened.append)
    window = SimpleNamespace(
        settings=SimpleNamespace(value=lambda key, default: "Visual Studio Code")
    )

    projects.open_editor(window, tmp_path)

    assert opened == [[str(program), str(tmp_path.resolve())]]
    window.settings.value = lambda key, default: "Cursor"
    with pytest.raises(ValueError, match="Install Cursor"):
        projects.open_editor(window, tmp_path)


def test_packaging_accepts_only_the_pinned_runtime_files(monkeypatch, tmp_path):
    for name in windows_runtime.FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    pinned = {n: hashlib.sha256(n.encode()).hexdigest() for n in windows_runtime.FILES}
    monkeypatch.setattr(windows_runtime, "FILES", pinned)
    monkeypatch.setenv("AEDROVA_CODEX_PACKAGE", str(tmp_path))

    assert windows_runtime.locate() == tmp_path

    (tmp_path / "bin/codex.exe").write_bytes(b"something else")
    with pytest.raises(ValueError, match="not the file from the Codex"):
        windows_runtime.locate()


def test_the_finished_build_checks_both_tool_servers_answer(monkeypatch, tmp_path):
    checked = []
    monkeypatch.setattr(windows_runtime, "verify", lambda folder: None)

    class Version:
        stdout = f"codex-cli {windows_runtime.CODEX_VERSION}\n"

    monkeypatch.setattr(windows_runtime.subprocess, "run", lambda *a, **k: Version())
    monkeypatch.setattr(
        windows_runtime,
        "check_tool_server",
        lambda command, name: checked.append((command[-1], name)),
    )
    windows_runtime.check_build(tmp_path)
    assert checked == [
        ("--browser-mcp", "aedrova-browser"),
        ("--run-mcp", "aedrova-run"),
        ("--workspace-mcp", "aedrova-workspace"),
    ]


def test_windows_line_ending_settings_are_kept_so_a_clean_project_stays_clean(
    windows, monkeypatch, tmp_path
):
    """Git for Windows turns core.autocrlf on for everyone. Aedrova ignores the person's Git
    config for safety, and without that one setting a committed CRLF file looked edited, so
    builds fell back to a copy and could commit CRLF text."""
    from aedrova.agents import branch, checkout

    person = tmp_path / "gitconfig"
    person.write_text("[core]\n\tautocrlf = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(person))
    root = tmp_path / "project"
    root.mkdir()
    (root / "a.txt").write_bytes(b"one\r\n")

    def person_git(*args):
        subprocess.run(
            ["git", "-C", str(root), "-c", "user.name=T", "-c", "user.email=t@e", *args],
            check=True,
            capture_output=True,
        )

    person_git("init", "-q", "-b", "main")
    person_git("add", ".")
    person_git("commit", "-qm", "first")
    later = (root / "a.txt").stat().st_mtime + 5
    os.utime(root / "a.txt", (later, later))  # Git now compares the file by content
    checkout.line_endings.cache_clear()
    assert git(root, "status", "--porcelain").strip() == ""
    assert branch.preflight(root) is None


def test_other_platforms_keep_ignoring_the_persons_line_ending_setting(monkeypatch, tmp_path):
    from aedrova.agents import checkout

    monkeypatch.setattr(sys, "platform", "darwin")
    calls = []
    monkeypatch.setattr(checkout, "line_endings", lambda root: calls.append(root) or "true")
    git(tmp_path, "--version")
    assert calls == []


def npm_layout(tmp_path, nested=True):
    prefix = tmp_path / "npm"
    prefix.mkdir()
    shim = prefix / "codex.cmd"
    shim.write_text("@node codex.js %*")
    base = prefix / "node_modules" / "@openai" / "codex"
    if nested:
        base = base / "node_modules" / "@openai" / "codex-win32-x64"
    else:
        base = prefix / "node_modules" / "@openai" / "codex-win32-x64"
    native = base / "vendor" / "x86_64-pc-windows-msvc" / "bin" / "codex.exe"
    native.parent.mkdir(parents=True)
    native.write_bytes(b"MZ")
    return shim, native


@pytest.mark.parametrize("nested", [True, False])
def test_an_npm_installed_codex_runs_its_native_program_not_the_cmd_shim(
    windows, monkeypatch, tmp_path, nested
):
    # cmd.exe caps a command line at 8,191 characters; Aedrova's Codex command is longer.
    shim, native = npm_layout(tmp_path, nested)
    monkeypatch.setattr(runtime.shutil, "which", lambda name: str(shim))
    assert Path(runtime.executable("codex")) == native


def test_a_cmd_shim_without_its_native_program_is_refused_plainly(windows, monkeypatch, tmp_path):
    shim = tmp_path / "codex.cmd"
    shim.write_text("@echo off")
    monkeypatch.setattr(runtime.shutil, "which", lambda name: str(shim))
    with pytest.raises(ValueError, match="native"):
        runtime.executable("codex")
