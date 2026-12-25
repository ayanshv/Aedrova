"""Always allow on an approval, and approvals that no longer bury the agent's work."""

import threading
from types import SimpleNamespace

from test_connected import setup

from aedrova.agents.runtime import LocalRunner
from aedrova.desktop import agent_permissions as permissions
from aedrova.desktop.agent_components import ApprovalCard, ApprovalLog
from aedrova.desktop.builds import BuildDialog
from aedrova.desktop.projects import save_binding

SEARCH = {"command": "/bin/zsh -c 'rg --files -g \"src/**\"'"}


def test_a_card_offers_always_allow_only_when_the_action_can_be_remembered(qtbot):
    can = ApprovalCard("Bash", SEARCH, can_always=True)
    cannot = ApprovalCard("Bash", {"command": "curl https://x"}, can_always=False)
    qtbot.addWidget(can)
    qtbot.addWidget(cannot)
    assert can.always_button.isVisibleTo(can) and not cannot.always_button.isVisibleTo(cannot)
    assert can.always_button.text() == "Always allow"


def test_always_allow_approves_and_says_it_will_be_remembered(qtbot):
    card = ApprovalCard("Bash", SEARCH, can_always=True)
    qtbot.addWidget(card)
    seen = []
    card.always.connect(lambda: seen.append("always"))
    card.decided.connect(lambda ok: seen.append(ok))
    card.always_button.click()
    assert seen == ["always", True]
    assert "always" in card.outcome.text().lower()


def test_a_decided_card_shrinks_to_one_line_and_keeps_the_command(qtbot):
    card = ApprovalCard("Bash", SEARCH, can_always=True)
    qtbot.addWidget(card)
    card.show()
    full = card.sizeHint().height()
    card.allow.click()
    assert not card.allow.isVisible() and not card.deny.isVisible()
    assert not card.code.isVisible() and not card.heading.isVisible()
    assert card.sizeHint().height() < full / 2
    assert "rg --files" in card.outcome.text()


def test_decided_cards_fold_into_one_summary_so_the_work_stays_in_view(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    for index in range(4):
        card = feed.add_approval("Bash", {"command": f"ls dir{index}"})
        (card.allow if index != 2 else card.deny).click()
    waiting = feed.add_approval("Bash", {"command": "ls last"})
    logs = [row for row in feed.rows if isinstance(row, ApprovalLog)]
    assert len(logs) == 1
    assert "Allowed 3" in logs[0].summary_text() and "Denied 1" in logs[0].summary_text()
    assert feed.cards() == [waiting]  # only the live question is a full card
    assert not waiting.resolved


def test_the_summary_can_be_opened_to_see_each_action(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    for name in ("one", "two"):
        feed.add_approval("Bash", {"command": f"ls {name}"}).allow.click()
    feed.add_approval("Bash", {"command": "ls three"})
    log = next(row for row in feed.rows if isinstance(row, ApprovalLog))
    assert not log.lines_label.isVisibleTo(log)
    log.toggle_button.click()
    assert log.lines_label.isVisibleTo(log)
    assert "ls one" in log.lines_label.text() and "ls two" in log.lines_label.text()


def build_dialog(qtbot, window, tmp_path, selected="ask"):
    window.settings.setValue("agent-permissions/u/w", selected)
    dialog = BuildDialog(window)
    qtbot.addWidget(dialog)
    dialog.pending = True
    dialog.project = tmp_path
    dialog.job = SimpleNamespace(runner=LocalRunner(lambda _: None), permission_mode=selected)
    return dialog


def request(tool, data):
    return {"tool": tool, "data": data, "event": threading.Event(), "allow": False}


def test_always_allow_in_a_build_is_remembered_for_this_project(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    dialog = build_dialog(qtbot, window, tmp_path)
    first = request("Bash", SEARCH)
    dialog.permission(first)
    window.agent_feed.cards()[0].always_button.click()
    assert first["allow"] is True and first["event"].is_set()
    assert permissions.allowed_rules(window)  # stored under this account's project
    again = request("Bash", {"command": "/bin/zsh -c 'rg TODO src'"})
    dialog.permission(again)
    assert again["allow"] is True and again["event"].is_set()  # no card, no wait
    assert len(window.agent_feed.cards()) == 1  # still only the first, already decided
    dialog.pending, dialog.job = False, None


def test_a_remembered_rule_never_covers_something_different(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    dialog = build_dialog(qtbot, window, tmp_path)
    dialog.permission(request("Bash", SEARCH))
    window.agent_feed.cards()[0].always_button.click()
    other = request("Bash", {"command": "/bin/zsh -c 'rg x | xargs rm'"})
    dialog.permission(other)
    assert not other["event"].is_set()  # asks, because it is not the same kind of action
    dialog.pending, dialog.job = False, None


def test_a_risky_action_gets_no_always_allow_button(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    dialog = build_dialog(qtbot, window, tmp_path)
    dialog.permission(request("Bash", {"command": "/bin/zsh -c 'rm -rf build'"}))
    card = window.agent_feed.cards()[0]
    assert not card.always_button.isVisibleTo(card)
    dialog.pending, dialog.job = False, None


def test_remembered_rules_end_when_the_project_changes(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    save_binding(window, {"folder": str(tmp_path / "one")})
    permissions.remember(window, {"kind": "edit"})
    assert permissions.allowed_rules(window) == [{"kind": "edit"}]
    save_binding(window, {"folder": str(tmp_path / "two")})
    assert permissions.allowed_rules(window) == []


def test_rules_can_be_listed_and_all_revoked(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    permissions.remember(window, {"kind": "edit"})
    permissions.remember(window, {"kind": "edit"})  # the same rule is kept once
    assert permissions.allowed_rules(window) == [{"kind": "edit"}]
    permissions.revoke_rules(window)
    assert permissions.allowed_rules(window) == []


def test_project_settings_list_what_was_remembered_and_can_revoke_it(qtbot, tmp_path):
    from aedrova.desktop.projects import ProjectDialog

    window, _ = setup(qtbot, tmp_path)
    window.account_dialog.snapshot = {"agent_preferences": []}
    permissions.remember(window, {"kind": "edit"})
    dialog = ProjectDialog(window)
    qtbot.addWidget(dialog)
    assert "Edit files in the build copy" in dialog.allowed_summary.text()
    assert not dialog.revoke_allowed.isHidden()
    dialog.revoke_allowed.click()
    assert permissions.allowed_rules(window) == []
    assert dialog.revoke_allowed.isHidden()
    assert "Always allow" in dialog.allowed_summary.text()  # says how to add one


def test_one_decided_approval_stays_a_single_quiet_line_not_a_summary_of_one(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.add_approval("Bash", {"command": "ls one"}).allow.click()
    feed.add_approval("Bash", {"command": "ls two"})
    assert not [row for row in feed.rows if isinstance(row, ApprovalLog)]  # nothing to fold yet
    assert len(feed.cards()) == 2


def test_approvals_split_by_an_update_do_not_leave_a_stray_summary_and_a_stray_line(
    qtbot, tmp_path
):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.add_approval("Bash", {"command": "ls one"}).allow.click()
    feed.add_approval("Bash", {"command": "ls two"}).allow.click()
    feed.add_narration("The layout is done.")
    feed.add_approval("Bash", {"command": "ls three"})
    logs = [row for row in feed.rows if isinstance(row, ApprovalLog)]
    decided = [row for row in feed.cards() if row.resolved]
    assert len(logs) == 1 and logs[0].summary_text() == "Allowed 2"
    assert decided == []  # every decided approval is inside the summary


def test_a_lone_decided_approval_after_an_update_stays_one_line(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.add_approval("Bash", {"command": "ls one"}).allow.click()
    feed.add_narration("Now the next step.")
    feed.add_approval("Bash", {"command": "ls two"})
    assert not [row for row in feed.rows if isinstance(row, ApprovalLog)]


def test_an_approval_names_where_the_command_runs(qtbot):
    from aedrova.desktop.agent_components import describe

    assert describe("Bash", {"command": "ls"})[0] == "Run a command in your build copy"
    assert describe("Bash", {"command": "ls"}, "your project")[0] == "Run a command in your project"
    assert describe("Edit", {"paths": ["a"]}, "your project")[0] == "Change files in your project"


def test_on_a_branch_the_card_says_which_branch_and_that_it_is_the_real_project(qtbot):
    card = ApprovalCard("Bash", SEARCH, where="your project", branch="aedrova/onboarding")
    qtbot.addWidget(card)
    assert "your project" in card.heading.text()
    assert "aedrova/onboarding" in card.header.text()
    assert "build copy" not in card.heading.text()


def test_always_allow_spells_out_what_it_would_remember(qtbot):
    card = ApprovalCard("Bash", SEARCH, can_always=True, rule_text="Run rg")
    qtbot.addWidget(card)
    assert "Run rg" in card.scope_note.text() and "this project" in card.scope_note.text()
    assert card.scope_note.isVisibleTo(card)
    plain = ApprovalCard("Bash", SEARCH, can_always=False)
    qtbot.addWidget(plain)
    assert not plain.scope_note.isVisibleTo(plain)


def test_after_always_allow_the_rule_is_shown_with_an_inline_undo(qtbot):
    card = ApprovalCard("Bash", SEARCH, can_always=True, rule_text="Run rg")
    qtbot.addWidget(card)
    undone = []
    card.undo_always.connect(lambda: undone.append(1))
    card.always_button.click()
    assert "Always allowed: Run rg" in card.outcome.text()
    assert card.undo_button.isVisibleTo(card)
    card.undo_button.click()
    assert undone == [1]
    assert "no longer" in card.outcome.text().lower()
    assert not card.undo_button.isVisibleTo(card)


def test_one_rule_can_be_forgotten_without_the_others(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    permissions.remember(window, {"kind": "edit"})
    permissions.remember(window, {"kind": "command", "segments": [{"program": "rg", "sub": ""}]})
    permissions.forget_rule(window, {"kind": "edit"})
    assert permissions.allowed_rules(window) == [
        {"kind": "command", "segments": [{"program": "rg", "sub": ""}]}
    ]


def test_a_build_says_project_or_copy_correctly_and_always_allow_can_be_undone(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    direct = build_dialog(qtbot, window, tmp_path)  # a real folder: no snapshot beside it
    direct.job.branch_name = "aedrova/forma"
    direct.permission(request("Bash", SEARCH))
    card = window.agent_feed.cards()[0]
    assert "your project" in card.heading.text() and "aedrova/forma" in card.header.text()
    assert "Run rg" in card.scope_note.text()
    card.always_button.click()
    assert permissions.allowed_rules(window)
    card.undo_button.click()
    assert permissions.allowed_rules(window) == []
    direct.pending, direct.job = False, None
    window.agent_feed.clear()

    copy_root = tmp_path / "copy"
    (copy_root / "project").mkdir(parents=True)
    (copy_root / "snapshot-info.json").write_text("{}")
    copied = build_dialog(qtbot, window, copy_root / "project")
    copied.permission(request("Bash", {"command": "npm run build"}))
    assert "build copy" in window.agent_feed.cards()[0].heading.text()
    copied.pending, copied.job = False, None
