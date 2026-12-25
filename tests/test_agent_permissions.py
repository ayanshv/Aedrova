"""Execution permission gates, scoped persistence and real stdio request/reply tests."""

import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox
from test_connected import setup

from aedrova.agents.permissions import automatic, normalize, routine_in_copy
from aedrova.agents.runtime import LocalRunner
from aedrova.desktop.agent_permissions import FullAccessDialog, change, mode, sync
from aedrova.desktop.builds import BuildDialog


@pytest.mark.parametrize("value", [None, "unknown", [], {}, 1])
def test_invalid_modes_fail_closed(value):
    assert normalize(value) == "ask"


@pytest.mark.parametrize(
    "command,allowed",
    [
        ("python -m pytest -q tests/test_feature.py", True),
        ("pytest -x", True),
        ("python -c 'print(1)'", False),
        ("pytest -p external", False),
        ("pytest ../../outside", False),
        ("pytest; curl example.com", False),
        ("$(curl example.com)", False),
    ],
)
def test_auto_command_review(tmp_path, command, allowed):
    assert automatic("Bash", {"command": command}, tmp_path) is allowed


def test_auto_edit_review_blocks_escape_and_secrets(tmp_path):
    assert automatic("Write", {"file_path": "app.py"}, tmp_path)
    assert not automatic("Write", {"file_path": "../secret.py"}, tmp_path)
    assert not automatic("Edit", {"paths": ["app.py", ".env"]}, tmp_path)
    assert not automatic("Edit", {"paths": []}, tmp_path)


@pytest.mark.parametrize(
    "command,allowed",
    [
        ("/bin/zsh -c 'ls -la'", True),
        ("node --test calculator.test.js", True),
        ("bun test tests/calculator.test.js", True),
        ("node --check ../script.js", False),
        ("node --test --import ./setup.js", False),
        ("/bin/zsh -c 'ls -la && rm -rf .'", False),
        ('apply_patch "*** Begin Patch\n*** Add File: index.html\n+hello\n*** End Patch"', True),
        ('apply_patch "*** Begin Patch\n*** Delete File: index.html\n*** End Patch"', False),
        ('apply_patch "*** Begin Patch\n*** Add File: ../outside\n+hello\n*** End Patch"', False),
        ('apply_patch "*** Begin Patch\n*** Add File: .env\n+hello\n*** End Patch"', False),
        ("git push", False),
    ],
)
def test_ask_mode_routine_commands_in_build_copy(tmp_path, command, allowed):
    assert routine_in_copy("Bash", {"command": command}, tmp_path) is allowed


def test_ask_mode_requires_approval_for_structured_deletion(tmp_path):
    edit = {"paths": ["script.js"], "changes": [{"kind": {"type": "update"}}]}
    assert routine_in_copy("Edit", edit, tmp_path)
    edit["changes"][0]["kind"]["type"] = "delete"
    assert not routine_in_copy("Edit", edit, tmp_path)


def test_dropdown_scoped_persistent_and_thread_synced(qtbot, tmp_path):
    window, service = setup(qtbot, tmp_path)
    assert mode(window) == "ask"
    window.composer.permissions.setCurrentIndex(window.composer.permissions.findData("auto"))
    assert mode(window) == "auto"
    assert window.thread_composer.permissions.currentData() == "auto"
    assert mode(window, "other-workspace") == "ask"
    service.user = SimpleNamespace(id="different")
    sync(window)
    assert mode(window) == "ask"
    assert window.composer.permissions.currentData() == "ask"
    service.user = SimpleNamespace(id="u")
    sync(window)
    assert window.composer.permissions.currentData() == "auto"


def test_full_access_requires_explicit_selection_confirmation(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    monkeypatch.setattr(FullAccessDialog, "exec", lambda *a: QDialog.DialogCode.Rejected)
    change(window, "full")
    assert mode(window) == "ask"
    monkeypatch.setattr(FullAccessDialog, "exec", lambda *a: QDialog.DialogCode.Accepted)
    change(window, "full")
    assert mode(window) == "full"
    assert window.thread_composer.permissions.currentData() == "full"


@pytest.mark.parametrize(
    "selected,answer,expected,prompts",
    [
        ("ask", False, False, 1),
        ("ask", True, True, 1),
        ("auto", False, True, 0),
        ("full", False, True, 0),
    ],
)
def test_actual_build_gate(qtbot, tmp_path, monkeypatch, selected, answer, expected, prompts):
    window, _ = setup(qtbot, tmp_path)
    window.settings.setValue("agent-permissions/u/w", selected)
    dialog = BuildDialog(window)
    qtbot.addWidget(dialog)
    dialog.pending = True
    dialog.project = tmp_path
    dialog.job = SimpleNamespace(runner=LocalRunner(lambda _: None), permission_mode=selected)
    request = {
        "tool": "Write",
        "data": {"file_path": "hello.py"},
        "event": threading.Event(),
        "allow": False,
    }
    dialog.permission(request)
    cards = window.agent_feed.cards()
    assert len(cards) == prompts
    if prompts:
        assert not request["event"].is_set()  # the agent waits on the card
        (cards[0].allow if answer else cards[0].deny).click()
    assert request["allow"] is expected and request["event"].is_set()
    dialog.pending = False
    dialog.job = None


def test_permission_change_keeps_the_run_and_applies_at_once(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    dialog = BuildDialog(window)
    qtbot.addWidget(dialog)
    dialog.pending = True
    dialog.project = tmp_path
    runner = LocalRunner(lambda _: None)
    runner.permission_mode = "ask"
    dialog.job = SimpleNamespace(runner=runner, permission_mode="ask")
    window.build_dialog = dialog
    change(window, "auto")
    assert not dialog.invalidated and not runner.cancelled.is_set()
    assert dialog.job.permission_mode == runner.permission_mode == "auto"
    request = {"tool": "Write", "data": {"file_path": "a.py"}, "event": threading.Event()}
    dialog.permission(request)
    assert request["allow"] is True and not window.agent_feed.cards()
    dialog.pending = False
    dialog.job = None
    del window.build_dialog


def test_ask_allows_routine_edits_only_in_an_isolated_build_copy(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    dialog = BuildDialog(window)
    qtbot.addWidget(dialog)
    dialog.pending = True
    dialog.project = tmp_path / "project"
    dialog.project.mkdir()
    (tmp_path / "snapshot-info.json").write_text("{}")
    dialog.job = SimpleNamespace(runner=LocalRunner(lambda _: None))

    request = {
        "tool": "Write",
        "data": {"file_path": "index.html"},
        "event": threading.Event(),
        "allow": False,
    }
    dialog.permission(request)
    assert request["allow"] and request["event"].is_set()
    assert not window.agent_feed.cards()

    request = {
        "tool": "Bash",
        "data": {"command": "rm index.html"},
        "event": threading.Event(),
        "allow": False,
    }
    dialog.permission(request)
    assert not request["event"].is_set()
    window.agent_feed.cards()[0].deny.click()
    assert request["event"].is_set() and not request["allow"]
    dialog.pending = False
    dialog.job = None


def test_a_waiting_approval_follows_a_wider_access(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop import agent_permissions

    window, _ = setup(qtbot, tmp_path)
    window.settings.setValue("agent-permissions/u/w", "ask")
    dialog = BuildDialog(window)
    qtbot.addWidget(dialog)
    dialog.pending = True
    dialog.project = tmp_path
    dialog.job = SimpleNamespace(runner=LocalRunner(lambda _: None), permission_mode="ask")
    window.build_dialog = dialog
    request = {
        "tool": "Bash",
        "data": {"command": "npm install"},
        "event": threading.Event(),
        "allow": False,
    }
    dialog.permission(request)
    assert not request["event"].is_set()
    monkeypatch.setattr(
        agent_permissions.FullAccessDialog, "exec", lambda self: QDialog.DialogCode.Accepted
    )
    change(window, "full")
    assert request["event"].is_set() and request["allow"] is True
    dialog.pending = False
    dialog.job = None
    del window.build_dialog


def test_an_approval_given_after_an_access_change_still_counts(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.settings.setValue("agent-permissions/u/w", "ask")
    dialog = BuildDialog(window)
    qtbot.addWidget(dialog)
    dialog.pending = True
    dialog.project = tmp_path
    dialog.job = SimpleNamespace(runner=LocalRunner(lambda _: None), permission_mode="ask")
    window.build_dialog = dialog
    request = {
        "tool": "Bash",
        "data": {"command": "rm -rf build"},
        "event": threading.Event(),
        "allow": False,
    }
    dialog.permission(request)
    change(window, "auto")  # auto still asks for this one, so the card stays
    assert not request["event"].is_set()
    window.agent_feed.cards()[0].allow.click()
    assert request["allow"] is True
    dialog.pending = False
    dialog.job = None
    del window.build_dialog


def fake_server(
    tmp_path, monkeypatch, *, decision="decline", wrong_scope=False, policy="untrusted"
):
    binary = tmp_path / "fake-server"
    body = (
        """
import sys,json
assert 'app-server' in sys.argv
if sys.platform == 'win32':  # offline sandbox; Aedrova's own proxy applies the allowlist
    assert 'permissions.aedrova.network.enabled=false' in sys.argv
else:
    assert 'features.network_proxy=true' in sys.argv
    assert any('"pypi.org"="allow"' in a for a in sys.argv)
assert 'web_search="live"' in sys.argv
assert 'shell_environment_policy.inherit="none"' in sys.argv
assert any(x.startswith('permissions.aedrova.filesystem=') for x in sys.argv)
def read(): return json.loads(sys.stdin.readline())
def send(v): print(json.dumps(v),flush=True)
x=read();assert x['method']=='initialize';send({'id':x['id'],'result':{}})
assert read()['method']=='initialized'
x=read(); assert x['method']=='thread/start';assert x['params']['ephemeral']
assert x['params']['approvalPolicy']==POLICY
send({'id':x['id'],'result':{'thread':{'id':'thread'}}})
x=read();assert x['method']=='turn/start';send({'id':x['id'],'result':{'turn':{'id':'turn'}}})
send({'method':'item/started','params':{'threadId':'thread','turnId':'turn',
'item':{'id':'item','type':'commandExecution','command':'python -m pytest -q'}}})
send({'id':91,'method':'item/commandExecution/requestApproval',
'params':{'threadId':THREAD,'turnId':'turn','itemId':'item','command':'python -m pytest -q'}})
x=read(); assert x=={'id':91,'result':{'decision':DECISION}},x
# A newly introduced permissions request can never expand filesystem/network authority.
send({'id':92,'method':'item/permissions/requestApproval','params':{'threadId':'thread','turnId':'turn','permissions':{'network':{'enabled':True}}}})
assert read()['result']['permissions']=={}
send({'method':'item/completed','params':{'threadId':'thread','turnId':'turn','item':{'id':'message','type':'agentMessage','text':'Finished'}}})
send({'method':'turn/completed','params':{'threadId':'thread','turn':{'id':'turn','status':'completed'}}})
sys.stdin.read()
""".replace("POLICY", repr(policy))
        .replace("THREAD", repr("other" if wrong_scope else "thread"))
        .replace("DECISION", repr(decision))
    )
    binary.write_text(f"#!{sys.executable}\n" + body)
    binary.chmod(0o700)
    monkeypatch.setattr("aedrova.agents.runtime.executable", lambda _: str(binary))

    original = subprocess.Popen

    def launch(command, *args, **kwargs):
        if command[0] == str(binary):
            command = [sys.executable, *command]
        return original(command, *args, **kwargs)

    monkeypatch.setattr("aedrova.agents.codex_approvals.subprocess.Popen", launch)


@pytest.mark.parametrize("allow", [True, False])
def test_real_stdio_waits_for_actual_permission(tmp_path, monkeypatch, allow):
    fake_server(tmp_path, monkeypatch, decision="accept" if allow else "decline")
    asked = []

    def approve(tool, data):
        asked.append((tool, data))
        return allow

    runner = LocalRunner(lambda _: None, approve, timeout=5)
    runner.permission_mode = "ask"
    assert runner.run("codex", tmp_path, "test", plan=False) == "Finished"
    assert asked[0][0] == "Bash"
    assert runner.process is None


def test_other_turn_request_never_prompts_or_executes(tmp_path, monkeypatch):
    fake_server(tmp_path, monkeypatch, wrong_scope=True)
    runner = LocalRunner(lambda _: None, lambda *_: pytest.fail("cross-scope approval"), timeout=5)
    runner.permission_mode = "ask"
    assert runner.run("codex", tmp_path, "test", plan=False) == "Finished"


def test_auto_requests_human_for_a_destructive_command(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    window.settings.setValue("agent-permissions/u/w", "auto")
    dialog = BuildDialog(window)
    qtbot.addWidget(dialog)
    dialog.pending = True
    dialog.project = tmp_path
    dialog.job = SimpleNamespace(runner=LocalRunner(lambda _: None), permission_mode="auto")
    request = {
        "tool": "Bash",
        "data": {"command": "rm custom_script.py"},
        "event": threading.Event(),
        "allow": False,
    }
    dialog.permission(request)
    cards = window.agent_feed.cards()
    assert len(cards) == 1 and not request["event"].is_set()
    cards[0].deny.click()
    assert not request["allow"] and request["event"].is_set()
    dialog.job = None
    dialog.pending = False


def test_cancellation_during_approval_stops_provider(tmp_path, monkeypatch):
    from aedrova.agents.runtime import BuildCancelled

    fake_server(tmp_path, monkeypatch)
    runner = LocalRunner(lambda _: None, timeout=5)
    runner.permission_mode = "ask"

    def cancel(*_):
        runner.cancel()
        return False

    runner.approve = cancel
    with pytest.raises(BuildCancelled):
        runner.run("codex", tmp_path, "test", plan=False)
    assert runner.process is None


def test_managed_approval_runtime_cannot_use_personal_auth(tmp_path, monkeypatch):
    from pathlib import Path

    from aedrova.agents.managed import BuildAccess

    personal = tmp_path / "personal-codex"
    personal.mkdir()
    (personal / "auth.json").write_text('{"test":"personal-auth-must-not-be-used"}')
    monkeypatch.setenv("CODEX_HOME", str(personal))
    fake_server(tmp_path, monkeypatch)
    binary = tmp_path / "fake-server"
    source = binary.read_text().replace(
        "import sys,json",
        "import sys,json,os\nfrom pathlib import Path\n"
        "assert not (Path(os.environ['CODEX_HOME'])/'auth.json').exists()\n"
        "assert os.environ['AEDROVA_BUILD_TOKEN']=='synthetic-scoped-token'\n"
        "assert any('http://127.0.0.1:' in a and '/gateway/codex' in a for a in sys.argv)",
    )
    binary.write_text(source)
    runner = LocalRunner(lambda _: None, timeout=5)
    runner.permission_mode = "ask"
    runner.managed = BuildAccess(
        "run",
        "codex",
        "test-model",
        "https://staging.example/gateway/codex",
        "synthetic-scoped-token",
        {},
    )
    assert runner.run("codex", tmp_path, "test", plan=False) == "Finished"
    assert Path(personal / "auth.json").is_file()


def test_new_project_does_not_inherit_full_authority(qtbot, tmp_path):
    from aedrova.desktop.projects import save_binding

    window, _ = setup(qtbot, tmp_path)
    save_binding(window, {"folder": str(tmp_path / "original")})
    window.settings.setValue("agent-permissions/u/w", "full")
    save_binding(window, {"folder": str(tmp_path / "different")})
    assert mode(window) == "ask"
    assert window.composer.permissions.currentData() == "ask"


def test_account_change_during_full_confirmation_cannot_save_authority(
    qtbot, tmp_path, monkeypatch
):
    window, service = setup(qtbot, tmp_path)

    def switched(_):
        service.user = SimpleNamespace(id="different-account")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FullAccessDialog, "exec", switched)
    change(window, "full")
    assert window.settings.value("agent-permissions/u/w") is None
    assert mode(window) == "ask"


def test_project_change_during_full_confirmation_cannot_save_authority(
    qtbot, tmp_path, monkeypatch
):
    from aedrova.desktop.projects import save_binding

    window, _ = setup(qtbot, tmp_path)
    save_binding(window, {"folder": str(tmp_path / "original")})

    def switched(_):
        save_binding(window, {"folder": str(tmp_path / "different")})
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FullAccessDialog, "exec", switched)
    change(window, "full")
    assert mode(window) == "ask"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_full_confirmation_and_permission_label_fit_the_theme(qtbot, tmp_path, theme):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QStyle, QStyleOptionComboBox

    from aedrova.desktop.theme import permission_warning

    window, _ = setup(qtbot, tmp_path)
    window.set_theme(theme, persist=False)
    control = window.composer.permissions
    window.settings.setValue("agent-permissions/u/w", "full")
    sync(window)
    assert control.property("permissionMode") == "full"
    row = control.findData("full")
    assert (
        control.itemData(row, Qt.ItemDataRole.ForegroundRole).name()
        == permission_warning(window.theme)[0].lower()
    )
    window.settings.setValue("agent-permissions/u/w", "ask")
    sync(window)
    option = QStyleOptionComboBox()
    control.initStyleOption(option)
    area = control.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField, control
    )
    assert area.width() >= control.fontMetrics().horizontalAdvance("Ask for approval") + 22
    control.showPopup()
    qtbot.wait(10)
    view = control.view()
    assert view.viewport().width() >= view.sizeHintForColumn(0)
    control.hidePopup()
    dialog = FullAccessDialog(window)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(10)
    assert not dialog.findChildren(QMessageBox)
    assert dialog.cancel.isDefault() and not dialog.confirm.isDefault()
    assert dialog.confirm.geometry().right() < dialog.width()
    dialog.reject()


@pytest.mark.parametrize(
    # Full Access answers every request itself, so a change of access mid-build applies at once.
    ("mode", "policy"),
    [("ask", "untrusted"), ("auto", "untrusted"), ("full", "untrusted")],
)
def test_each_permission_mode_sets_the_agents_real_approval_policy(
    tmp_path, monkeypatch, mode, policy
):
    fake_server(tmp_path, monkeypatch, decision="accept", policy=policy)
    asked = []
    runner = LocalRunner(lambda _: None, lambda *a: asked.append(a) or True, timeout=5)
    runner.permission_mode = mode
    assert runner.run("codex", tmp_path, "test", plan=False) == "Finished"


def test_a_folder_aedrova_just_created_keeps_the_persons_allowance(qtbot, tmp_path):
    from aedrova.desktop.projects import ensure_project, save_binding

    window, _ = setup(qtbot, tmp_path)
    save_binding(window, {"folder": str(tmp_path / "original")})
    window.settings.setValue("agent-permissions/u/w", "full")
    made = ensure_project(window, "build an onboarding", tmp_path / "projects", fresh=True)
    assert made is not None and made.is_dir()
    assert mode(window) == "full"  # nothing existing is at risk in an empty new folder


def test_a_named_folder_keeps_the_allowance_only_when_it_is_new(qtbot, tmp_path):
    from aedrova.desktop.projects import save_binding, use_named_project

    window, _ = setup(qtbot, tmp_path)
    save_binding(window, {"folder": str(tmp_path / "original")})
    window.settings.setValue("agent-permissions/u/w", "full")
    use_named_project(window, "brand-new", home=tmp_path)
    assert mode(window) == "full"
    window.settings.setValue("agent-permissions/u/w", "full")
    (tmp_path / "Documents" / "existing").mkdir(parents=True)
    (tmp_path / "Documents" / "existing" / "keep.txt").write_text("mine\n")
    use_named_project(window, "existing", home=tmp_path)
    assert mode(window) == "ask"  # a folder with someone's files in it starts careful again
