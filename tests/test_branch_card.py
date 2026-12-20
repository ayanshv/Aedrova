"""The card under a build: what is on the branch, what still needs a click, and Undo."""

import subprocess

import pytest

from aedrova.agents import branch
from aedrova.desktop.agent_components import BranchCard, ShotsStrip, StepChecklist


def sh(folder, *args):
    return subprocess.run(
        ["git", "-C", str(folder), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    sh(root, "init", "-q", "-b", "main")
    sh(root, "config", "user.name", "T")
    sh(root, "config", "user.email", "t@e.c")
    (root / "a.txt").write_text("1\n")
    sh(root, "add", ".")
    sh(root, "commit", "-qm", "first")
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    sh(root, "remote", "add", "origin", str(origin))
    sh(root, "push", "-q", "origin", "main")
    return root


def outcome_for(repo, mode, verification="passed"):
    run = branch.start(repo, "card")
    (repo / "b.txt").write_text("x\ny\n")
    result = branch.settle(run, mode, "Aedrova: card", verification=verification)
    result.update(branch_run=run, commit_message="Aedrova: card", summary=branch.summary(run))
    return run, result


def visible(card):
    return sorted(name for name, control in card.controls.items() if control.isVisibleTo(card))


def test_ask_mode_card_offers_commit_and_undo_only(qtbot, repo):
    _, result = outcome_for(repo, "ask")
    card = BranchCard(result)
    qtbot.addWidget(card)
    assert "Changes are on aedrova/card" in card.headline.text()
    assert "Nothing is committed yet" in card.detail.text()
    assert "1 file changed  +2 −0" in card.detail.text()
    assert visible(card) == ["commit", "undo"]


def test_committing_from_the_card_then_offers_push_and_pull_request(qtbot, repo):
    run, result = outcome_for(repo, "ask")
    card = BranchCard(result)
    qtbot.addWidget(card)
    card.commit_button.click()
    assert card.mode == "busy" and visible(card) == []
    qtbot.waitUntil(lambda: card.committed, timeout=10000)
    assert card.headline.text() == "Committed on aedrova/card"
    assert visible(card) == ["pull_request", "push", "undo"]
    assert sh(repo, "status", "--porcelain") == ""
    assert sh(repo, "log", "-1", "--format=%an") == "Aedrova"


def test_push_from_the_card_publishes_only_the_agent_branch(qtbot, repo, tmp_path):
    run, result = outcome_for(repo, "auto")
    card = BranchCard(result)
    qtbot.addWidget(card)
    assert visible(card) == ["pull_request", "push", "undo"]
    card.push_button.click()
    qtbot.waitUntil(lambda: card.pushed, timeout=10000)
    assert card.headline.text() == "Pushed aedrova/card"
    assert "undo" not in visible(card)  # the remote branch is out of its reach
    origin = tmp_path / "origin.git"
    assert run.branch in sh(origin, "branch", "--list")
    assert sh(origin, "rev-parse", "main") == run.base_commit


def test_pull_request_from_the_card_shows_the_link(qtbot, repo, tmp_path, monkeypatch):
    from test_branch_workspace import fake_gh

    fake_gh(tmp_path, monkeypatch, url="https://github.com/acme/app/pull/9")
    _, result = outcome_for(repo, "auto")
    card = BranchCard(result)
    qtbot.addWidget(card)
    card.pr_button.click()
    qtbot.waitUntil(lambda: bool(card.url), timeout=10000)
    assert card.headline.text() == "Pull request opened"
    assert "pull/9" in card.detail.text()
    assert visible(card) == ["link"]


def test_a_failed_push_keeps_the_card_usable_and_says_why(qtbot, repo):
    sh(repo, "remote", "set-url", "origin", "/nonexistent/remote.git")
    _, result = outcome_for(repo, "auto")
    card = BranchCard(result)
    qtbot.addWidget(card)
    card.push_button.click()
    qtbot.waitUntil(
        lambda: card.mode == "ready" and "could not push" in card.detail.text(), timeout=10000
    )
    assert "remote.git" not in card.detail.text()
    assert not card.pushed and "push" in visible(card)


def test_undo_asks_first_then_deletes_only_the_agent_branch(qtbot, repo):
    run, result = outcome_for(repo, "auto")  # committed, not pushed: Undo is still possible
    card = BranchCard(result)
    qtbot.addWidget(card)
    card.undo_button.click()
    assert card.headline.text() == "Delete aedrova/card?"
    assert "files on main stay as they were" in card.detail.text()
    assert visible(card) == ["confirm", "keep"]
    card.keep_button.click()
    assert card.headline.text() != "Delete aedrova/card?" and "undo" in visible(card)
    card.undo_button.click()
    card.confirm_button.click()
    assert card.headline.text() == "Deleted aedrova/card"
    assert visible(card) == []
    assert sh(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert sh(repo, "branch", "--list", run.branch) == ""
    assert not (repo / "b.txt").exists()


def test_buttons_do_nothing_while_a_step_is_running(qtbot, repo):
    _, result = outcome_for(repo, "ask")
    card = BranchCard(result)
    qtbot.addWidget(card)
    card.mode = "busy"
    card.run_action("commit")
    assert not card.committed and not hasattr(card, "job")


# -- screenshots strip -----------------------------------------------------------------------


def test_screenshots_strip_shows_thumbnails_and_opens_full_size(qtbot, tmp_path, monkeypatch):
    from PySide6.QtGui import QImage

    paths = []
    for index in range(10):
        path = tmp_path / f"s{index}.png"
        image = QImage(800, 600, QImage.Format.Format_RGB32)
        image.fill(0xFF3D74FF)
        image.save(str(path))
        paths.append(path)
    strip = ShotsStrip(paths)
    qtbot.addWidget(strip)
    thumbs = strip.findChildren(type(strip.findChildren(object)[0]).__mro__[0])  # any child
    assert len(strip.paths) == 8  # a long run still fits in one row
    opened = []
    monkeypatch.setattr(ShotsStrip, "open", lambda self, path: opened.append(path))
    from PySide6.QtWidgets import QToolButton

    buttons = strip.findChildren(QToolButton)
    assert len(buttons) == 8 and thumbs
    assert buttons[0].iconSize().width() == ShotsStrip.THUMB
    buttons[2].click()
    assert opened == [str(paths[2])]


def test_a_missing_picture_does_not_break_the_strip(qtbot, tmp_path):
    from PySide6.QtWidgets import QToolButton

    strip = ShotsStrip([tmp_path / "gone.png"])
    qtbot.addWidget(strip)
    assert strip.findChildren(QToolButton)[0].text() == "Screenshot"


# -- the step list -----------------------------------------------------------------------------


def test_step_list_names_the_branch_and_the_running_app():
    steps = StepChecklist()
    for line in [
        "Opening your project folder",
        "Reading the project",
        "Working on branch aedrova/add-hello",
        "Running the app: npm run dev",
        "Screenshot saved: /tmp/app-1.png",
    ]:
        steps.observe(line)
    labels = {step["key"]: step["label"] for step in steps.steps}
    assert steps.flow == "build"
    assert labels["copy"] == "Opening your project"
    assert labels["build"] == "Making changes on aedrova/add-hello"
    assert labels["run"] == "Checking it in a real window"
    assert steps.find("copy")["state"] == "done"


def test_unverified_full_mode_cannot_offer_immediate_publication(qtbot, repo):
    _, result = outcome_for(repo, "full", verification="missing")
    card = BranchCard(result)
    qtbot.addWidget(card)
    assert visible(card) == ["commit", "undo"]
    assert "Nothing is committed yet" in card.detail.text()
