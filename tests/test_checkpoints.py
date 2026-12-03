"""The agent can save its progress and go back to it, without touching the person's branch."""

import subprocess

import pytest

from aedrova.agents import branch, checkpoints


def sh(folder, *args):
    return subprocess.run(
        ["git", *args], cwd=folder, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def run(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    sh(root, "init", "-q", "-b", "main")
    sh(root, "config", "user.name", "Test")
    sh(root, "config", "user.email", "t@example.com")
    (root / "app.py").write_text("one\n")
    (root / ".gitignore").write_text("cache/\n")
    sh(root, "add", ".")
    sh(root, "commit", "-qm", "first")
    return branch.start(root, "Add login")


def test_restore_returns_files_to_the_checkpoint_and_removes_later_ones(run):
    root = run.folder
    (root / "app.py").write_text("two\n")
    (root / "login.py").write_text("login\n")
    saved = checkpoints.create(run, "Login form works")
    assert saved["label"] == "Login form works"
    assert set(saved["files"]) >= {"app.py", "login.py"}
    (root / "app.py").write_text("broken\n")
    (root / "extra.py").write_text("later\n")
    (root / "login.py").unlink()
    result = checkpoints.restore(run, saved["id"])
    assert (root / "app.py").read_text() == "two\n"
    assert (root / "login.py").read_text() == "login\n"
    assert not (root / "extra.py").exists()
    assert "extra.py" in result["removed"]


def test_checkpoints_never_move_the_branch_or_the_index(run):
    root = run.folder
    head = sh(root, "rev-parse", "HEAD")
    (root / "app.py").write_text("two\n")
    sh(root, "add", "app.py")
    staged = sh(root, "diff", "--cached", "--name-only")
    checkpoints.create(run, "one")
    assert sh(root, "rev-parse", "HEAD") == head
    assert sh(root, "diff", "--cached", "--name-only") == staged
    assert sh(root, "rev-parse", "--abbrev-ref", "HEAD") == run.branch


def test_secret_and_ignored_files_are_never_saved_or_touched(run):
    root = run.folder
    (root / ".env").write_text("TOKEN=abc\n")
    (root / "cache").mkdir()
    (root / "cache" / "x.bin").write_text("x")
    saved = checkpoints.create(run, "one")
    assert ".env" not in saved["files"]
    assert not any(name.startswith("cache/") for name in saved["files"])
    (root / ".env").write_text("TOKEN=changed\n")
    checkpoints.restore(run, saved["id"])
    assert (root / ".env").read_text() == "TOKEN=changed\n"
    assert (root / "cache" / "x.bin").exists()


def test_listing_shows_this_branchs_checkpoints_in_order(run):
    first = checkpoints.create(run, "first")
    (run.folder / "b.py").write_text("b\n")
    second = checkpoints.create(run, "second")
    rows = checkpoints.listing(run)
    assert [r["id"] for r in rows] == [first["id"], second["id"]]
    assert [r["label"] for r in rows] == ["first", "second"]


def test_a_checkpoint_from_another_branch_cannot_be_restored(run, tmp_path):
    saved = checkpoints.create(run, "mine")
    sh(run.folder, "checkout", "-q", "-b", "aedrova/other")
    other = branch.BranchRun(run.folder, "aedrova/other", run.base_branch, run.base_commit)
    with pytest.raises(ValueError, match="not one of this run"):
        checkpoints.restore(other, saved["id"])
    with pytest.raises(ValueError, match="not one of this run"):
        checkpoints.restore(other, "../../heads/main")


def test_the_persons_own_branch_is_refused(run):
    theirs = branch.BranchRun(run.folder, "main", "main", run.base_commit)
    with pytest.raises(ValueError, match="agent branch"):
        checkpoints.create(theirs, "x")


def test_undoing_the_run_removes_its_checkpoints(run):
    checkpoints.create(run, "one")
    branch.undo(run)
    assert sh(run.folder, "for-each-ref", "refs/aedrova/") == ""


def test_a_nested_git_repository_is_refused_plainly(run):
    inner = run.folder / "web"
    inner.mkdir()
    sh(inner, "init", "-q")
    (inner / "index.js").write_text("x")
    sh(inner, "add", ".")
    sh(inner, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "inner")
    with pytest.raises(ValueError, match="another Git repository"):
        checkpoints.create(run, "one")


def test_files_the_person_ignores_globally_are_left_alone(run, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitignore_global").write_text("*.local\n")
    (home / ".gitconfig").write_text("[core]\n\texcludesFile = ~/.gitignore_global\n")
    monkeypatch.setenv("HOME", str(home))
    saved = checkpoints.create(run, "one")
    (run.folder / "notes.local").write_text("mine")
    result = checkpoints.restore(run, saved["id"])
    assert (run.folder / "notes.local").exists()
    assert "notes.local" not in result["removed"]
