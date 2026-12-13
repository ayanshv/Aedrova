from types import SimpleNamespace

import pytest

from aedrova.agents.managed import ManagedClient
from aedrova.desktop import model_picker
from aedrova.desktop.conversation import Composer


def test_composer_model_picker_uses_workspace_catalog(qtbot):
    composer = Composer()
    qtbot.addWidget(composer)
    picker = composer.models
    assert picker.selection() is None

    picker.set_catalog(
        [
            {"id": "gpt-6.2-sol", "label": "GPT-6.2 Sol", "provider": "codex"},
            {"id": "claude-opus-5-5", "label": "Claude Opus 5.5", "provider": "claude_code"},
        ]
    )
    assert picker.selection() == ("codex", "auto")
    picker.setCurrentIndex(2)
    assert picker.selection() == ("claude_code", "claude-opus-5-5")


def test_managed_access_rejects_explicit_model_mismatch(monkeypatch):
    client = ManagedClient("https://example.test", "user-token")
    captured = SimpleNamespace()

    def request_run(body, cancelled):
        captured.body = body
        return {
            "base_url": "https://example.test/gateway/codex/v1",
            "model": "gpt-6.2-sol",
            "id": "r" * 32,
            "token": "t" * 48,
            "limits": {"output_tokens": 8192},
        }

    monkeypatch.setattr(client, "request_run", request_run)
    with pytest.raises(RuntimeError, match="different model"):
        client.begin("workspace", "codex", "unique-request", model="gpt-6.3-astra")
    assert captured.body["model"] == "gpt-6.3-astra"
    assert client._run_id == "r" * 32  # The caller can still close the refused run.


def test_free_picker_stays_visible_with_only_auto(qtbot):
    composer = Composer()
    qtbot.addWidget(composer)
    picker = composer.models
    picker.set_catalog([], auto_only=True)
    assert not picker.isHidden()
    assert not picker.isEnabled()
    assert picker.selection() == ("codex", "auto")
    assert picker.count() == 1


@pytest.mark.parametrize(
    ("model", "provider", "flagged"),
    [("gpt-6.3-astra", "codex", True), ("claude-fable-5", "claude_code", False)],
)
def test_paid_picker_warns_about_high_usage(qtbot, model, provider, flagged):
    composer = Composer()
    qtbot.addWidget(composer)
    picker = composer.models
    picker.set_catalog(
        [
            {
                "id": model,
                "label": model,
                "provider": provider,
                "high_usage": flagged,
            },
        ]
    )
    assert picker.isEnabled()
    assert "High usage" in picker.itemText(1)
    picker.setCurrentIndex(1)
    assert "uses more of your seat’s AI allowance" in picker.toolTip()
    assert picker.accessibleDescription() == picker.toolTip()
    from aedrova.desktop.tooltips import install_tooltips

    composer.resize(680, 180)
    composer.show()
    qtbot.waitExposed(composer)
    tips = install_tooltips()
    picker.activated.emit(1)
    assert tips.tip.isVisible() and tips.owner is picker
    assert tips.tip.text.text() == picker.toolTip()
    rect = picker.rect().translated(picker.mapToGlobal(picker.rect().topLeft()))
    assert not tips.tip.geometry().intersects(rect)
    picker.setCurrentIndex(0)
    assert not tips.tip.isVisible()
    assert "uses more" not in picker.toolTip()


def test_auto_accepts_haiku_on_the_claude_gateway(monkeypatch):
    client = ManagedClient("https://example.test", "user-token")
    monkeypatch.setattr(
        client,
        "request_run",
        lambda *_: {
            "provider": "claude_code",
            "model": "claude-haiku-5-5",
            "base_url": "https://example.test/gateway/claude_code",
            "id": "r" * 32,
            "token": "t" * 48,
            "limits": {"output_tokens": 2048},
        },
    )
    access = client.begin("workspace", "codex", "unique-request", model="auto")
    assert (access.provider, access.model) == ("claude_code", "claude-haiku-5-5")


def test_search_and_effort_follow_build_and_reset_on_workspace_change(qtbot):
    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    rows = [
        dict(id="or-openai.sol", label="Sol", provider="codex", vendor="OpenAI", tier="Balanced"),
        dict(
            id="or-google.neon",
            label="Neon",
            provider="codex",
            vendor="Google",
            tier="Balanced",
            reasoning_efforts=["medium", "high"],
        ),
    ]
    picker.set_catalog(rows)
    picker.showPopup()
    panel = picker.panel
    panel.search.setText("absent")
    assert not panel.apply.isEnabled()
    panel.search.setText("GOOGLE")
    assert panel.models.count() == 2
    assert panel.reason.count() == 3
    panel.reason.setCurrentIndex(2)
    panel.apply.click()
    assert picker.selection() == ("codex", "or-google.neon", "high")
    second = model_picker.ModelPicker()
    qtbot.addWidget(second)
    second.set_catalog(rows)
    second.choose(picker.selection())
    assert second.selection() == picker.selection()
    second.set_catalog(rows, auto_only=True)
    assert second.selection() == ("codex", "auto")
    assert second.count() == 1 and not second.isEnabled()


def test_favorites_and_recent_respect_filtered_catalog(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.preferences = (
        QSettings(str(tmp_path / "models.ini"), QSettings.Format.IniFormat),
        "scope/",
    )
    rows = [dict(id="or-sol", label="Sol", vendor="OpenAI", provider="codex")]
    picker.set_catalog(rows)
    picker.showPopup()
    panel = picker.panel
    panel.models.setCurrentRow(2)
    panel.favorite.click()
    panel.apply.click()
    assert picker.read_list("Favorites") == picker.read_list("Recent") == ["or-sol"]
    picker.showPopup()
    assert panel.models.count() == 7
    panel.close()
    picker.set_catalog([dict(id="or-gem", label="Gemini", vendor="Google", provider="codex")])
    picker.showPopup()
    assert panel.models.count() == 3
    assert picker.selection() == ("codex", "auto")
    panel.close()


def test_workspace_admin_saves_provider_restrictions(qtbot, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QWidget

    from aedrova.desktop.model_admin import ModelAdmin

    requests = []
    monkeypatch.setattr(ModelAdmin, "fetch", lambda self, policy=None: requests.append(policy))
    owner = QWidget()
    qtbot.addWidget(owner)
    usage = SimpleNamespace(scope=object(), window=owner)
    dialog = ModelAdmin(usage)
    dialog.loaded(
        {
            "providers": [],
            "models": [],
            "catalog": [dict(router_id="openai/gpt", label="GPT", vendor="OpenAI")],
        },
        True,
    )
    dialog.items["providers"]["OpenAI"].setCheckState(0, Qt.CheckState.Unchecked)
    dialog.submit()
    assert requests == [None, {"providers": ["OpenAI"], "models": []}]


@pytest.mark.parametrize("thread,width", [(False, 680), (True, 360)])
def test_inline_picker_selects_with_one_click(qtbot, thread, width):
    from PySide6.QtCore import Qt

    composer = Composer(thread=thread)
    qtbot.addWidget(composer)
    composer.resize(width, 180)
    composer.show()
    picker = composer.models
    picker.set_catalog([dict(id="sol", label="GPT Sol", provider="codex", vendor="OpenAI")])
    composer.layout().activate()
    assert 0 < composer.send.x() - picker.geometry().right() < 24
    assert picker.geometry().center().y() == composer.send.geometry().center().y()
    picker.showPopup()
    listing = picker.panel.models
    assert picker.panel.windowFlags() & Qt.WindowType.NoDropShadowWindowHint
    assert picker.panel.frameWidth() == listing.frameWidth() == 0
    assert listing.item(0).text() == "Aedrova Auto"
    assert not listing.item(0).icon().pixmap(16, 16).isNull()
    qtbot.mouseClick(
        listing.viewport(),
        Qt.MouseButton.LeftButton,
        pos=listing.visualItemRect(listing.item(2)).center(),
    )
    assert picker.selection() == ("codex", "sol")
    assert not picker.panel.isVisible()


@pytest.mark.parametrize("width", [36, 180])
def test_closed_picker_paints_selected_brand(qtbot, width, monkeypatch):
    from aedrova.desktop import model_panel

    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog([dict(id="sol", label="GPT Sol", provider="codex", vendor="OpenAI")])
    picker.setFixedWidth(width)
    picker.show()
    icons = []
    original = model_panel.model_icon

    def record(widget, index, theme):
        mark = original(widget, index, theme)
        icons.append((index, mark.cacheKey()))
        return mark

    monkeypatch.setattr(model_panel, "model_icon", record)
    for i in (0, 1, 0):
        picker.setCurrentIndex(i)
        picker.grab()
        assert icons[-1][0] == i
        assert icons[-1][1]
    assert len({key for _, key in icons}) == 2


def test_scroll_dropdown_without_changing_model(qtbot):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog(
        [dict(id=str(i), label=f"Choice {i}", provider="codex") for i in range(30)]
    )
    picker.show()

    def wheel(widget, pixels=0, angle=0):
        point = widget.rect().center()
        event = QWheelEvent(
            point, widget.mapToGlobal(point), QPoint(0, pixels), QPoint(0, angle),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.ScrollUpdate, False,
        )
        QApplication.sendEvent(widget, event)

    wheel(picker, angle=-120)
    assert picker.currentIndex() == 0
    picker.showPopup()
    listing = picker.panel.models
    bar = listing.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 100)
    wheel(listing.viewport(), pixels=-9, angle=-120)
    assert bar.value() == 9
    wheel(listing.viewport(), angle=-120)
    assert bar.value() == 44
    wheel(picker.panel, pixels=4)
    assert bar.value() == 40
    wheel(listing.viewport(), pixels=-5000)
    assert bar.value() == bar.maximum()
    wheel(listing.viewport(), pixels=10)
    assert bar.value() == bar.maximum() - 10
    assert picker.currentIndex() == listing.currentRow() == 0
    picker.panel.search.setText("Choice 22")
    assert bar.value() == 0
    picker.panel.close()
