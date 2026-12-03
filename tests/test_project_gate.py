"""A new workspace is not finished until it has a project for the agent to build in."""

from PySide6.QtCore import Qt
from test_connected import setup

from aedrova.desktop import project_gate
from aedrova.desktop.projects import binding, save_binding


def gate(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    dialog = project_gate.require_project(window, window.workspace_id, root=tmp_path / "Projects")
    assert dialog is not None
    return window, dialog


def test_it_cannot_be_dismissed(qtbot, tmp_path):
    _, dialog = gate(qtbot, tmp_path)
    qtbot.waitUntil(dialog.isVisible)
    dialog.reject()
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    dialog.close()
    assert dialog.isVisible()
    assert not dialog.windowFlags() & Qt.WindowType.WindowCloseButtonHint


def test_it_explains_why_and_what_happens(qtbot, tmp_path):
    _, dialog = gate(qtbot, tmp_path)
    text = dialog.explanation()
    assert "project" in text.lower()
    assert "Apply" in text  # nothing reaches the person's work without them
    assert "Project settings" in text  # where to change it later


def test_create_makes_an_empty_connected_folder(qtbot, tmp_path):
    window, dialog = gate(qtbot, tmp_path)
    assert not dialog.primary.isEnabled()
    dialog.name.setText("Calculator")
    assert dialog.primary.isEnabled()
    dialog.primary.click()
    folder = tmp_path / "Projects" / "Calculator"
    assert folder.is_dir() and not any(folder.iterdir())
    saved = binding(window)
    assert saved["folder"] == str(folder) and saved["background_build"] is True
    assert not dialog.isVisible()


def test_create_refuses_a_folder_that_already_has_files(qtbot, tmp_path):
    window, dialog = gate(qtbot, tmp_path)
    taken = tmp_path / "Projects" / "Calculator"
    taken.mkdir(parents=True)
    (taken / "notes.txt").write_text("mine")
    dialog.name.setText("Calculator")
    dialog.primary.click()
    assert dialog.isVisible()
    assert "already has files" in dialog.status.text()
    assert not binding(window).get("folder")


def test_create_refuses_names_that_leave_the_folder(qtbot, tmp_path):
    _, dialog = gate(qtbot, tmp_path)
    for name in ("../escape", "a/b", ".hidden", "   "):
        dialog.name.setText(name)
        assert not dialog.primary.isEnabled() or (dialog.primary.click() or dialog.isVisible())
    assert not (tmp_path / "escape").exists()


def test_connect_uses_the_chosen_folder(qtbot, tmp_path, monkeypatch):
    window, dialog = gate(qtbot, tmp_path)
    existing = tmp_path / "my-app"
    existing.mkdir()
    (existing / "main.py").write_text("print('hi')")
    monkeypatch.setattr(project_gate, "choose_project", lambda *_: str(existing))
    dialog.connect_mode.click()
    dialog.choose.click()
    assert dialog.primary.isEnabled()
    dialog.primary.click()
    assert binding(window)["folder"] == str(existing.resolve())
    assert not dialog.isVisible()


def test_connect_refuses_the_home_folder(qtbot, tmp_path, monkeypatch):
    from pathlib import Path

    window, dialog = gate(qtbot, tmp_path)
    monkeypatch.setattr(project_gate, "choose_project", lambda *_: str(Path.home()))
    dialog.connect_mode.click()
    dialog.choose.click()
    dialog.primary.click()
    assert dialog.isVisible()
    assert not binding(window).get("folder")


def test_a_workspace_with_a_project_is_not_asked(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    save_binding(window, {"folder": str(tmp_path), "background_build": True})
    assert project_gate.require_project(window, window.workspace_id) is None


def test_the_card_follows_the_join_code_for_a_new_workspace(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop import team_invite

    monkeypatch.setattr(team_invite.TeamInviteDialog, "load_code", lambda self: None)
    window, _ = setup(qtbot, tmp_path)
    account = window.connected.account
    account.snapshot.setdefault("members", []).append(
        {
            "user_id": str(account.service.user.id),
            "workspace_id": window.workspace_id,
            "role": "owner",
        }
    )
    asked = []
    monkeypatch.setattr(
        "aedrova.desktop.project_gate.require_project", lambda w, ws: asked.append(ws)
    )
    assert team_invite.open_workspace_join_code(window, window.workspace_id, new_workspace=True)
    window.onboarding_team_invite.accept()
    assert asked == [window.workspace_id]


def test_the_join_code_menu_alone_never_asks(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop import team_invite

    monkeypatch.setattr(team_invite.TeamInviteDialog, "load_code", lambda self: None)
    window, _ = setup(qtbot, tmp_path)
    account = window.connected.account
    account.snapshot.setdefault("members", []).append(
        {
            "user_id": str(account.service.user.id),
            "workspace_id": window.workspace_id,
            "role": "owner",
        }
    )
    asked = []
    monkeypatch.setattr(
        "aedrova.desktop.project_gate.require_project", lambda w, ws: asked.append(ws)
    )
    assert team_invite.open_workspace_join_code(window, window.workspace_id)
    window.onboarding_team_invite.accept()
    assert asked == []
