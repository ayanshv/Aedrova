from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QFileDialog
from test_connected import setup

from aedrova.desktop.bud_chat import BudChat
from aedrova.desktop.bud_modes import MODES, connector_allowed, switch_request
from aedrova.desktop.bud_selector import add_document
from aedrova.desktop.personal_bud import as_bud, personal_prompt
from aedrova.desktop.personal_missions import Missions


@pytest.mark.parametrize(
    "message,expected",
    [
        ("Switch to Customer Acquisition mode.", "acquisition"),
        ("Let’s work on the design.", "designer"),
        ("Put on your Research hat.", "research"),
        ("Go back to General.", "general"),
        ("switch to auto", None),
        ("Explain how to switch to product", None),
    ],
)
def test_mode_commands(message, expected):
    assert switch_request(message) == expected


@pytest.mark.parametrize("key", list(MODES))
def test_modes_require_explicit_selection(key):
    assert "auto" not in MODES
    assert switch_request(f"Switch to {MODES[key].title} mode.") == key
    assert switch_request("Debug a feature for a potential investor") is None


def profile(identifier="mine"):
    return dict(
        id=identifier,
        revision=1,
        settings=dict(
            name="Pip",
            character="Lux",
            color="Jade",
            instructions="",
            capabilities={"research": ""},
        ),
    )


def test_skills_independent_of_role():
    account = SimpleNamespace(rpc=lambda *_: profile())
    bud = as_bud(profile())
    for key, spec in MODES.items():
        prompt = personal_prompt(account, "w", dict(bud, specialist=key))
        assert spec.plan in prompt and spec.deliverable in prompt
        assert not connector_allowed("github", bud["skills"])
        assert connector_allowed("github", ["engineering"])
        assert not connector_allowed("unknown", bud["skills"])
    with pytest.raises(PermissionError):
        personal_prompt(account, "w", dict(bud, skills=["engineering"]))


def test_dm_scope_and_mission_mode(qtbot, tmp_path, monkeypatch):
    prefs = QSettings(str(tmp_path / "modes.ini"), QSettings.IniFormat)
    monkeypatch.setattr("aedrova.desktop.bud_selector.QSettings", lambda *_: prefs)
    window, service = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages) and not window.connected.current_action)
    window.reduced_motion = True
    calls = []

    def rpc(name, params):
        if params["p_action"] == "history":
            return []
        calls.append(params)
        return dict(
            events=[],
            missions=[
                dict(
                    id="job",
                    objective="AI infrastructure",
                    minutes=15,
                    source="Open source",
                    mine=True,
                    enabled=False,
                    shared=False,
                    specialist="engineering",
                )
            ],
        )

    service.rpc = rpc

    def dm(identifier):
        chat = BudChat(window, as_bud(profile(identifier)))
        qtbot.addWidget(chat)
        chat.show()
        qtbot.waitUntil(lambda: chat.loaded)
        return chat

    chat = dm("one")
    window.reduced_motion = True
    assert chat.selector.mode == "general"
    prefs.setValue(chat.selector.key, "auto")
    chat.reject()
    chat = dm("one")
    assert chat.selector.mode == "general" and prefs.value(chat.selector.key) == "general"
    window.reduced_motion = True
    chat.selector.choose("designer")
    assert chat.selector.motion.state() == chat.selector.motion.State.Stopped
    assert chat.composer.editor.placeholderText().endswith("Designer")
    chat.reject()
    chat = dm("one")
    assert chat.selector.mode == "designer"
    panel = Missions(chat, "test")
    qtbot.addWidget(panel)
    qtbot.waitUntil(lambda: not panel.pending)
    assert panel.specialist.count() == 7 and panel.specialist.findData("auto") == -1
    assert panel.source.currentText() == "Open source"
    panel.action("create")
    qtbot.waitUntil(lambda: not panel.pending)
    assert calls[-1]["p_data"]["specialist"] == "designer"
    panel.items.setCurrentRow(0)
    assert panel.specialist.currentData() == "engineering"
    panel.specialist.setCurrentIndex(panel.specialist.findData("fundraising"))
    panel.action("specialize")
    qtbot.waitUntil(lambda: not panel.pending)
    assert calls[-1]["p_data"] == {"p_id": "job", "specialist": "fundraising"}
    assert chat.selector.mode == "designer"
    panel.items.setCurrentRow(0)
    panel.interval.setCurrentIndex(panel.interval.findData(5 / 60))
    panel.action("reschedule")
    qtbot.waitUntil(lambda: not panel.pending)
    assert calls[-1]["p_data"] == {"p_id": "job", "minutes": 5}
    panel.reject()
    monitor = Missions(chat, "weekend startup events")
    qtbot.addWidget(monitor)
    qtbot.waitUntil(lambda: not monitor.pending)
    assert monitor.source.currentText() == "Startup opportunities"
    monitor.interval.setCurrentIndex(monitor.interval.findData(5 / 60))
    import os

    if os.environ.get("BUD_MONITOR_SHOT"):
        monitor.show()
        qtbot.wait(120)
        monitor.grab().save(os.environ["BUD_MONITOR_SHOT"])
    monitor.action("create")
    qtbot.waitUntil(lambda: not monitor.pending)
    assert calls[-1]["p_data"]["minutes"] == 5
    monitor.reject()
    from aedrova.desktop.bud_watch import plan

    assert plan("watch https://example.com/pricing every 5 minutes")["minutes"] == 5
    assert plan("can you keep an eye out for weekend events?")["source"] == "Public web"
    assert plan("Explain how to watch a launch") is None
    assert plan("Find us leads. Keep a lookout for weekend events.")["source"] == "Public web"
    assert plan("Every five minutes, check https://example.com/pricing")["minutes"] == 5
    assert (
        plan("Watch prices on https://example.com/pricing")["p_body"]
        == "https://example.com/pricing"
    )
    assert plan("Please don’t monitor that page") is None
    document = tmp_path / "feedback.md"
    document.write_text("Users want a smaller form.")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(document), ""))
    add_document(chat)
    assert document.read_text() in chat.composer.editor.toPlainText()
    assert not chat.history
    chat.reject()
    other = dm("two")
    assert other.selector.mode == "general" and not other.composer.editor.toPlainText()
    other.reject()
