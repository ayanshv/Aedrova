"""A mention builds in the real folder on an agent branch, and falls back to a copy when unsafe."""

import subprocess

import pytest
from test_connected import setup

from aedrova.agents.checkout import prepare as real_prepare
from aedrova.agents.runtime import LocalRunner
from aedrova.desktop.agent_permissions import key
from aedrova.desktop.builds import start_background_build
from aedrova.desktop.projects import save_binding


def sh(folder, *args):
    return subprocess.run(
        ["git", "-C", str(folder), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def configured(qtbot, tmp_path, monkeypatch, *, mode="full", repo=True, dirty=False):
    window, service = setup(qtbot, tmp_path)
    root = tmp_path / "work" / "project"
    root.mkdir(parents=True)
    (root / "a.txt").write_text("one\n")
    if repo:
        sh(root, "init", "-q", "-b", "main")
        sh(root, "config", "user.name", "Test")
        sh(root, "config", "user.email", "t@example.com")
        sh(root, "add", ".")
        sh(root, "commit", "-qm", "first")
    if dirty:
        (root / "a.txt").write_text("edited by the person\n")
    service.context_page = lambda channel, after: (
        []
        if after
        else [
            {
                "id": "requirement",
                "channel_id": channel,
                "sequence": 1,
                "body": "Build hello.py",
                "parent_id": None,
            }
        ]
    )
    service.attachments_for = lambda _: []
    save_binding(window, {"folder": str(root), "provider": "codex", "background_build": True})
    window.settings.setValue(key(window, window.workspace_id), mode)
    monkeypatch.setattr(
        "aedrova.desktop.builds.prepare",
        lambda source, _: real_prepare(source, tmp_path / "copies"),
    )
    from aedrova.agents import branch

    real_preflight = branch.preflight

    def preflight(folder):
        # Shown with a failing test: why a build fell back to a copy (Windows CI, intermittent).
        reason = real_preflight(folder)
        if reason and repo:
            status = subprocess.run(
                ["git", "-C", str(root), "status", "--porcelain", "--ignored"],
                capture_output=True,
                text=True,
            )
            print("preflight:", reason, repr(status.stdout), repr(status.stderr))
        return reason

    monkeypatch.setattr(branch, "preflight", preflight)
    return window, root


def fake_agent(monkeypatch, seen=None):
    def run(self, provider, project, prompt, *, plan):
        if seen is not None:
            seen.append((plan, project, self.run_dir))
        if plan:
            return "Add hello.py. Sources: none needed"
        (project / "hello.py").write_text("hello = True\n")
        self.observe_command("pytest", "1 passed", 0)
        return "Implemented hello.py"

    monkeypatch.setattr(LocalRunner, "run", run)


@pytest.mark.usefixtures("agent_decides_to_build")
def test_build_edits_real_folder_on_agent_branch(qtbot, tmp_path, monkeypatch):
    window, root = configured(qtbot, tmp_path, monkeypatch)
    seen = []
    fake_agent(monkeypatch, seen)
    assert start_background_build(window, "Add hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.successful_build, timeout=10000)
    assert dialog.project == root.resolve()
    assert (root / "hello.py").exists()
    assert sh(root, "rev-parse", "--abbrev-ref", "HEAD") == "aedrova/add-hello"
    assert "hello.py" in sh(root, "show", "--stat", "--format=", "HEAD")
    assert sh(root, "rev-parse", "main") != sh(root, "rev-parse", "HEAD")
    assert sh(root, "status", "--porcelain") == ""
    assert not (root.parent / "workspace-context.jsonl").exists()
    building = [s for s in seen if not s[0]][0]
    assert building[2] is not None and building[2] != root.parent


@pytest.mark.usefixtures("agent_decides_to_build")
def test_planning_never_creates_a_branch(qtbot, tmp_path, monkeypatch):
    window, root = configured(qtbot, tmp_path, monkeypatch)
    branches_during_plan = []

    def run(self, provider, project, prompt, *, plan):
        if plan:
            branches_during_plan.append(sh(root, "rev-parse", "--abbrev-ref", "HEAD"))
            return "Add hello.py. Sources: none needed"
        (project / "hello.py").write_text("x = 1\n")
        return "Implemented hello.py"

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: window.build_dialog.review_available, timeout=10000)
    assert branches_during_plan == ["main"]


@pytest.mark.usefixtures("agent_decides_to_build")
def test_dirty_folder_falls_back_to_a_copy_and_leaves_the_persons_edits_alone(
    qtbot, tmp_path, monkeypatch
):
    window, root = configured(qtbot, tmp_path, monkeypatch, dirty=True)
    fake_agent(monkeypatch)
    assert start_background_build(window, "Add hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.successful_build, timeout=10000)
    assert dialog.project != root.resolve()
    assert not (root / "hello.py").exists()
    assert (root / "a.txt").read_text() == "edited by the person\n"
    assert sh(root, "rev-parse", "--abbrev-ref", "HEAD") == "main"


@pytest.mark.usefixtures("agent_decides_to_build")
def test_folder_that_is_not_a_repository_still_builds_in_a_copy(qtbot, tmp_path, monkeypatch):
    window, root = configured(qtbot, tmp_path, monkeypatch, repo=False)
    fake_agent(monkeypatch)
    assert start_background_build(window, "Add hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.successful_build, timeout=10000)
    assert dialog.project != root.resolve()
    assert not (root / "hello.py").exists()


@pytest.mark.usefixtures("agent_decides_to_build")
@pytest.mark.parametrize(("mode", "committed"), [("full", True), ("auto", True), ("ask", False)])
def test_commit_follows_the_agent_allowance(qtbot, tmp_path, monkeypatch, mode, committed):
    window, root = configured(qtbot, tmp_path, monkeypatch, mode=mode)
    fake_agent(monkeypatch)
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: window.build_dialog.successful_build, timeout=10000)
    assert sh(root, "rev-parse", "--abbrev-ref", "HEAD") == "aedrova/add-hello"
    status = sh(root, "status", "--porcelain")
    assert (status == "") is committed
    if not committed:
        assert "hello.py" in status


@pytest.mark.usefixtures("agent_decides_to_build")
def test_branch_reply_says_where_the_work_is_and_offers_no_apply_card(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.agent_components import DeliveryCard

    window, root = configured(qtbot, tmp_path, monkeypatch, mode="auto")
    fake_agent(monkeypatch)
    replies = []
    original = type(window).finish_agent_response

    def record(self, workspace, text, **kwargs):
        replies.append((text, kwargs))
        return original(self, workspace, text, **kwargs)

    monkeypatch.setattr(type(window), "finish_agent_response", record)
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: window.build_dialog.successful_build, timeout=10000)
    qtbot.waitUntil(lambda: bool(replies), timeout=5000)
    text, kwargs = replies[-1]
    assert "Committed on `aedrova/add-hello`" in text
    assert "switch back to `main`" in text
    assert kwargs.get("open_changes") is None
    assert not window.agent_feed.findChildren(DeliveryCard)
    from aedrova.desktop.agent_components import BranchCard

    cards = window.agent_feed.findChildren(BranchCard)
    assert len(cards) == 1 and cards[0].headline.text() == "Committed on aedrova/add-hello"


@pytest.mark.usefixtures("agent_decides_to_build")
def test_no_branch_card_when_nothing_changed(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.agent_components import BranchCard

    window, root = configured(qtbot, tmp_path, monkeypatch, mode="auto")

    def run(self, provider, project, prompt, *, plan):
        return "Add nothing. Sources: none needed" if plan else "Nothing to do."

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Do nothing")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: not dialog.pending and not dialog.background_transition, timeout=10000)
    assert not window.agent_feed.findChildren(BranchCard)
    assert sh(root, "status", "--porcelain") == ""


@pytest.mark.usefixtures("agent_decides_to_build")
def test_run_tools_are_offered_to_the_build_and_always_shut_down(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.agent_components import ShotsStrip

    window, root = configured(qtbot, tmp_path, monkeypatch)
    shot = tmp_path / "app-1.png"
    from PySide6.QtGui import QImage

    image = QImage(400, 300, QImage.Format.Format_RGB32)
    image.fill(0xFF2E9E6B)
    image.save(str(shot))
    calls = []
    configs = []

    class Controller:
        shots = [str(shot)]

        def shutdown(self):
            calls.append("shutdown")

    class Bridge:
        def stop(self):
            calls.append("stop")

    def start_tools(self):
        self.runner.run_tools = {"command": "x", "args": [], "env": {}}
        return Controller(), Bridge()

    monkeypatch.setattr("aedrova.desktop.builds.BuildJob.start_run_tools", start_tools)

    def run(self, provider, project, prompt, *, plan):
        if not plan:
            configs.append((self.run_tools, prompt))
            (project / "hello.py").write_text("x = 1\n")
        return "Add hello.py. Sources: none needed" if plan else "Built hello.py."

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Add hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.review_available, timeout=10000)
    assert configs and configs[0][0] is not None
    assert "app_start" in configs[0][1] and "Never claim you looked" in configs[0][1]
    assert calls == ["shutdown", "stop"]  # the app never outlives the run
    qtbot.waitUntil(lambda: bool(window.agent_feed.findChildren(ShotsStrip)), timeout=5000)
    assert window.agent_feed.findChildren(ShotsStrip)[0].paths == [str(shot)]


@pytest.mark.usefixtures("agent_decides_to_build")
def test_run_tools_are_shut_down_even_when_the_build_fails(qtbot, tmp_path, monkeypatch):
    window, root = configured(qtbot, tmp_path, monkeypatch)
    calls = []

    class Controller:
        shots = []

        def shutdown(self):
            calls.append("shutdown")

    class Bridge:
        def stop(self):
            calls.append("stop")

    monkeypatch.setattr(
        "aedrova.desktop.builds.BuildJob.start_run_tools", lambda self: (Controller(), Bridge())
    )

    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Add hello.py. Sources: none needed"
        raise RuntimeError("The agent crashed.")

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Add hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: not dialog.pending and not dialog.background_transition, timeout=10000)
    assert calls == ["shutdown", "stop"]
    assert not dialog.successful_build


def fake_tools(monkeypatch):
    class Controller:
        shots = []

        def shutdown(self):
            pass

    class Bridge:
        def stop(self):
            pass

    def start_tools(self):
        self.runner.run_tools = {"command": "x", "args": [], "env": {}}
        return Controller(), Bridge()

    monkeypatch.setattr("aedrova.desktop.builds.BuildJob.start_run_tools", start_tools)


def scripted_builder(monkeypatch, edits_per_round):
    """A fake agent: round 0 is the first build, then one entry per polish round."""
    prompts = []

    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Add hello.py. Sources: none needed"
        number = len(prompts)
        prompts.append(prompt)
        if number < len(edits_per_round) and edits_per_round[number]:
            (project / "hello.py").write_text(f"version = {number}\n")
        self.observe_command("pytest", "1 passed", 0)
        return f"Report {number}"

    monkeypatch.setattr(LocalRunner, "run", run)
    return prompts


@pytest.mark.usefixtures("agent_decides_to_build")
def test_a_first_version_is_polished_until_a_round_changes_nothing(qtbot, tmp_path, monkeypatch):
    window, _root = configured(qtbot, tmp_path, monkeypatch)
    fake_tools(monkeypatch)
    prompts = scripted_builder(monkeypatch, [True, True, False])
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: window.build_dialog.successful_build, timeout=10000)
    assert len(prompts) == 3  # first build, a polish round that fixed things, one that did not
    assert "Polish round" not in prompts[0]
    assert "Polish round 1 of 2" in prompts[1] and "Polish round 2 of 2" in prompts[2]
    assert "Add hello" in prompts[1]


@pytest.mark.usefixtures("agent_decides_to_build")
def test_polishing_never_runs_more_than_the_fixed_number_of_rounds(qtbot, tmp_path, monkeypatch):
    from aedrova.agents import craft

    window, _root = configured(qtbot, tmp_path, monkeypatch)
    fake_tools(monkeypatch)
    prompts = scripted_builder(monkeypatch, [True] * 10)
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: window.build_dialog.successful_build, timeout=10000)
    assert len(prompts) == 1 + craft.POLISH_ROUNDS


@pytest.mark.usefixtures("agent_decides_to_build")
def test_nothing_is_polished_when_the_app_cannot_be_run(qtbot, tmp_path, monkeypatch):
    window, _root = configured(qtbot, tmp_path, monkeypatch)
    monkeypatch.setattr("aedrova.desktop.builds.BuildJob.start_run_tools", lambda self: None)
    prompts = scripted_builder(monkeypatch, [True])
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: window.build_dialog.successful_build, timeout=10000)
    assert len(prompts) == 1


@pytest.mark.usefixtures("agent_decides_to_build")
def test_a_first_build_that_changed_nothing_is_not_polished(qtbot, tmp_path, monkeypatch):
    window, _root = configured(qtbot, tmp_path, monkeypatch)
    fake_tools(monkeypatch)
    prompts = scripted_builder(monkeypatch, [False])
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: bool(prompts), timeout=10000)
    qtbot.waitUntil(lambda: len(prompts) == 2, timeout=10000)
    assert "Continue this same task" in prompts[-1] and "Polish round" not in prompts[-1]


@pytest.mark.usefixtures("agent_decides_to_build")
def test_both_phases_are_told_what_is_installed_on_this_computer(qtbot, tmp_path, monkeypatch):
    window, _root = configured(qtbot, tmp_path, monkeypatch)
    monkeypatch.setattr(
        "aedrova.agents.toolchain.this_computer", lambda: "\nThis computer's tools. MARKER\n"
    )
    prompts = []

    def run(self, provider, project, prompt, *, plan):
        prompts.append((plan, prompt))
        if plan:
            return "Add hello.py. Sources: none needed"
        (project / "hello.py").write_text("x = 1\n")
        return "Built."

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: window.build_dialog.review_available, timeout=10000)
    assert [plan for plan, _ in prompts][:2] == [True, False]
    assert all("This computer's tools. MARKER" in prompt for _, prompt in prompts)


@pytest.mark.usefixtures("agent_decides_to_build")
def test_each_build_phase_says_what_it_is_about_to_do(qtbot, tmp_path, monkeypatch):
    from aedrova.agents import narration

    window, _root = configured(qtbot, tmp_path, monkeypatch)
    said = []
    original = window.agent_event

    def spy(workspace, text, **kwargs):
        if narration.unmark(text) is not None:
            said.append(narration.unmark(text))
        return original(workspace, text, **kwargs)

    monkeypatch.setattr(window, "agent_event", spy)
    fake_agent(monkeypatch)
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: window.build_dialog.review_available, timeout=10000)
    assert any("plan it first" in line for line in said)
    assert any("Building it now" in line for line in said)
    assert [i for i, line in enumerate(said) if "plan it first" in line][0] < [
        i for i, line in enumerate(said) if "Building it now" in line
    ][0]


@pytest.mark.usefixtures("agent_decides_to_build")
def test_both_phases_get_the_project_map(qtbot, tmp_path, monkeypatch):
    window, root = configured(qtbot, tmp_path, monkeypatch)
    (root / "package.json").write_text('{"scripts": {"test": "vitest"}}')
    sh(root, "add", ".")
    sh(root, "commit", "-qm", "node")
    prompts = []

    def run(self, provider, project, prompt, *, plan):
        prompts.append(prompt)
        if plan:
            return "Add hello.py. Sources: none needed"
        (project / "hello.py").write_text("x = 1\n")
        return "Built."

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: window.build_dialog.review_available, timeout=10000)
    assert len(prompts) >= 2
    assert all("Project map" in p and "test: npm test" in p for p in prompts)


@pytest.mark.usefixtures("agent_decides_to_build")
def test_the_build_reply_lists_the_checks_aedrova_saw(qtbot, tmp_path, monkeypatch):
    window, _root = configured(qtbot, tmp_path, monkeypatch)

    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Add hello.py. Sources: none needed"
        (project / "hello.py").write_text("x = 1\n")
        self.observe_command("pytest -q", "1 passed", 0)
        self.observe_command("npm run build", "error", 2)
        return "Built hello.py."

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Add hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.review_available, timeout=10000)
    assert not dialog.successful_build and dialog.verification == "failed"
    text = dialog.response.toPlainText()
    assert "Built hello.py." in text
    # The reply is rendered Markdown, so the code marks are gone from its plain text.
    assert "Tests: pytest -q passed" in text
    assert "Build: npm run build failed (exit 2)" in text


@pytest.mark.usefixtures("agent_decides_to_build")
def test_both_phases_get_workspace_tools_and_only_the_build_gets_checkpoints(
    qtbot, tmp_path, monkeypatch
):
    window, _root = configured(qtbot, tmp_path, monkeypatch)
    seen, runners = [], []

    def run(self, provider, project, prompt, *, plan):
        runners.append(self)
        seen.append((plan, self.workspace_tools, "restore_checkpoint" in prompt))
        if plan:
            return "Add hello.py. Sources: none needed"
        (project / "hello.py").write_text("x = 1\n")
        return "Built."

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Add hello")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.review_available, timeout=10000)
    assert seen[0][0] is True and seen[0][2] is False  # planning: no checkpoints
    assert all(checkpoint for plan, _, checkpoint in seen[1:] if not plan)  # every build call
    assert any(not plan for plan, _, _ in seen)
    for _plan, config, _ in seen:
        assert config["args"][-1] in {"aedrova.agents.workspace_mcp", "--workspace-mcp"}
        assert "AEDROVA_WORKSPACE_TOKEN" in config["env"]
    assert all(r.workspace_tools is None for r in runners)  # stopped with each run


@pytest.mark.usefixtures("agent_decides_to_build")
def test_failed_check_repaired_before_commit(qtbot, tmp_path, monkeypatch):
    window, root = configured(qtbot, tmp_path, monkeypatch, mode="auto")
    attempts = []

    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Add hello.py. Sources: none needed"
        attempts.append(prompt)
        repaired = len(attempts) == 2
        (project / "hello.py").write_text(f"hello = {repaired}\n")
        self.observe_command("pytest", "1 passed" if repaired else "failed", 0 if repaired else 1)
        return "Done"

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Add hello")
    qtbot.waitUntil(lambda: window.build_dialog.successful_build, timeout=10000)
    assert len(attempts) == 2 and "failed (exit 1)" in attempts[1]
    assert window.build_dialog.verification == "passed"
    assert sh(root, "show", "HEAD:hello.py") == "hello = True"
