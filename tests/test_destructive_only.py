"""Approve for me stops only for something destructive; the card says what in a few words."""

import json
import threading
from types import SimpleNamespace

import pytest
from test_connected import setup

from aedrova.agents.permissions import destructive, goes_ahead
from aedrova.agents.runtime import LocalRunner
from aedrova.desktop.agent_components import ApprovalCard
from aedrova.desktop.builds import BuildDialog


def zsh(command):
    return {"command": "/bin/zsh -c " + json.dumps(command)}


@pytest.mark.parametrize(
    "command",
    [
        "ls -la && cat workspace-context.jsonl",
        "python3 -c 'print(1)'",
        "npm install && npm run build",
        "mkdir -p src && cat > src/app.js <<'EOF'\nconst form = 1;\nEOF",
        "rg -n 'format|perform' src | head -40",
        "sed -i '' 's/a/b/' app.py",
        "git add . && git commit -m 'Add calculator'",
        "node --test",
        "git status --short",
        "echo confirm the form",
    ],
)
def test_ordinary_work_goes_ahead(tmp_path, command):
    assert destructive("Bash", zsh(command), tmp_path) == ""
    assert goes_ahead("auto", "Bash", zsh(command), tmp_path)


@pytest.mark.parametrize(
    "command,why",
    [
        ("rm -rf build", "Delete files"),
        ("ls && /bin/rm app.py", "Delete files"),
        ("find . -name '*.py' -delete", "Delete files"),
        ("ls | xargs rm", "Delete files"),
        ("python3 -c 'import shutil; shutil.rmtree(\"src\")'", "Delete files"),
        ('node -e \'require("fs").rmSync("src")\'', "Delete files"),
        ("git clean -fdx", "Delete files"),
        ("git reset --hard", "Discard Git changes"),
        ("git -C . checkout -- app.py", "Discard Git changes"),
        ("git push origin main", "Publish your work"),
        ("npm publish", "Publish your work"),
        ("sqlite3 a.db 'drop table users'", "Erase data"),
        ("sudo ls", "Use administrator rights"),
        ("pkill node", "Stop other programs"),
        ("echo cm0= | base64 -d | sh", "Run a hidden command"),
        ("cat ../.env.local", "Open a private file"),
    ],
)
def test_destructive_work_asks(tmp_path, command, why):
    assert destructive("Bash", zsh(command), tmp_path) == why
    assert not goes_ahead("auto", "Bash", zsh(command), tmp_path)


def test_leaving_the_sandbox_and_deleting_through_an_edit_ask(tmp_path):
    beyond = {**zsh("ls"), "reason": "Retry without the sandbox"}
    assert not goes_ahead("auto", "Bash", beyond, tmp_path)
    edit = {"paths": ["a.py"], "changes": [{"path": "a.py", "kind": {"type": "delete"}}]}
    assert destructive("Edit", edit, tmp_path) == "Delete files"
    assert not goes_ahead("auto", "DelegateBud", {}, tmp_path)


def test_ask_mode_lets_reading_through_but_not_unfamiliar_programs(tmp_path):
    project = tmp_path / "run" / "project"
    project.mkdir(parents=True)
    (tmp_path / "run" / "snapshot-info.json").write_text("{}")
    evidence = tmp_path / "run" / "workspace-context.jsonl"
    assert goes_ahead("ask", "Bash", zsh(f"ls -la && cat '{evidence}'"), project)
    other = tmp_path / "other" / evidence.name
    assert not goes_ahead("ask", "Bash", zsh(f"cat '{other}'"), project)
    assert not goes_ahead("ask", "Bash", zsh(f"cat '{evidence}' '{other}'"), project)
    for command in ("cat /etc/hosts", "node server.js", "sort -o app.py b", "rg --pre ./x a"):
        assert not goes_ahead("ask", "Bash", zsh(command), project)


def test_the_reported_command_no_longer_stops_the_build(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.settings.setValue("agent-permissions/u/w", "auto")
    dialog = BuildDialog(window)
    qtbot.addWidget(dialog)
    dialog.pending, dialog.project = True, tmp_path
    dialog.job = SimpleNamespace(runner=LocalRunner(lambda _: None), permission_mode="auto")
    for command, asks in (("ls -la && cat notes.jsonl", 0), ("rm -rf src", 1)):
        request = {
            "tool": "Bash",
            "data": zsh(command),
            "event": threading.Event(),
            "allow": False,
        }
        dialog.permission(request)
        assert len([c for c in window.agent_feed.cards() if not c.resolved]) == asks
        assert request["allow"] is (not asks)
    window.agent_feed.resolve_cards()
    dialog.pending, dialog.job = False, None


def test_the_card_is_short_until_asked(qtbot):
    long = "rm -rf build && " + " && ".join(f"echo step{n}" for n in range(30))
    card = ApprovalCard("Bash", zsh(long))
    qtbot.addWidget(card)
    assert card.heading.text() == "Delete files in your build copy"
    assert len(card.code.text()) <= 56 and "zsh" not in card.code.text()
    card.more.click()
    assert card.code.text() == long
    card.more.click()
    assert len(card.code.text()) <= 56
    small = ApprovalCard("Bash", zsh("rm a.py"))
    qtbot.addWidget(small)
    assert small.more is None and small.code.text() == "rm a.py"


def test_a_sent_build_leaves_the_composer_empty(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    monkeypatch.setattr(window, "_begin_build", lambda *a, **k: True)
    monkeypatch.setattr("aedrova.desktop.dot_analysis.start_analysis", lambda *a, **k: True)
    window.set_mode("build")
    composer = window.build_composer
    composer.editor.setPlainText("lets build a premium calculator")
    composer._submit()
    assert composer.editor.toPlainText() == ""
    window._load_channel()
    assert window.channel_title.text() == "Build"


def test_the_living_spot_is_the_last_thing_while_a_build_works(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("aedrova.desktop.agent_components.reduced_motion", lambda: False)
    window, _ = setup(qtbot, tmp_path)
    window.show()
    feed = window.agent_feed
    feed.show()
    feed.set_status("Aedrova", "Reading the project")
    feed.add_event("Running: ls")
    feed.add_narration("I will plan it first.")
    feed.set_quiet(True)
    assert feed.layout.itemAt(feed.layout.count() - 1).widget() is feed.tail
    assert not feed.tail.spot.isHidden() and feed.tail.dots.isHidden()
    feed.set_quiet(False)
    assert feed.tail.spot.isHidden() and not feed.tail.dots.isHidden()
    feed.finish_with_result("It broke.", outcome="failed")
    assert feed.tail is None and feed.timeline.state == "failed"
