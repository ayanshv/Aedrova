"""The agent works on its own branch of the real folder, and Aedrova alone commits and pushes."""

import subprocess
import sys
from pathlib import Path

import pytest

from aedrova.agents import branch


def sh(folder, *args):
    return subprocess.run(
        ["git", "-C", str(folder), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "work" / "app"
    root.mkdir(parents=True)
    sh(root, "init", "-q", "-b", "main")
    sh(root, "config", "user.name", "Test")
    sh(root, "config", "user.email", "t@example.com")
    (root / "a.txt").write_text("one\n")
    sh(root, "add", ".")
    sh(root, "commit", "-qm", "first")
    return root


def test_preflight_accepts_clean_repo(repo):
    assert branch.preflight(repo) is None


def test_preflight_rejects_dirty_tree(repo):
    (repo / "a.txt").write_text("changed\n")
    assert "uncommitted" in branch.preflight(repo)


def test_preflight_rejects_untracked_files(repo):
    (repo / "new.txt").write_text("x")
    assert "uncommitted" in branch.preflight(repo)


def test_preflight_rejects_non_repo(tmp_path):
    folder = tmp_path / "plain"
    folder.mkdir()
    assert "Git" in branch.preflight(folder)


def test_preflight_rejects_repo_without_commits(tmp_path):
    folder = tmp_path / "empty"
    folder.mkdir()
    sh(folder, "init", "-q")
    assert branch.preflight(folder) is not None


def test_preflight_rejects_detached_head(repo):
    sh(repo, "checkout", "-q", "--detach")
    assert "branch" in branch.preflight(repo)


def test_preflight_rejects_home_folder():
    assert branch.preflight(Path.home()) is not None


def test_preflight_rejects_subfolder_of_a_repo(repo):
    sub = repo / "pkg"
    sub.mkdir()
    (sub / "b.txt").write_text("b")
    sh(repo, "add", ".")
    sh(repo, "commit", "-qm", "sub")
    assert branch.preflight(sub) is not None


def test_start_creates_branch_from_current_commit(repo):
    base = sh(repo, "rev-parse", "HEAD")
    run = branch.start(repo, "Add a dark mode toggle")
    assert run.branch == "aedrova/add-a-dark-mode-toggle"
    assert run.base_branch == "main"
    assert run.base_commit == base
    assert sh(repo, "rev-parse", "--abbrev-ref", "HEAD") == run.branch


@pytest.mark.parametrize(
    "task",
    [
        "fix/the/thing",
        "Größe ändern 日本語",
        "!!! ???",
        "x" * 500,
        "",
        "  --force  ",
        "a..b",
        "end.",
    ],
)
def test_branch_name_is_valid_for_odd_text(repo, task):
    name = branch.branch_name(task, set())
    assert name.startswith("aedrova/")
    assert len(name) <= 60
    subprocess.run(["git", "check-ref-format", "--branch", name], check=True, capture_output=True)


def test_branch_name_never_reuses_an_existing_branch(repo):
    first = branch.start(repo, "same task")
    sh(repo, "checkout", "-q", "main")
    second = branch.start(repo, "same task")
    assert first.branch == "aedrova/same-task"
    assert second.branch == "aedrova/same-task-2"


def test_commit_records_agent_edits_and_returns_none_when_unchanged(repo):
    run = branch.start(repo, "edit")
    assert branch.commit(run, "Nothing yet") is None
    (repo / "b.txt").write_text("new\n")
    (repo / "a.txt").write_text("two\n")
    digest = branch.commit(run, "Agent edit")
    assert digest == sh(repo, "rev-parse", "HEAD")
    assert sh(repo, "status", "--porcelain") == ""
    assert sh(repo, "log", "-1", "--format=%an") == "Aedrova"
    assert sh(repo, "rev-parse", "main") == run.base_commit


def test_commit_does_not_run_repository_hooks(repo):
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    run = branch.start(repo, "hooks")
    (repo / "c.txt").write_text("c")
    assert branch.commit(run, "x")


def test_undo_returns_to_base_branch_and_deletes_agent_branch(repo):
    run = branch.start(repo, "undo me")
    (repo / "b.txt").write_text("partial\n")
    branch.commit(run, "partial")
    (repo / "c.txt").write_text("uncommitted\n")
    branch.undo(run)
    assert sh(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert sh(repo, "branch", "--list", run.branch) == ""
    assert not (repo / "b.txt").exists()


def test_authority_per_mode():
    assert branch.authority("ask") == branch.Authority(False, "ask", "ask")
    assert branch.authority("auto") == branch.Authority(True, "ask", "ask")
    assert branch.authority("full") == branch.Authority(True, "auto", "auto")
    assert branch.authority("nonsense") == branch.authority("ask")


def test_push_sends_only_the_agent_branch(repo, tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    sh(repo, "remote", "add", "origin", str(origin))
    sh(repo, "push", "-q", "origin", "main")
    run = branch.start(repo, "ship it")
    (repo / "b.txt").write_text("b")
    branch.commit(run, "work")
    branch.push(run)
    remote = sh(origin, "branch", "--list")
    assert run.branch in remote
    assert sh(origin, "rev-parse", "main") == run.base_commit


def test_push_refuses_the_default_branch(repo):
    run = branch.BranchRun(repo, "main", "main", sh(repo, "rev-parse", "HEAD"))
    with pytest.raises(ValueError, match="agent branch"):
        branch.push(run)


def test_push_without_a_remote_explains_itself(repo):
    run = branch.start(repo, "no remote")
    with pytest.raises(ValueError, match="remote"):
        branch.push(run)


def filesystem_table(arguments):
    import tomllib

    text = next(a for a in arguments if a.startswith("permissions.aedrova.filesystem="))
    return tomllib.loads(text)["permissions"]["aedrova"]["filesystem"]


def test_permissions_read_context_from_run_dir_not_the_projects_parent(tmp_path, monkeypatch):
    from aedrova.agents.runtime import codex_permissions

    monkeypatch.setattr("aedrova.agents.runtime.executable", lambda _: str(tmp_path / "codex"))

    project = tmp_path / "docs" / "app"
    project.mkdir(parents=True)
    run_dir = tmp_path / "runs" / "one"
    run_dir.mkdir(parents=True)
    table = filesystem_table(codex_permissions(project, plan=False, run_dir=run_dir))
    assert table[str((run_dir / "workspace-context.jsonl").resolve())] == "read"
    assert str(project.resolve().parent / "workspace-context.jsonl") not in table
    assert table[str(project.resolve())] == "write"
    assert table[str(project.resolve() / ".git")] == "read"


def test_copy_mode_permissions_still_use_the_projects_parent(tmp_path, monkeypatch):
    from aedrova.agents.runtime import codex_permissions

    monkeypatch.setattr("aedrova.agents.runtime.executable", lambda _: str(tmp_path / "codex"))

    project = tmp_path / "copy" / "project"
    project.mkdir(parents=True)
    table = filesystem_table(codex_permissions(project, plan=False))
    assert table[str(project.resolve().parent / "workspace-context.jsonl")] == "read"


def test_windows_scratch_folder_lives_in_the_run_dir_when_given(tmp_path):
    from aedrova.agents import windows_sandbox

    project = tmp_path / "docs" / "app"
    project.mkdir(parents=True)
    run_dir = tmp_path / "runs" / "one"
    assert windows_sandbox.scratch_folder(project, run_dir) == run_dir.resolve() / "scratch"
    assert windows_sandbox.scratch_folder(project) == project.resolve().parent / "app-tmp"


def test_runner_context_file_follows_run_dir(tmp_path):
    from aedrova.agents.runtime import LocalRunner, context_path

    runner = LocalRunner(lambda _: None)
    project = tmp_path / "docs" / "app"
    assert context_path(project, runner.run_dir) == project.parent / "workspace-context.jsonl"
    runner.run_dir = tmp_path / "runs" / "one"
    assert context_path(project, runner.run_dir) == runner.run_dir / "workspace-context.jsonl"


@pytest.fixture
def with_origin(repo, tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    sh(repo, "remote", "add", "origin", str(origin))
    sh(repo, "push", "-q", "origin", "main")
    return repo, origin


def fake_gh(tmp_path, monkeypatch, *, exit_code=0, url="https://github.com/acme/app/pull/7"):
    script = tmp_path / "gh.py"
    args_file = tmp_path / "gh-args"
    script.write_text(
        "import sys\nfrom pathlib import Path\n"
        f"Path({str(args_file)!r}).write_text(' '.join(sys.argv[1:]))\n"
        f"if {exit_code}: sys.exit({exit_code})\n"
        "print('Creating pull request')\n"
        f"print({url!r})\n"
    )
    monkeypatch.setattr("aedrova.delivery.github.gh_path", lambda: str(script))
    original = subprocess.run

    def launch(command, *args, **kwargs):
        if command[0] == str(script):
            command = [sys.executable, *command]
        return original(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", launch)
    return args_file


def test_full_mode_pushes_and_opens_a_pull_request_on_the_agent_branch_only(
    with_origin, tmp_path, monkeypatch
):
    repo, origin = with_origin
    args = fake_gh(tmp_path, monkeypatch)
    run = branch.start(repo, "ship it")
    (repo / "b.txt").write_text("b")
    outcome = branch.settle(run, "full", "Aedrova: ship it", verification="passed")
    assert outcome["pushed"] is True
    assert outcome["pull_request_url"] == "https://github.com/acme/app/pull/7"
    assert outcome["needs_approval"] == []
    assert run.branch in sh(origin, "branch", "--list")
    assert sh(origin, "rev-parse", "main") == run.base_commit
    recorded = args.read_text()
    assert f"--head {run.branch}" in recorded and "--base main" in recorded
    assert "pull request" in outcome["git_note"].lower()


def test_auto_mode_commits_but_asks_before_pushing(with_origin, tmp_path, monkeypatch):
    repo, origin = with_origin
    fake_gh(tmp_path, monkeypatch)
    run = branch.start(repo, "ship it")
    (repo / "b.txt").write_text("b")
    outcome = branch.settle(run, "auto", "Aedrova: ship it", verification="passed")
    assert outcome["commit"]
    assert outcome["pushed"] is False
    assert outcome["needs_approval"] == ["push", "pull_request"]
    assert run.branch not in sh(origin, "branch", "--list")


def test_ask_mode_leaves_changes_uncommitted_and_asks_for_everything(
    with_origin, tmp_path, monkeypatch
):
    repo, _ = with_origin
    run = branch.start(repo, "ship it")
    (repo / "b.txt").write_text("b")
    outcome = branch.settle(run, "ask", "Aedrova: ship it", verification="passed")
    assert outcome["commit"] is None
    assert outcome["needs_approval"] == ["commit", "push", "pull_request"]
    assert "not committed" in outcome["git_note"]


def test_push_failure_is_reported_and_keeps_the_commit(repo, tmp_path, monkeypatch):
    sh(repo, "remote", "add", "origin", str(tmp_path / "missing.git"))
    fake_gh(tmp_path, monkeypatch)
    run = branch.start(repo, "ship it")
    (repo / "b.txt").write_text("b")
    outcome = branch.settle(run, "full", "Aedrova: ship it", verification="passed")
    assert outcome["commit"] and outcome["pushed"] is False
    assert outcome["pull_request_url"] is None
    assert "could not push" in outcome["git_note"]
    assert "missing.git" not in outcome["git_note"]


def test_project_without_a_remote_is_committed_and_says_so(repo, tmp_path, monkeypatch):
    run = branch.start(repo, "local only")
    (repo / "b.txt").write_text("b")
    outcome = branch.settle(run, "full", "Aedrova: local only", verification="passed")
    assert outcome["commit"] and outcome["pushed"] is False
    assert "no Git remote" in outcome["git_note"]


def test_pull_request_failure_keeps_the_push_and_reports_it(with_origin, tmp_path, monkeypatch):
    repo, origin = with_origin
    fake_gh(tmp_path, monkeypatch, exit_code=1)
    run = branch.start(repo, "ship it")
    (repo / "b.txt").write_text("b")
    outcome = branch.settle(run, "full", "Aedrova: ship it", verification="passed")
    assert outcome["pushed"] is True and outcome["pull_request_url"] is None
    assert run.branch in sh(origin, "branch", "--list")
    assert "did not open the pull request" in outcome["git_note"]


def test_nothing_changed_means_nothing_is_published(with_origin, tmp_path, monkeypatch):
    repo, origin = with_origin
    run = branch.start(repo, "noop")
    outcome = branch.settle(run, "full", "Aedrova: noop", verification="passed")
    assert outcome["commit"] is None and outcome["pushed"] is False
    assert outcome["needs_approval"] == []
    assert run.branch not in sh(origin, "branch", "--list")


@pytest.mark.parametrize("state", ["failed", "unknown", "missing", "stale"])
def test_unverified_full_access_keeps_work_local(repo, state):
    run = branch.start(repo, "edit")
    (repo / "change.py").write_text("x = 1")
    result = branch.settle(run, "full", "edit", verification=state)
    assert not result["commit"] and not result["pushed"] and not result["pull_request_url"]
    assert result["needs_approval"] == ["commit", "push", "pull_request"]
