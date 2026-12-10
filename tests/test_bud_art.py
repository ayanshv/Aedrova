"""Sculpted assets are packaged locally and usable across every Bud surface."""

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter

from aedrova.desktop.bud_art import LOOKS, appearance, paint_bud, sprite
from aedrova.desktop.dots import shelf_rows


def test_all_six_assets_are_distinct_transparent_and_drawable(qapp):
    keys = []
    for look in LOOKS:
        art = sprite(look)
        assert not art.isNull()
        assert art.toImage().pixelColor(0, 0).alpha() == 0
        keys.append(art.cacheKey())
        frame = QImage(100, 100, QImage.Format.Format_ARGB32)
        frame.fill(0)
        painter = QPainter(frame)
        assert paint_bud(painter, QRectF(0, 0, 100, 100), {"appearance": look})
        painter.end()
        assert any(frame.pixelColor(x, y).alpha() for x in range(100) for y in range(100))
    assert len(set(keys)) == 6
    script = Path("scripts/package_desktop.py").read_text()
    assert "assets/buds" in script


def test_identity_survives_shelf_and_custom_color_cache(qapp):
    row = dict(name="Orbit", role="Finance", appearance="research", color="#8844AA", shape="round")
    config = shelf_rows([row])[0]["config"]
    assert appearance(config) == "research"
    assert appearance({"role": "Revenue analyst"}) == "finance"
    assert appearance({"shape": "squircle"}) == "designer"
    assert sprite("research", "#8844AA").cacheKey() == sprite("research", "#8844AA").cacheKey()


def test_appearance_rpc_retains_full_configuration():
    from unittest.mock import Mock

    from aedrova.identity.service import IdentityService

    s = IdentityService.__new__(IdentityService)
    s._authenticated = Mock()
    s.client = Mock()
    params = {"p_appearance": "marketing", "p_role": "Launch updates"}
    s.save_bud(params)
    s.client.rpc.assert_called_once_with("save_workspace_bud_appearance", params)


def test_blink_closes_eyes_without_squashing_body(qapp):
    from aedrova.desktop.bud_art import blinking_sprite

    for look in LOOKS:
        open_eye, closed_eye = sprite(look).toImage(), blinking_sprite(look).toImage()
        assert open_eye != closed_eye
        assert open_eye.size() == closed_eye.size()
        first, second = open_eye.pixelColor(100, 100), closed_eye.pixelColor(100, 100)
        # The generated open/closed source frames have slight lighting variation.
        assert (
            max(
                abs(first.red() - second.red()),
                abs(first.green() - second.green()),
                abs(first.blue() - second.blue()),
            )
            <= 5
        )


def test_custom_colors_keep_full_resolution_and_exact_edge_opacity(qapp):
    for look in LOOKS:
        # Custom colors start from the generated frame, scaled by this platform's Qt.
        source = sprite(look).toImage()
        recolored = sprite(look, "#ED5749").toImage()
        assert recolored.size() == source.size()
        source_rgba = source.convertToFormat(QImage.Format.Format_RGBA8888)
        tinted_rgba = recolored.convertToFormat(QImage.Format.Format_RGBA8888)
        source_alpha = bytes(source_rgba.constBits())[3::4]
        tinted_alpha = bytes(tinted_rgba.constBits())[3::4]
        assert source_alpha == tinted_alpha


def test_extreme_colors_retain_shading_on_the_body(qapp):
    for color in ("#000000", "#FFFFFF"):
        tinted = sprite("builder", color).toImage()
        shades = {tinted.pixelColor(x, 160).red() for x in range(190, 330)}
        assert len(shades) > 12


def test_custom_color_blink_preserves_resolution_and_body_texture(qapp):
    from aedrova.desktop.bud_art import blinking_sprite

    open_eye = sprite("product", "#8844AA").toImage()
    closed_eye = blinking_sprite("product", "#8844AA").toImage()
    assert open_eye.size() == closed_eye.size() == sprite("product").size()
    assert open_eye != closed_eye
    assert open_eye.pixelColor(250, 410) == closed_eye.pixelColor(250, 410)


def test_small_sprites_are_averaged_down_not_skipped(qapp):
    from aedrova.desktop.bud_art import fitted_sprite

    small = fitted_sprite("marketing", "", False, 96)
    assert small.width() == small.height() == 96
    # Averaging keeps neighbouring body pixels close together; skipping pixels does not.
    image = small.toImage()
    steps = [
        abs(image.pixelColor(x, 26).red() - image.pixelColor(x + 1, 26).red())
        for x in range(40, 56)
    ]
    assert max(steps) < 24
    assert fitted_sprite("marketing", "", False, 512) is fitted_sprite("marketing", "", False, 512)


def test_closed_eyes_are_a_soft_dark_lid(qapp):
    from aedrova.desktop.bud_art import EYES, blinking_sprite

    x, y, width, height = EYES["marketing"][0]
    closed = blinking_sprite("marketing").toImage()
    open_eye = sprite("marketing").toImage()
    middle = x + width // 2
    line = y + height // 2
    darkest = min(closed.pixelColor(middle, line + dy).red() for dy in range(-2, 9))
    assert darkest < 90
    assert closed.pixelColor(middle, y + 4).red() > 150
    assert open_eye.pixelColor(middle, y + height // 2).red() < 60


def test_generated_palette_uses_the_selected_matrix_frame(qapp):
    from aedrova.desktop.bud_art import GENERATED_COLORS, blinking_sprite, generated_sheet

    sheet = generated_sheet()
    assert sheet.width() == 1536 and sheet.height() == 2560
    for row, color in enumerate(("", *GENERATED_COLORS)):
        for column, look in enumerate(LOOKS):
            expected = sheet.copy(column * 256, row * 512, 256, 256).scaled(
                512,
                512,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            expected = expected.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            assert sprite(look, color).toImage() == expected
            assert blinking_sprite(look, color).toImage() != expected


def test_blink_changes_only_the_eye_regions_for_every_generated_color(qapp):
    from aedrova.desktop.bud_art import EYES, GENERATED_COLORS, blinking_sprite

    for color in ("", *GENERATED_COLORS):
        for look in LOOKS:
            opened = sprite(look, color).toImage()
            closed = blinking_sprite(look, color).toImage()
            for image in (opened, closed):
                painter = QPainter(image)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
                for x, y, width, height in EYES[look]:
                    painter.fillRect(
                        QRectF(x - 5, y - 5, width + 10, height + 10), Qt.GlobalColor.transparent
                    )
                painter.end()
            assert opened == closed, (look, color)


def test_color_preview_rises_and_reduced_motion_finishes_it(qtbot):
    from aedrova.desktop.ai_teammates import Character

    character = Character({"name": "Orbit", "color": "#F06472"})
    qtbot.addWidget(character)
    character.set_config({"name": "Orbit", "color": "#55CCA3"})
    assert character.reveal_animation.state() == character.reveal_animation.State.Running
    character.set_reduced_motion(True)
    assert character.reveal_progress == 1.0
    assert character.reveal_animation.state() == character.reveal_animation.State.Stopped


def test_a_color_without_generated_art_is_ready_before_its_rise_starts(qtbot):
    """Tinting a new color takes about 200 ms the first time. If that happens during the first
    paint, it uses up the 260 ms rise, so the rise only plays on the second pick."""
    from aedrova.desktop import bud_art
    from aedrova.desktop.ai_teammates import Character

    character = Character({"name": "Orbit", "color": "#F06472"})
    qtbot.addWidget(character)
    bud_art.sprite.cache_clear()
    character.set_config({"name": "Orbit", "color": "#7C6FE0"})
    look = bud_art.appearance(character.config)
    before = bud_art.sprite.cache_info().hits
    bud_art.sprite(look, "#7C6FE0")
    assert bud_art.sprite.cache_info().hits == before + 1, "tinting was left for the first paint"
    assert character.reveal_animation.state() == character.reveal_animation.State.Running
