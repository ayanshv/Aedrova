import pytest
from test_connected import setup

from aedrova.desktop.task_model import TaskModelCard, suggestion

ROWS = [
    dict(id="quick", provider="codex", vendor="OpenAI", label="Fast test", tier="Fast"),
    dict(id="full", provider="codex", vendor="Anthropic", label="Full test", tier="Flagship"),
]


@pytest.mark.parametrize("kind", ["image", "video", "audio"])
def test_media_requires_explicit_support(kind):
    text = f"Generate a new {kind}"
    source = ("codex", "quick")
    assert not suggestion(ROWS, source, text)
    rows = [ROWS[0], dict(ROWS[1], supported_tasks=[kind])]
    assert suggestion(rows, source, text)[0] == ("codex", "full")
    assert not suggestion(rows, ("codex", "auto"), text)
    assert not suggestion(rows, source, f"Build a {kind} player")
    assert not suggestion(rows, source, "What is a good name?")


@pytest.mark.parametrize("action", ["accept", "keep", "revoked"])
def test_request_scoped_switch(qtbot, tmp_path, monkeypatch, action):
    window, _ = setup(qtbot, tmp_path)
    picker = window.composer.models
    picker.set_catalog(ROWS)
    picker.setCurrentIndex(1)
    sent, launched, builds = [], [], []
    monkeypatch.setattr(window.connected, "send", lambda *a, **k: sent.append(a) or "id")
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.start_analysis", lambda *a, **k: launched.append(k) or True
    )
    monkeypatch.setattr(window, "_begin_build", lambda *a, **k: builds.append(k) or True)
    assert window.start_agent_request("@Aedrova create slides for launch", composer=window.composer)
    assert len(sent) == 1 and not launched
    card = window.agent_feed.rows[-1]
    assert isinstance(card, TaskModelCard)
    assert "Full test" in card.detail.text()
    if action == "revoked":
        picker.set_catalog(ROWS[:1])
        card.accept.click()
        assert not launched
        return
    getattr(card, action).click()
    assert len(launched) == len(sent) == 1
    expected = ("codex", "full" if action == "accept" else "quick")
    assert launched[0]["model"] == expected
    launched[0]["on_build"]()
    assert builds[0]["model"] == expected
    assert picker.selection() == ("codex", "quick")
    assert window.start_agent_request("@Aedrova summarize yesterday", composer=window.composer)
    assert launched[-1]["model"] == picker.selection()


@pytest.mark.parametrize(
    ("prompt", "reason"),
    [
        ("Draw a vector logo", "vector graphics"),
        ("Make an animated video", "animation"),
        ("Create a sound effect", "sound effect"),
        ("Create a pitch deck", "slide deck"),
        ("Refactor the entire backend", "code change"),
    ],
)
def test_local_project_tasks_use_the_building_route(prompt, reason, monkeypatch):
    monkeypatch.setattr("aedrova.desktop.task_model.shutil.which", lambda _: "ffmpeg")
    assert reason in suggestion(ROWS, ("codex", "quick"), prompt)[1]
    assert not suggestion(ROWS, ("codex", "full"), prompt)


def test_visual_suggestion_uses_qualified_screenshot_support():
    from aedrova.desktop.task_model import build_kind

    assert build_kind("debug a crash") == "debug"
    assert build_kind("refactor the repository") == "repository"
    rows = [ROWS[1], dict(ROWS[0], screenshots=True)]
    choice = ("codex", "full")
    assert suggestion(rows, choice, "Check the responsive layout")[0] == ("codex", "quick")
    assert not suggestion(ROWS, choice, "Check the responsive layout")
