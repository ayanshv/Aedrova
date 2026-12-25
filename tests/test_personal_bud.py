from PySide6.QtWidgets import QApplication

from aedrova.desktop.personal_bud import PersonalBud


def test_personal_profile_round_trip():
    app = QApplication.instance() or QApplication([])
    settings = dict(
        name="Pip",
        character="Nimbus",
        color="Jade",
        instructions="Brief",
        capabilities={"finance": "Weekly"},
    )
    editor = PersonalBud(None, settings)
    assert editor.settings() == settings
    editor.group.button(2).click()
    editor.color.setCurrentText("Iris")
    editor.skills["finance"][0].click()
    editor.skills["research"][0].click()
    assert editor.settings() == dict(
        settings, character="Lux", color="Iris", capabilities={"research": ""}
    )
    editor.close()
    app.processEvents()


def test_live_chat_surface_with_fixture_service(qtbot, tmp_path):
    from test_connected import setup

    from aedrova.desktop.personal_bud import open_personal
    from aedrova.desktop.personal_missions import Missions

    window, service = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages) and not window.connected.current_action)
    calls = []

    def rpc(name, params):
        calls.append((name, params))
        if name == "personal_bud":
            return dict(
                id="mine",
                revision=1,
                settings=dict(
                    name="Pip",
                    character="Nimbus",
                    color="Jade",
                    instructions="",
                    capabilities={"research": "cite"},
                ),
            )
        assert name == "personal_work"
        assert params["p_bud"] == "mine"
        if params["p_action"] == "history":
            return [
                dict(role="assistant", body="Ready", id="one", created_at="2026-01-01T00:00:00Z")
            ]
        return dict(
            members=["v"],
            missions=[
                dict(
                    id="job",
                    mine=False,
                    shared=True,
                    offered=True,
                    owner="v",
                    due="2026-12-18T12:00:00Z",
                    enabled=True,
                    source="Cross-source",
                    objective="example",
                )
            ],
            events=[],
        )

    service.rpc = rpc
    open_personal(window)
    qtbot.waitUntil(lambda: bool(getattr(window, "bud_chat", None)) and window.bud_chat.loaded)
    chat = window.bud_chat
    assert not chat.workspace_context.isChecked() and chat.tasks is False
    assert chat.history[0]["body"] == "Ready"
    assert not chat.grab().isNull()
    panel = Missions(chat, "pricing")
    qtbot.addWidget(panel)
    qtbot.waitUntil(lambda: not panel.pending)
    panel.action("create")
    qtbot.waitUntil(lambda: not panel.pending)
    assert calls[-1][1]["p_data"] == dict(
        shared=False, p_body="pricing", hours=24, source="Hacker News", specialist="general"
    )
    panel.source.setCurrentText("Cross-source")
    panel.action("create")
    qtbot.waitUntil(lambda: not panel.pending)
    assert calls[-1][1]["p_data"]["source"] == "Cross-source"
    panel.items.setCurrentRow(0)
    panel.action("accept")
    qtbot.waitUntil(lambda: not panel.pending)
    assert calls[-1][1]["p_action"] == "accept"
    assert calls[-1][1]["p_data"] == {"p_id": "job"}
    panel.close()
    chat.reject()


def test_onboarding_and_personal_prompt(qtbot):
    from types import SimpleNamespace

    import pytest
    from PySide6.QtWidgets import QPushButton

    from aedrova.desktop.personal_bud import as_bud, personal_prompt

    settings = dict(
        name="Pip",
        character="Nimbus",
        color="Jade",
        instructions="Brief",
        capabilities={"research": "weekly", "engineering": "tests"},
    )
    dialog = PersonalBud(None, settings, onboarding=True)
    qtbot.addWidget(dialog)
    dialog.show()
    for index in range(2):  # the glass welcome, then look and name
        assert dialog.pages.currentIndex() == index
        assert not dialog.grab().isNull()
        next(b for b in dialog.findChildren(QPushButton) if b.isDefault()).click()
    assert dialog.result() == 1
    profile = dict(settings=settings, id="mine", revision=2)
    bud = as_bud(profile)
    service = SimpleNamespace(rpc=lambda *_: profile)
    prompt = personal_prompt(service, "w", bud)
    assert "weekly" in prompt and "tests" in prompt
    profile["revision"] = 3
    with pytest.raises(PermissionError):
        personal_prompt(service, "w", bud)


def test_result_return_is_private_and_does_not_copy_logs():
    from types import SimpleNamespace as Obj

    from aedrova.desktop.personal_missions import return_outcome

    calls = []

    def enqueue(key, work, done):
        done(work())
        return True

    window = Obj(
        workspace_id="w",
        current_user=lambda: Obj(id="u"),
        account_dialog=Obj(service=Obj(rpc=lambda *args: calls.append(args))),
        connected=Obj(enqueue=enqueue),
    )
    dialog = Obj(
        window=window,
        personal_origin=("u", "w", "mine", "task"),
        request=Obj(toPlainText=lambda: "task"),
    )
    return_outcome(
        dialog,
        dict(ok=True, text="private logs", verification="passed"),
        idle=False,
        cancelled=False,
    )
    assert calls[0][1]["p_action"] == "outcome"
    assert "private logs" not in str(calls)
    assert calls[0][1]["p_data"]["p_body"] == "Checks passed"
    dialog.personal_origin = ("u", "other", "mine", "task")
    return_outcome(dialog, dict(ok=True), idle=False, cancelled=False)
    assert len(calls) == 1
