from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt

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


def test_locked_free_picker_explains_itself_when_clicked(qtbot):
    from PySide6.QtTest import QTest

    from aedrova.desktop.model_picker import LOCKED_NOTE
    from aedrova.desktop.tooltips import install_tooltips

    composer = Composer()
    qtbot.addWidget(composer)
    composer.show()
    picker = composer.models
    picker.set_catalog([], auto_only=True)
    tips = install_tooltips()
    tips.hide()
    QTest.mouseClick(picker, Qt.MouseButton.LeftButton)
    assert tips.owner is picker
    assert tips.tip.isVisible()
    assert tips.tip.text.text() == LOCKED_NOTE
    assert not getattr(picker, "panel", None)
    tips.hide()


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
    assert panel.reason.levels() == [None, "medium", "high"]
    panel.reason.choose("high")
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
    picker.set_catalog([dict(id=str(i), label=f"Choice {i}", provider="codex") for i in range(30)])
    picker.show()

    def wheel(widget, pixels=0, angle=0):
        point = widget.rect().center()
        event = QWheelEvent(
            point,
            widget.mapToGlobal(point),
            QPoint(0, pixels),
            QPoint(0, angle),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.ScrollUpdate,
            False,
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


EFFORT_ROWS = [
    dict(id="or-openai.sol", label="Sol", provider="codex", vendor="OpenAI", tier="Balanced"),
    dict(
        id="or-google.neon",
        label="Neon",
        provider="codex",
        vendor="Google",
        tier="Balanced",
        reasoning_efforts=["low", "medium", "high", "xhigh"],
    ),
]


def effort_picker(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.preferences = (
        QSettings(str(tmp_path / "models.ini"), QSettings.Format.IniFormat),
        "scope/",
    )
    picker.set_catalog(EFFORT_ROWS)
    return picker


def highlight(panel, index):
    for row in range(panel.models.count()):
        if panel.models.item(row).data(Qt.ItemDataRole.UserRole) == index:
            panel.models.setCurrentRow(row)
            return
    raise AssertionError(index)


def test_effort_level_applies_without_closing_and_shows_in_pill(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    highlight(panel, 2)
    assert panel.reason.isVisibleTo(panel)
    assert panel.reason.labels() == ["Auto", "Low", "Medium", "High", "Extra high"]
    panel.reason.click("high")
    assert panel.isVisible()
    assert picker.selection() == ("codex", "or-google.neon", "high")
    assert picker.label_text() == "Neon · High"
    assert "High" in picker.accessibleDescription()
    panel.reason.click(None)
    assert picker.selection() == ("codex", "or-google.neon")
    assert picker.label_text() == "Neon"
    panel.close()


def test_effort_is_shown_but_locked_for_auto_and_models_without_levels(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    for index in (0, 1):
        highlight(panel, index)
        assert panel.reason.isVisibleTo(panel)
        assert not panel.reason.slider.isEnabled()
        assert panel.reason.caption.text() == "Effort · Auto"
        assert "Pick a model" in panel.reason.slider.toolTip()
        assert panel.reason.value() is None
    highlight(panel, 2)
    assert panel.reason.slider.isEnabled()
    panel.close()
    assert picker.label_text() == "Aedrova Auto"


def test_effort_row_is_hidden_when_no_model_has_levels(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.set_catalog(
        [{k: v for k, v in r.items() if k != "reasoning_efforts"} for r in EFFORT_ROWS]
    )
    picker.showPopup()
    highlight(picker.panel, 0)
    assert not picker.panel.reason.isVisibleTo(picker.panel)
    picker.panel.close()


def test_effort_is_remembered_per_model(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.show()
    picker.showPopup()
    highlight(picker.panel, 2)
    picker.panel.reason.click("xhigh")
    picker.panel.close()
    picker.setCurrentIndex(1)
    assert picker.selection() == ("codex", "or-openai.sol")
    picker.setCurrentIndex(2)
    assert picker.selection() == ("codex", "or-google.neon", "xhigh")
    picker.showPopup()
    highlight(picker.panel, 1)
    highlight(picker.panel, 2)
    picker.panel.accept()
    assert picker.selection() == ("codex", "or-google.neon", "xhigh")
    fresh = model_picker.ModelPicker()
    qtbot.addWidget(fresh)
    fresh.preferences = picker.preferences
    fresh.set_catalog(EFFORT_ROWS)
    fresh.setCurrentIndex(2)
    assert fresh.selection() == ("codex", "or-google.neon", "xhigh")
    assert fresh.label_text() == "Neon · Extra high"


def test_narrow_pill_keeps_effort_and_elides_the_name(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.choose(("codex", "or-google.neon", "high"))
    picker.setFixedWidth(110)
    picker.show()
    text = picker.label_text(picker.fontMetrics(), 110 - 54)
    assert text.endswith("· High")


def test_effort_row_rebuilds_without_leftover_buttons(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    for _ in range(3):
        highlight(panel, 2)
        highlight(panel, 1)
        highlight(panel, 2)
    assert panel.reason.labels() == ["Auto", "Low", "Medium", "High", "Extra high"]
    assert panel.reason.slider.count() == 5
    panel.close()


def test_effort_slider_drags_and_snaps_to_the_nearest_level(qtbot, tmp_path):
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    picker = effort_picker(qtbot, tmp_path)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    highlight(panel, 2)
    slider = panel.reason.slider
    qtbot.waitExposed(panel)
    y = slider.height() // 2
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.stop_x(0), y))
    QTest.mouseMove(slider, QPoint(slider.stop_x(3) - 6, y))
    assert panel.reason.caption.text() == "Effort · High"
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.stop_x(3) - 6, y))
    assert picker.selection() == ("codex", "or-google.neon", "high")
    assert panel.isVisible()
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.stop_x(3), y))
    QTest.mouseMove(slider, QPoint(slider.width() + 80, y))
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.width() + 80, y))
    assert picker.selection() == ("codex", "or-google.neon", "xhigh")
    QTest.mouseClick(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.stop_x(1), y))
    assert picker.selection() == ("codex", "or-google.neon", "low")
    panel.close()


def test_effort_slider_follows_the_keyboard(qtbot, tmp_path):
    from PySide6.QtTest import QTest

    picker = effort_picker(qtbot, tmp_path)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    highlight(panel, 2)
    slider = panel.reason.slider
    assert slider.focusPolicy() & Qt.FocusPolicy.TabFocus
    for key, level in [
        (Qt.Key.Key_Right, "low"),
        (Qt.Key.Key_End, "xhigh"),
        (Qt.Key.Key_Left, "high"),
        (Qt.Key.Key_Home, None),
    ]:
        QTest.keyClick(slider, key)
        assert picker.effort == level
    panel.close()


def test_clicking_a_model_with_levels_keeps_the_panel_open_for_effort(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    neon = next(
        panel.models.item(i)
        for i in range(panel.models.count())
        if panel.models.item(i).data(Qt.ItemDataRole.UserRole) == 2
    )
    panel.models.setCurrentItem(neon)
    panel.models.itemClicked.emit(neon)
    assert panel.isVisible()
    assert picker.selection() == ("codex", "or-google.neon")
    assert panel.reason.isVisibleTo(panel)
    panel.reason.click("high")
    assert picker.selection() == ("codex", "or-google.neon", "high")
    # A second click on the chosen model closes the panel and keeps the level.
    panel.models.itemClicked.emit(neon)
    assert not panel.isVisible()
    assert picker.selection() == ("codex", "or-google.neon", "high")


def test_clicking_a_model_without_levels_still_closes(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    sol = next(
        panel.models.item(i)
        for i in range(panel.models.count())
        if panel.models.item(i).data(Qt.ItemDataRole.UserRole) == 1
    )
    panel.models.setCurrentItem(sol)
    panel.models.itemClicked.emit(sol)
    assert not panel.isVisible()
    assert picker.selection() == ("codex", "or-openai.sol")


def test_recent_shows_at_most_three_models(qtbot, tmp_path):
    rows = [
        dict(id=f"m{i}", label=f"Model {i}", provider="codex", vendor="OpenAI") for i in range(6)
    ]
    picker = effort_picker(qtbot, tmp_path)
    picker.set_catalog(rows)
    picker.write_list("Recent", [f"m{i}" for i in range(5)])  # saved before the limit
    picker.showPopup()
    panel = picker.panel
    items = [panel.models.item(i) for i in range(panel.models.count())]
    start = next(i for i, item in enumerate(items) if item.text() == "Recent")
    shown = []
    for item in items[start + 1 :]:
        if item.data(Qt.ItemDataRole.UserRole) is None:
            break
        shown.append(item.data(Qt.ItemDataRole.UserRole))
    assert len(shown) == 3
    panel.close()


def test_extra_high_effort_shows_a_usage_warning(qtbot, tmp_path):
    from aedrova.desktop.model_panel import EXTRA_HIGH_WARNING

    picker = effort_picker(qtbot, tmp_path)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    highlight(panel, 2)
    warning = panel.reason.warning
    assert not warning.isVisibleTo(panel)
    panel.reason.click("xhigh")
    assert warning.isVisibleTo(panel)
    assert warning.text() == EXTRA_HIGH_WARNING
    panel.reason.click("high")
    assert not warning.isVisibleTo(panel)
    highlight(panel, 0)  # Auto
    assert not warning.isVisibleTo(panel)
    panel.close()


def test_free_picker_shows_a_lock_left_of_the_aedrova_mark(qtbot, monkeypatch):
    from aedrova.desktop import icons

    composer = Composer()
    qtbot.addWidget(composer)
    composer.show()
    picker = composer.models
    painted = []
    real = icons.icon

    def spy(name, color):
        painted.append(name)
        return real(name, color)

    monkeypatch.setattr(icons, "icon", spy)
    picker.set_catalog([], auto_only=True)
    picker.grab()
    assert "lock" in painted
    assert picker.lock_rect().right() < picker.mark_rect().left()
    assert "Free" in picker.accessibleDescription()

    painted.clear()
    picker.set_catalog([{"id": "gpt-6.2-sol", "label": "GPT-6.2 Sol", "provider": "codex"}])
    picker.grab()
    assert "lock" not in painted


def test_lock_icon_draws_something():
    from aedrova.desktop.icons import icon

    image = icon("lock", "#000000").pixmap(20, 20).toImage()
    assert any(
        image.pixelColor(x, y).alpha() for x in range(image.width()) for y in range(image.height())
    )
