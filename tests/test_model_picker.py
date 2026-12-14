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


def test_picker_is_always_in_the_composer(qtbot):
    """Before the catalog loads, or when it fails or comes back empty, Auto is still offered."""
    composer = Composer()
    qtbot.addWidget(composer)
    picker = composer.models
    assert not picker.isHidden()
    assert picker.isEnabled()
    assert picker.currentText() == "Aedrova Auto"
    picker.set_catalog([{"id": "gpt-6.2-sol", "label": "GPT-6.2 Sol", "provider": "codex"}])
    picker.set_catalog([])
    assert not picker.isHidden()
    assert picker.currentText() == "Aedrova Auto"
    assert picker.selection() is None  # no catalog: the request names no model


def test_picker_always_holds_our_models(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    from aedrova.desktop.model_defaults import DEFAULT_MODELS

    composer = Composer()
    qtbot.addWidget(composer)
    picker = composer.models
    assert picker.count() == 1 + len(DEFAULT_MODELS) == 22
    assert picker.itemText(1).startswith(DEFAULT_MODELS[0]["label"])
    picker.setCurrentIndex(2)
    assert picker.selection() == ("codex", DEFAULT_MODELS[1]["id"])

    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    picker.preferences = (settings, "modelPicker/u/w/")
    served = [{"id": "or-x", "label": "Served Model", "provider": "codex"}]
    picker.set_catalog(served)
    picker.set_catalog([])  # the next fetch fails: keep what the workspace last offered
    assert [picker.itemText(i) for i in range(picker.count())] == ["Aedrova Auto", "Served Model"]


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
    # The Google provider row, its group header and its model.
    assert panel.models.count() == 3
    panel.apply.click()
    assert picker.selection() == ("codex", "or-google.neon")
    picker.effort = "high"  # what the effort chip sets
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


MIXED = [
    dict(id="or-openai.sol", label="Sol", provider="codex", vendor="OpenAI", tier="Balanced"),
    dict(id="or-openai.astra", label="Astra", provider="codex", vendor="OpenAI", tier="Flagship"),
    dict(id="or-anthropic.opus", label="Opus", provider="codex", vendor="Anthropic"),
    dict(id="or-google.neon", label="Neon", provider="codex", vendor="Google"),
]


def rows_of(panel):
    from PySide6.QtCore import Qt

    from aedrova.desktop.model_panel import KIND

    listing = panel.models
    return [
        (listing.item(i).data(KIND), listing.item(i).data(Qt.ItemDataRole.UserRole))
        for i in range(listing.count())
    ]


def click(qtbot, panel, row):
    from PySide6.QtCore import Qt

    listing = panel.models
    qtbot.mouseClick(
        listing.viewport(),
        Qt.MouseButton.LeftButton,
        pos=listing.visualItemRect(listing.item(row)).center(),
    )


def test_panel_opens_on_providers_then_their_models(qtbot):
    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog(MIXED)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    assert rows_of(panel) == [
        (None, 0),
        (None, None),  # "Or choose a model"
        ("provider", None),
        ("provider", None),
        ("provider", None),
    ]
    assert [panel.models.item(i).text() for i in range(2, 5)] == ["OpenAI", "Anthropic", "Google"]
    assert panel.models.item(2).toolTip() == "2 models"

    click(qtbot, panel, 2)  # OpenAI
    assert panel.isVisible()
    assert rows_of(panel) == [("back", None), (None, 1), (None, 2)]
    click(qtbot, panel, 2)
    assert picker.selection() == ("codex", "or-openai.astra")
    assert not panel.isVisible()


def test_back_row_and_escape_return_to_providers(qtbot):
    from PySide6.QtCore import Qt

    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog(MIXED)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    click(qtbot, panel, 3)  # Anthropic
    assert rows_of(panel) == [("back", None), (None, 3)]
    click(qtbot, panel, 0)
    assert panel.vendor is None and len(rows_of(panel)) == 5
    click(qtbot, panel, 4)  # Google
    qtbot.keyClick(panel, Qt.Key.Key_Escape)
    assert panel.isVisible() and panel.vendor is None
    qtbot.keyClick(panel, Qt.Key.Key_Escape)
    assert not panel.isVisible()


def test_search_finds_models_across_every_provider(qtbot):
    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog(MIXED)
    picker.showPopup()
    panel = picker.panel
    panel.search.setText("neon")
    assert [i for kind, i in rows_of(panel) if kind is None and i] == [4]
    panel.search.setText("openai")  # a provider name finds the provider and its models
    assert [i for kind, i in rows_of(panel) if kind is None and i] == [1, 2]
    assert [kind for kind, _ in rows_of(panel)].count("provider") == 1
    panel.search.clear()
    assert rows_of(panel)[2][0] == "provider"


def test_one_provider_skips_the_provider_step(qtbot):
    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog(MIXED[:2])
    picker.showPopup()
    assert [i for kind, i in rows_of(picker.panel) if kind is None and i is not None] == [0, 1, 2]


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
    for _ in range(2):
        for row in range(panel.models.count()):
            if panel.models.item(row).data(Qt.ItemDataRole.UserRole) == index:
                panel.models.setCurrentRow(row)
                return
        # The panel opens on providers: open this model's provider, as a person would.
        panel.open_vendor(panel.picker.rows[index].get("vendor"))
    raise AssertionError(index)


def effort(qtbot, picker):
    """Open the composer's effort chip and return its slider row."""
    picker.chip.open()
    popover = picker.chip.popover
    assert popover.isVisible()
    return popover.reason


def placed(qtbot, tmp_path):
    """A picker with its effort chip beside it, as the composer lays them out."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QHBoxLayout, QWidget

    host = QWidget()
    qtbot.addWidget(host)  # owns the picker and its chip
    row = QHBoxLayout(host)
    picker = model_picker.ModelPicker()
    picker.preferences = (
        QSettings(str(tmp_path / "models.ini"), QSettings.Format.IniFormat),
        "scope/",
    )
    picker.set_catalog(EFFORT_ROWS)
    row.addWidget(picker)
    row.addWidget(picker.chip)
    host.show()
    picker.host = host  # keep the window alive for the test
    return picker


def test_chip_shows_only_for_models_with_levels(qtbot, tmp_path):
    picker = placed(qtbot, tmp_path)
    chip = picker.chip
    assert not chip.isVisible()  # Aedrova Auto
    picker.setCurrentIndex(1)
    assert not chip.isVisible()  # no levels
    picker.setCurrentIndex(2)
    assert chip.isVisible() and chip.text() == "Effort"
    assert picker.label_text() == "Neon"  # the model pill names the model only


def test_an_unplaced_chip_never_becomes_its_own_window(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.setCurrentIndex(2)
    assert picker.chip.parentWidget() is None and not picker.chip.isVisible()


def test_chip_sets_effort_without_the_model_panel(qtbot, tmp_path):
    picker = placed(qtbot, tmp_path)
    picker.setCurrentIndex(2)
    reason = effort(qtbot, picker)
    assert reason.labels() == ["Auto", "Low", "Medium", "High", "Extra high"]
    reason.click("high")
    assert picker.selection() == ("codex", "or-google.neon", "high")
    assert picker.chip.text() == "High"
    assert "High" in picker.accessibleDescription()
    assert picker.chip.popover.isVisible()  # stays open while the slider moves
    reason.click(None)
    assert picker.selection() == ("codex", "or-google.neon")
    assert picker.chip.text() == "Effort"


def test_model_panel_has_no_effort_slider(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.showPopup()
    assert not hasattr(picker.panel, "reason")
    picker.panel.close()


def test_effort_is_remembered_per_model(qtbot, tmp_path):
    picker = placed(qtbot, tmp_path)
    picker.setCurrentIndex(2)
    effort(qtbot, picker).click("xhigh")
    picker.chip.popover.close()
    picker.setCurrentIndex(1)
    assert picker.selection() == ("codex", "or-openai.sol")
    picker.setCurrentIndex(2)
    assert picker.selection() == ("codex", "or-google.neon", "xhigh")
    picker.showPopup()
    highlight(picker.panel, 2)
    picker.panel.accept()  # picking the same model again keeps its level
    assert picker.selection() == ("codex", "or-google.neon", "xhigh")
    fresh = model_picker.ModelPicker()
    qtbot.addWidget(fresh)
    fresh.preferences = picker.preferences
    fresh.set_catalog(EFFORT_ROWS)
    fresh.setCurrentIndex(2)
    assert fresh.selection() == ("codex", "or-google.neon", "xhigh")
    assert fresh.chip.text() == "Extra high"


def test_effort_slider_drags_and_snaps_to_the_nearest_level(qtbot, tmp_path):
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    picker = placed(qtbot, tmp_path)
    picker.setCurrentIndex(2)
    reason = effort(qtbot, picker)
    slider = reason.slider
    qtbot.waitExposed(picker.chip.popover)
    y = slider.height() // 2
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.stop_x(0), y))
    QTest.mouseMove(slider, QPoint(slider.stop_x(3) - 6, y))
    assert reason.caption.text() == "Effort · High"
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.stop_x(3) - 6, y))
    assert picker.selection() == ("codex", "or-google.neon", "high")
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.stop_x(3), y))
    QTest.mouseMove(slider, QPoint(slider.width() + 80, y))
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.width() + 80, y))
    assert picker.selection() == ("codex", "or-google.neon", "xhigh")
    QTest.mouseClick(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.stop_x(1), y))
    assert picker.selection() == ("codex", "or-google.neon", "low")


def test_effort_slider_follows_the_keyboard(qtbot, tmp_path):
    from PySide6.QtTest import QTest

    picker = placed(qtbot, tmp_path)
    picker.setCurrentIndex(2)
    slider = effort(qtbot, picker).slider
    assert slider.focusPolicy() & Qt.FocusPolicy.TabFocus
    for key, level in [
        (Qt.Key.Key_Right, "low"),
        (Qt.Key.Key_End, "xhigh"),
        (Qt.Key.Key_Left, "high"),
        (Qt.Key.Key_Home, None),
    ]:
        QTest.keyClick(slider, key)
        assert picker.effort == level
    QTest.keyClick(picker.chip.popover, Qt.Key.Key_Escape)
    assert not picker.chip.popover.isVisible()


def test_extra_high_effort_shows_a_usage_warning(qtbot, tmp_path):
    from aedrova.desktop.effort_chip import NOTE
    from aedrova.desktop.model_panel import EXTRA_HIGH_WARNING

    picker = placed(qtbot, tmp_path)
    picker.setCurrentIndex(2)
    reason = effort(qtbot, picker)
    popover = picker.chip.popover
    height = popover.height()
    assert popover.footer.text() == NOTE
    reason.click("xhigh")
    assert popover.footer.text() == EXTRA_HIGH_WARNING
    assert popover.footer.property("warning") is True
    assert not reason.warning.isVisibleTo(popover)  # said once, in the footer
    assert popover.height() == height  # nothing jumps
    reason.click("high")
    assert popover.footer.text() == NOTE


def test_popover_names_every_level_under_its_stop(qtbot, tmp_path):
    picker = placed(qtbot, tmp_path)
    picker.setCurrentIndex(2)
    reason = effort(qtbot, picker)
    popover = picker.chip.popover
    assert not reason.caption.isVisibleTo(popover)
    assert popover.level.text() == "Auto"
    spots = popover.stops.spots()
    assert len(spots) == 5
    lefts = [rect.left() for rect, _ in spots]
    assert lefts == sorted(lefts)  # in order, left to right
    assert all(0 <= r.left() and r.right() <= popover.stops.width() for r, _ in spots)
    rect, _index = spots[3]  # "High"
    qtbot.mouseClick(popover.stops, Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
    assert picker.effort == "high" and popover.level.text() == "High"


def test_clicking_a_model_closes_the_panel(qtbot, tmp_path):
    picker = placed(qtbot, tmp_path)
    picker.showPopup()
    panel = picker.panel
    highlight(panel, 2)  # opens its provider first
    panel.models.itemClicked.emit(panel.models.currentItem())
    assert not panel.isVisible()
    assert picker.selection() == ("codex", "or-google.neon")
    assert picker.chip.isVisible()  # effort is one click away, in the composer


def test_clicking_a_model_without_levels_still_closes(qtbot, tmp_path):
    picker = effort_picker(qtbot, tmp_path)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    highlight(panel, 1)  # opens its provider first
    sol = panel.models.currentItem()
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


RATED = [
    dict(MIXED[0], output_rate=15_000_000, description="Everyday feature development"),
    dict(MIXED[1], output_rate=60_000_000, high_usage=True, description="Complex builds"),
    dict(MIXED[2], output_rate=20_000_000),
    dict(MIXED[3], output_rate=750_000, tier="Fast", description="Small edits"),
]


def test_usage_level_comes_from_the_catalog():
    from aedrova.desktop.model_picker import usage_level

    assert [usage_level(row) for row in RATED] == ["Standard", "High", "Standard", "Low"]
    assert usage_level({"id": "x"}) == "Standard"  # no rate known: never claim Low
    assert usage_level({"id": "or-openai.gpt-6.3-astra"}) == "High"


def test_search_placeholder_and_scope_subtitle(qtbot):
    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog(RATED)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    assert panel.search.placeholderText() == "Search models or providers"
    assert panel.scope.text() == (
        "Changes apply to the main agent. Each Bud has independent model settings."
    )
    layout = panel.layout()
    assert layout.indexOf(panel.scope) < layout.indexOf(panel.search)  # under the heading
    panel.open_vendor("OpenAI")
    assert panel.scope.isVisibleTo(panel)


def test_auto_leads_as_the_recommended_choice(qtbot):
    from PySide6.QtCore import Qt

    from aedrova.desktop.model_panel import AUTO_LINE, AUTO_TIP

    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog(RATED)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    auto = panel.models.item(0)
    assert auto.data(Qt.ItemDataRole.UserRole) == 0
    assert auto.sizeHint().height() > panel.models.item(2).sizeHint().height()
    assert "capability, speed and AI allowance" in AUTO_TIP
    assert AUTO_TIP in auto.toolTip()
    assert AUTO_LINE == "Picks the right model for each task"  # one line
    # Picking a model yourself is offered right under Auto.
    assert panel.models.item(1).text() == "Or choose a model"
    assert not panel.models.item(1).flags() & Qt.ItemFlag.ItemIsSelectable
    click(qtbot, panel, 0)
    assert picker.selection() == ("codex", "auto")  # the server's automatic routing


def test_model_rows_explain_purpose_and_usage(qtbot):
    from PySide6.QtCore import Qt

    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog(RATED)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    panel.open_vendor("OpenAI")
    sol, astra = panel.models.item(1), panel.models.item(2)
    assert sol.data(Qt.ItemDataRole.UserRole) == 1
    assert sol.text() == "Sol"
    assert "Standard usage" in sol.toolTip() and "High usage" in astra.toolTip()
    panel.models.setCurrentItem(astra)
    assert panel.detail.text().startswith("High usage")
    assert panel.detail.isVisibleTo(panel)


def test_search_finds_providers_too(qtbot):
    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog(RATED)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    panel.search.setText("anthro")
    rows = rows_of(panel)
    assert rows[0] == ("provider", None)
    assert panel.models.item(0).text() == "Anthropic"
    assert (None, 3) in rows  # and its models
    click(qtbot, panel, 0)
    assert panel.vendor == "Anthropic" and panel.search.text() == ""


def test_current_row_is_grey_only_under_the_pointer_or_keys(qtbot):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.set_catalog(RATED)
    picker.setCurrentIndex(1)
    picker.show()
    picker.showPopup()
    panel = picker.panel
    rows = panel.models.itemDelegate()
    selected = QStyleOptionViewItem()
    selected.state = QStyle.StateFlag.State_Selected
    assert not rows.lit(selected)  # the chosen provider is not pre-highlighted
    hovered = QStyleOptionViewItem()
    hovered.state = QStyle.StateFlag.State_MouseOver
    assert rows.lit(hovered)
    qtbot.keyClick(panel.models, Qt.Key.Key_Down)
    assert rows.lit(selected)  # the arrow keys still show where they are


def sized_picker(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    from aedrova.desktop.model_defaults import DEFAULT_MODELS

    picker = model_picker.ModelPicker()
    qtbot.addWidget(picker)
    picker.preferences = (
        QSettings(str(tmp_path / "models.ini"), QSettings.Format.IniFormat),
        "scope/",
    )
    picker.set_catalog(DEFAULT_MODELS)
    picker.show()
    picker.showPopup()
    return picker, picker.panel


def test_panel_height_follows_how_many_models_a_provider_has(qtbot, tmp_path):
    from aedrova.desktop.model_panel import LIST_MIN_HEIGHT, PANEL_MAX_HEIGHT

    picker, panel = sized_picker(qtbot, tmp_path)
    providers = panel.height()
    assert providers <= PANEL_MAX_HEIGHT
    panel.open_vendor("Anthropic")
    four = panel.height()
    panel.open_vendor("OpenAI")
    three = panel.height()
    panel.open_vendor("xAI")
    one = panel.height()
    assert providers > four > three > one
    # Short lists show every row without scrolling, and the footer sits right under them.
    panel.open_vendor("OpenAI")
    assert panel.models.verticalScrollBar().maximum() == 0
    assert panel.models.height() >= panel.list_height()
    assert panel.detail.geometry().top() - panel.models.geometry().bottom() < 24
    # A single model still gets breathing room.
    panel.open_vendor("xAI")
    assert panel.models.height() == LIST_MIN_HEIGHT
    panel.close()


def test_a_long_list_scrolls_inside_the_maximum_height(qtbot, tmp_path):
    from aedrova.desktop.model_panel import PANEL_MAX_HEIGHT

    picker, panel = sized_picker(qtbot, tmp_path)
    height = panel.fit(400, 360)  # a short window: the provider list no longer fits
    panel.setFixedHeight(height)
    assert height <= 360 + 40
    assert panel.models.verticalScrollBar().maximum() > 0
    assert panel.fit(400, 5000) <= PANEL_MAX_HEIGHT
    panel.close()


def test_typing_a_search_keeps_the_panel_still(qtbot, tmp_path):
    picker, panel = sized_picker(qtbot, tmp_path)
    panel.open_vendor("xAI")
    short = panel.height()
    panel.search.setText("g")
    searching = panel.height()
    assert searching > short
    for text in ("gp", "gpt", "gpt-6"):
        panel.search.setText(text)
        assert panel.height() == searching
    panel.search.clear()  # back to the provider it was in, at that provider's size
    assert panel.vendor == "xAI" and panel.height() == short
    panel.close()


def test_favorite_star_only_where_favorites_are_listed(qtbot, tmp_path):
    picker, panel = sized_picker(qtbot, tmp_path)
    assert not panel.favorite.isVisible()
    panel.open_vendor("OpenAI")
    for row in range(panel.models.count()):
        panel.models.setCurrentRow(row)
        assert not panel.favorite.isVisible()
    panel.close()
    # One provider: the flat list with Recent and Favorites, where a star means something.
    picker.set_catalog([dict(id="or-sol", label="Sol", vendor="OpenAI", provider="codex")])
    picker.showPopup()
    panel.models.setCurrentRow(2)
    assert panel.favorite.isVisible()
    panel.close()


def test_switching_views_repaints_once_with_the_new_size(qtbot, tmp_path):
    picker, panel = sized_picker(qtbot, tmp_path)
    panel.open_vendor("xAI")
    seen = []
    original = panel.setGeometry

    def record(*args):
        # Painting stays off while the panel takes its new size and place.
        seen.append(panel.updatesEnabled())
        original(*args)

    panel.setGeometry = record
    panel.open_vendor(None)
    assert seen == [False]
    assert panel.updatesEnabled()
    assert panel.height() == panel.fit(400, 5000)
    panel.close()


def test_pressing_all_providers_keeps_the_footer_until_the_view_changes(qtbot, tmp_path):
    from PySide6.QtTest import QTest

    picker, panel = sized_picker(qtbot, tmp_path)
    panel.open_vendor("OpenAI")
    footer = panel.detail.text()
    assert footer
    back = panel.models.visualItemRect(panel.models.item(0)).center()
    QTest.mousePress(panel.models.viewport(), Qt.MouseButton.LeftButton, pos=back)
    assert panel.vendor == "OpenAI" and panel.detail.text() == footer
    QTest.mouseRelease(panel.models.viewport(), Qt.MouseButton.LeftButton, pos=back)
    assert panel.vendor is None
    panel.close()
