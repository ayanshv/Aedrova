"""One shared name list per workspace, and the Navigator Bud's name."""

from test_connected import setup

from aedrova.identity.names import name_key, name_problem

SNAPSHOT = {
    "agent_preferences": [{"workspace_id": "w", "nickname": "Atlas"}],
    "dots": [
        {"workspace_id": "w", "id": "d1", "name": "Ada Lovelace"},
        {"workspace_id": "other", "id": "d9", "name": "Pixel"},
    ],
}


def test_names_match_whatever_the_capitals_or_spacing():
    assert name_key("  ada   LOVELACE ") == name_key("Ada Lovelace")


def test_a_bud_cannot_take_another_buds_or_the_agents_name():
    assert name_problem(SNAPSHOT, "w", "ada  lovelace ") == (
        "“ada lovelace” is already used by a Bud in this workspace. Choose another name."
    )
    assert "the main agent" in name_problem(SNAPSHOT, "w", "atlas")
    assert "reserved" in name_problem(SNAPSHOT, "w", "Aedrova")
    assert name_problem(SNAPSHOT, "w", "Pixel") == ""  # used only in another workspace


def test_keeping_your_own_name_is_always_allowed():
    assert name_problem(SNAPSHOT, "w", "Ada Lovelace", own_id="d1", previous="Ada Lovelace") == ""
    # A clash that already exists does not block saving other changes.
    assert name_problem(SNAPSHOT, "w", "Atlas", own_id="d1", previous="atlas") == ""


def test_the_agent_cannot_take_a_buds_name():
    problem = name_problem(SNAPSHOT, "w", "ADA LOVELACE", kind="agent", previous="Atlas")
    assert "a Bud" in problem
    assert name_problem(SNAPSHOT, "w", "Aedrova", kind="agent", previous="Atlas") == ""


def test_renaming_the_agent_onto_a_bud_is_stopped_before_sending(qtbot, tmp_path, monkeypatch):
    from aedrova.desktop.preferences import SettingsDialog

    window, _ = setup(qtbot, tmp_path)
    window.account_dialog.snapshot.update(
        {
            "dots": [{"workspace_id": "w", "id": "d1", "name": "Orbit"}],
            "agent_preferences": [{"workspace_id": "w", "nickname": "Aedrova"}],
        }
    )
    sent = []
    window.connected.enqueue = lambda *args, **kwargs: sent.append(args) or True
    dialog = SettingsDialog(window, scope="workspace")
    qtbot.addWidget(dialog)
    sent.clear()

    dialog.agent_name.setText("orbit")
    dialog.save_agent_preferences()

    assert not [args for args in sent if args[0][0] == "agent-preferences"]
    assert "already used by a Bud" in dialog.status.text()


def test_the_codebase_bud_is_called_navigator():
    from aedrova.desktop.bud_art import LABELS, LOOKS
    from aedrova.dots.roles import ROLES, role_for

    assert LABELS[LOOKS.index("builder")] == "Navigator"
    assert ROLES["builder"][0] == "Navigator"
    assert role_for("Navigator") == "builder"
    assert role_for("builder · ship risk") == "builder"  # saved Buds keep working
    assert "Builder" not in LABELS


def test_a_saved_navigator_keeps_its_purpose():
    from aedrova.dots.roles import purpose_from, stored_role

    saved = stored_role("builder", "Watch ship risk")
    assert saved == "Builder · Watch ship risk"  # unchanged, so older apps read it too
    assert purpose_from(saved) == "Watch ship risk"


def test_the_model_hears_the_shown_name_not_the_stored_one():
    from aedrova.dots.roles import shown_role

    assert shown_role("Builder · Watch ship risk") == "Navigator · Watch ship risk"
    assert shown_role("Designer") == "Designer"
    assert shown_role("") == ""
