import os
from pathlib import Path

import pytest
from test_connected import setup

from aedrova.desktop.bud_chat import BudChat
from aedrova.desktop.personal_bud import as_bud


@pytest.mark.parametrize("mode,character", [("light", "Kip"), ("dark", "Lux")])
def test_companion_surface(qtbot, tmp_path, mode, character, monkeypatch):
    window, service = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages) and not window.connected.current_action)
    window.set_theme(mode, persist=False)
    profile = dict(
        id="mine",
        revision=1,
        settings=dict(
            name="Pip",
            capabilities={"research": ""},
            character=character,
            color="Iris" if mode == "dark" else "Jade",
        ),
    )
    service.rpc = lambda *args: []
    chat = BudChat(window, as_bud(profile))
    qtbot.addWidget(chat)
    chat.show()
    qtbot.waitUntil(lambda: chat.loaded)

    def save(name):
        qtbot.wait(250)
        if os.getenv("BUD_SHOTS"):
            assert chat.grab().save(str(Path(os.environ["BUD_SHOTS"]) / f"{name}-{mode}.png"))

    assert not chat.composer.editor.isReadOnly()
    save("welcome")
    chat.history = [
        dict(role=role, body=text, id=str(i), created_at="2026-12-16T17:24:00Z")
        for i, (role, text) in enumerate(
            [
                ("user", "what do we actually need to learn from friday’s pilot?"),
                ("assistant", "I’d watch what they do after the first reply."),
                (
                    "assistant",
                    "If they ask a follow-up without us nudging them, that’s a good sign."
                    " If they close the chat, I’d ask what they expected to happen next.",
                ),
                ("user", "should we walk them through setup first?"),
                (
                    "assistant",
                    "I’d give them a minute on their own. If we have to explain the "
                    "first screen, that’s the bit we need to fix.",
                ),
                ("user", "and if they get stuck?"),
                ("assistant", "Ask **“What were you looking for?”** Then let them show us."),
            ]
        )
    ]
    chat.render()
    save("conversation")
    original = list(chat.history)
    chat.composer.editor.setPlainText("draft")
    chat.selector.click()
    assert len(chat.selector.options) == 7 and "auto" not in chat.selector.options
    qtbot.waitUntil(lambda: chat.selector.popup.isVisible())
    if os.getenv("BUD_SHOTS"):
        assert chat.selector.popup.grab().save(
            str(Path(os.environ["BUD_SHOTS"]) / f"selector-{mode}.png")
        )
    chat.selector.options["acquisition"].click()
    assert chat.selector.mode == "acquisition"
    assert chat.selector.prefs.value(chat.selector.key) == "acquisition"
    assert chat.composer.editor.toPlainText() == "draft"
    assert chat.bud["portrait"][0] == character
    qtbot.wait(150)
    save("specialist")
    chat.send("Put on your Research hat.")
    assert chat.selector.mode == "research"
    assert chat.history == original
    chat.selector.choose("general")
    chat.composer.editor.clear()
    lens = chat.name_lens
    assert lens.accessibleName() == "Open Pip’s profile"
    assert abs(lens.mapTo(chat, lens.rect().center()).x() - chat.width() / 2) < 3
    if os.getenv("BUD_SHOTS"):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QColor, QPainter, QPixmap

        header = lens.parentWidget()
        detail = QPixmap((header.width() + 40) * 3, (header.height() + 20) * 3)
        detail.setDevicePixelRatio(3)
        detail.fill(QColor("#191919" if mode == "dark" else "#ffffff"))
        with QPainter(detail) as painter:
            header.render(painter, QPoint(20, 10), renderFlags=header.RenderFlag.DrawChildren)
        assert detail.save(str(Path(os.environ["BUD_SHOTS"]) / f"glass-{mode}.png"))
    assert chat.rows.count() == 8

    def append(action, params):
        if action == "personal_bud":
            return profile
        data = params["p_data"]
        return dict(
            id=data["p_id"],
            body=data["p_body"],
            role="assistant" if data.get("p_reply_to") else "user",
            created_at="2026-12-16T17:25:00Z",
        )

    service.rpc = append
    from aedrova.desktop.bud_web import PublicSearch

    class Delayed(PublicSearch):
        def run(self):
            self.signals.started_reading.emit()
            self.cancelled.wait(6)
            self.signals.finished.emit({"text": "Late"})

    def reply(question, include_workspace):
        chat.start_reply(Delayed("hey"), question)

    monkeypatch.setattr(chat, "answer_locally", reply)
    qtbot.keyClicks(chat.composer.editor, "hey")
    save("compose")
    send = chat.composer.send
    assert send.isEnabled()
    assert send.geometry().center().y() == chat.composer.rect().center().y()
    assert send.width() == send.height()
    assert send.x() == chat.composer.width() - send.width() - send.y()
    chat.composer.send.click()
    qtbot.waitUntil(lambda: chat.thinking.isVisible(), timeout=3000)
    assert chat.last_user.receipt.text().startswith("Read")
    save("typing")
    chat.preview_reply(chat.job, "Hey")
    chat.preview_reply(chat.job, "Hey, how’d the pilot go?")
    assert not chat.thinking.isVisible()
    assert chat.reply_preview.answer.toPlainText() == "Hey, how’d the pilot go?"
    qtbot.wait(60)
    assert chat.reply_preview.frame.width() < chat.width() // 2
    chat.preview_reply(chat.job, "Hey, how’d the pilot go?\n\nDid they finish setup?")
    assert chat.reply_preview.intro[1].toPlainText() == "Hey, how’d the pilot go?"
    assert chat.reply_preview.answer.toPlainText() == "Did they finish setup?"
    assert chat.stop.isEnabled()
    chat.stop.click()
    qtbot.waitUntil(lambda: chat.job is None)
    assert chat.history[-1]["body"] == "hey"
    assert not chat.composer.editor.isReadOnly()
    chat.history.pop()
    chat.render()
    if os.getenv("BUD_LIVE"):
        from PySide6.QtWidgets import QInputDialog

        monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("robotics", True))
        chat.public_search()
        qtbot.waitUntil(lambda: len(chat.history) == 9, timeout=40000)
        assert len(chat.activity.items) in (1, 4)
        assert any(status == "Completed" for _, status in chat.activity.items.values())
        chat.activity.toggle.click()
        save("research")
        chat.activity.toggle.click()
        assert chat.activity.scroll.isHidden()
    chat.reject()


def test_public_references():
    from aedrova.desktop.bud_conversation import safe_url
    from aedrova.desktop.bud_web import WebStream

    for url in (
        "javascript:alert(1)",
        "https://localhost/",
        "http://example.org",
        "https://example.org/?token=abc",
        "https://127.0.0.1/",
    ):
        assert not safe_url(url)
    seen = []
    stream = WebStream(str, seen.append)
    for url in ["https://news.ycombinator.com/item?id=123"] * 2 + ["file:///tmp/a"]:
        stream.observe_web(
            dict(
                type="response.output_text.annotation.added",
                annotation=dict(url=url, title="Story"),
            )
        )
    assert len(seen) == 1 and seen[0]["status"] == "Cited"


def test_private_teammate_prompt(monkeypatch):
    from types import SimpleNamespace

    from test_connected import snapshot

    from aedrova.desktop.dot_analysis import QueryJob

    profile = dict(
        id="mine",
        revision=1,
        settings=dict(
            character="Lux",
            color="Jade",
            name="Pip",
            instructions="Keep it direct",
            capabilities={"research": "cite"},
        ),
    )
    service = SimpleNamespace(
        user=SimpleNamespace(id="u"),
        context_snapshot=lambda _: snapshot(),
        close_context=lambda: None,
        rpc=lambda *_: profile,
    )
    monkeypatch.setattr("aedrova.desktop.dot_analysis.application_ai_origin", lambda: "")
    task = "Should we bring a demo?"
    job = QueryJob(
        service,
        "w",
        "",
        task,
        "codex",
        bud=as_bud(profile),
        private_history=[dict(role="user", body="Friday’s pilot"), dict(role="user", body=task)],
        include_workspace=False,
    )
    seen = []

    def answer(provider, project, prompt, **kwargs):
        seen.append((prompt, kwargs["context"]))
        return "Yeah, one flow is enough."

    monkeypatch.setattr(job.runner, "answer", answer)
    results = []
    job.signals.finished.connect(results.append)
    job.run()
    assert results == [{"text": "Yeah, one flow is enough."}]
    prompt, history = seen[0]
    assert "workspace assistant" not in prompt
    assert "one-to-one startup team chat" in prompt and "Keep it direct" in prompt
    assert "Friday’s pilot" in history and task not in history
    assert prompt.endswith('"Should we bring a demo?"')


def test_private_dm_watch(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "aedrova.desktop.bud_watch.public_destinations",
        lambda topic: [[topic, "https://studio.example/news"]],
    )
    window, service = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: bool(window.channel.messages) and not window.connected.current_action)
    window.set_theme("dark", persist=False)
    profile = dict(
        id="mine",
        revision=1,
        settings=dict(name="Pip", capabilities={"research": ""}, character="Lux", color="Iris"),
    )
    messages = []
    missions = []

    def rpc(name, params):
        if name == "personal_bud":
            return profile
        action = params["p_action"]
        data = params["p_data"]
        if action == "history":
            return messages.copy()
        if action == "append":
            row = dict(
                id=data["p_id"],
                body=data["p_body"],
                role="assistant" if data.get("p_reply_to") else "user",
                created_at="2026-12-17T17:25:00Z",
            )
            messages.append(row)
            return row
        if action == "create":
            missions.append(dict(id="a", mine=True, enabled=True, objective=data["p_body"], **data))
        return dict(missions=missions)

    service.rpc = rpc
    chat = BudChat(window, as_bud(profile))
    qtbot.addWidget(chat)
    chat.show()
    qtbot.waitUntil(lambda: chat.loaded)
    chat.send("Can you keep an eye out for weekend startup events daily?")
    qtbot.waitUntil(lambda: len(chat.history) == 2)
    assert missions[0]["shared"] is False and missions[0]["source"] == "Public web"
    if os.getenv("BUD_SHOTS"):
        qtbot.wait(500)
        chat.grab().save(str(Path(os.environ["BUD_SHOTS"]) / "dm-watch.png"))
    chat.send("Track robotics hourly")
    qtbot.waitUntil(lambda: len(chat.history) == 4)
    assert len(missions) == 2 and "I’ll check the web" in messages[-1]["body"]
    assert missions[1]["minutes"] == 60
    assert missions[1]["destinations"] == [["robotics", "https://studio.example/news"]]
    messages.append(
        dict(id="new", role="assistant", body="A new finding", created_at="2026-12-17T17:26:00Z")
    )
    chat.refresh_inbox()
    qtbot.waitUntil(lambda: len(chat.history) == 5)
    if os.getenv("BUD_LIVE"):
        chat.send("Search the web for Bay Area startup accelerator applications")
        qtbot.waitUntil(lambda: len(chat.history) == 7, timeout=40000)
        assert "https://" in chat.history[-1]["body"]
        assert len(chat.activity.items) == 1
        if os.getenv("BUD_SHOTS"):
            qtbot.wait(500)
            chat.grab().save(str(Path(os.environ["BUD_SHOTS"]) / "general-web.png"))
    chat.reject()


def test_direct_web_request():
    from aedrova.desktop.bud_web import public_topic, search_request

    assert search_request("Could you search the web for startup programs?") == "startup programs"
    assert search_request("look up founder events") == "founder events"
    assert search_request("Don't search for funding") is None
    assert search_request("How do I search for investors?") is None
    assert not public_topic(search_request("search for private@example.com"))


def test_research_reply_prioritizes_programs_without_claiming_openings():
    from aedrova.desktop.search_reply import research_reply

    body = research_reply(
        "startup accelerators",
        [
            ("Accelerator jobs", "https://jobs.example/", ""),
            ("Top accelerators", "https://list.example/", ""),
            ("Founder Accelerator", "https://founder.example/", ""),
        ],
    )
    assert body.index("founder.example") < body.index("list.example")
    assert "haven’t confirmed" in body and "jobs.example" not in body
