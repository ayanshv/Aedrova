"""The share dialog: who has access, invite by email, and a public link that starts off."""

from PySide6.QtWidgets import QLineEdit, QPushButton
from test_connected import setup

from aedrova.desktop.team_invite import TeamInviteDialog


def dialog(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(TeamInviteDialog, "load_code", lambda self: None)
    window, _ = setup(qtbot, tmp_path)
    invite = TeamInviteDialog(window, "w", window.connected)
    qtbot.addWidget(invite)
    return window, invite


def test_public_link_is_off_and_unavailable_rather_than_pretending(qtbot, tmp_path, monkeypatch):
    _, invite = dialog(qtbot, tmp_path, monkeypatch)
    assert not invite.public_switch.isChecked()
    assert not invite.public_switch.isEnabled()
    assert "Only people you invite" in invite.public_note.text()
    assert "not available yet" in invite.public_note.text()


def test_invite_by_email_stays_disabled_until_the_address_looks_right(qtbot, tmp_path, monkeypatch):
    _, invite = dialog(qtbot, tmp_path, monkeypatch)
    assert not invite.invite_button.isEnabled()
    invite.invite_email.setText("not-an-address")
    assert not invite.invite_button.isEnabled()
    invite.invite_email.setText("sam@example.com")
    assert invite.invite_button.isEnabled()


def test_invite_by_email_makes_a_single_use_code_for_that_address(qtbot, tmp_path, monkeypatch):
    window, invite = dialog(qtbot, tmp_path, monkeypatch)
    calls = []
    service = window.connected.account.service

    def rpc(name, args):
        calls.append((name, args))
        return "CODE-1234"

    monkeypatch.setattr(service, "rpc", rpc, raising=False)
    monkeypatch.setattr(
        window.connected, "enqueue", lambda key, operation, completed, **kw: completed(operation()) or True
    )
    invite.invite_email.setText("sam@example.com")
    invite.invite_button.click()
    assert calls[0][0] == "create_invitation"
    assert calls[0][1]["p_email"] == "sam@example.com"
    assert "CODE-1234" in invite.invite_result.text()
    assert "no email is sent" in invite.invite_result.text().lower()
