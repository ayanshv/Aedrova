"""Reference-derived sculpted Bud sprites; shared by preview and living shelf."""

import math
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

LOOKS = ("builder", "designer", "marketing", "finance", "research", "product")
LABELS = ("Navigator", "Designer", "Marketing", "Finance", "Research", "Product")

# The color each character's body is painted in inside the atlas image; the tint starts from
# these. Clothes and props keep their own colors, so only the body takes the chosen color.
ATLAS_COLORS = ("#3068CB", "#D1A2F8", "#FBBE43", "#C4CD89", "#A1D3E1", "#FA9584")
# Each Bud starts in the color it was drawn in: six different shapes, outfits and hues.
BASE_COLORS = ATLAS_COLORS
# Bodies that share a hue with their clothes (the Navigator's navy coat is a shade of the
# body's blue) are told apart by lightness: nothing darker than the first value is body.
BODY_LIGHTNESS = {"research": (0.42, 0.52)}
# The Marketing jacket's cream stripes are the same hue as the yellow star; only the star's
# much stronger saturation tells them apart.
BODY_SATURATION = {"marketing": (0.6, 0.8)}
LEGACY_DEFAULT = "#4388F5"


def original_color(config):
    """The visible original body color of this Bud's character."""
    return BASE_COLORS[LOOKS.index(appearance(config))]


def appearance(config):
    chosen = config.get("appearance", "auto")
    if chosen in LOOKS:
        return chosen
    purpose = (str(config.get("role", "")) + " " + str(config.get("name", ""))).lower()
    for key, words in {
        "designer": ("design", "creative", "artist"),
        "marketing": ("market", "sales", "growth"),
        "finance": ("financ", "revenue", "account", "billing"),
        "research": ("research", "analyst", "insight"),
        "product": ("product", "strategy", "roadmap"),
    }.items():
        if any(word in purpose for word in words):
            return key
    return {"squircle": "designer", "cloud": "marketing"}.get(config.get("shape"), "builder")


def smoothstep(low, high, value):
    t = max(0.0, min(1.0, (value - low) / (high - low)))
    return t * t * (3 - 2 * t)


@lru_cache(maxsize=1)
def atlas_image():
    return QImage(str(Path(__file__).parent / "assets/buds/reference-atlas.png"))


def tinted_body(tile, look, target, base):
    """Continuous tint at original resolution; no clipped shadow/highlight bands."""
    hue = base.hslHueF()
    base_light = base.lightnessF()
    target_hue = max(0.0, target.hslHueF())

    pivot = max(0.18, min(0.86, base_light + (target.lightnessF() - base_light) * 0.75))
    saturation_rate = -math.log1p(-target.hslSaturationF() * 0.995) / max(
        0.1, base.hslSaturationF()
    )
    for y in range(tile.height()):
        for x in range(tile.width()):
            pixel = tile.pixelColor(x, y)
            if not pixel.alpha():
                continue
            h, saturation, light, alpha = pixel.getHslF()
            distance = (h - hue + 0.5) % 1.0 - 0.5
            strength = 1 - smoothstep(0.035, 0.08, abs(distance))
            strength *= smoothstep(0.035, 0.14, saturation) * smoothstep(0.12, 0.32, light)

            if look in BODY_SATURATION:
                strength *= smoothstep(*BODY_SATURATION[look], saturation)
            if look in BODY_LIGHTNESS:
                strength *= smoothstep(*BODY_LIGHTNESS[look], light)
            if strength <= 0:
                continue
            shaded = (
                light / base_light * pivot
                if light <= base_light
                else pivot + (light - base_light) / (1 - base_light) * (1 - pivot)
            )
            tint = QColor.fromHslF(
                (target_hue + distance * 0.08) % 1.0,
                min(1.0, -math.expm1(-saturation_rate * saturation) * 1.08),
                max(0.0, min(1.0, 0.5 + (shaded - 0.5) * 1.12)),
                alpha,
            )

            pixel.setRgbF(
                pixel.redF() + (tint.redF() - pixel.redF()) * strength,
                pixel.greenF() + (tint.greenF() - pixel.greenF()) * strength,
                pixel.blueF() + (tint.blueF() - pixel.blueF()) * strength,
                alpha,
            )
            tile.setPixelColor(x, y, pixel)
    return tile


GENERATED_COLORS = ("#F06472", "#55CCA3", "#AD76E3", "#35383D")


@lru_cache(maxsize=1)
def generated_sheet():
    return QImage(str(Path(__file__).parent / "assets/buds/buds-variants.png"))


def generated_frame(look, color, blink=False):
    """Read the selected generated frame without changing its color or highlights."""
    original = color.upper() in {"", LEGACY_DEFAULT}
    if original:
        sheet = generated_sheet()
        row = int(blink)
    elif color.upper() in GENERATED_COLORS:
        sheet = generated_sheet()
        row = (GENERATED_COLORS.index(color.upper()) + 1) * 2 + int(blink)
    else:
        return None
    if sheet.isNull():
        return None
    return QPixmap.fromImage(
        sheet.copy(LOOKS.index(look) * 256, row * 256, 256, 256).scaled(
            512,
            512,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    )


@lru_cache(maxsize=32)
def sprite(look, color=""):
    exact = generated_frame(look, color)
    if exact is not None:
        return exact
    index = LOOKS.index(look)
    if color.upper() in {"", LEGACY_DEFAULT}:
        color = BASE_COLORS[index]
    source = generated_frame(look, "")
    if source is None:
        return QPixmap()
    tile = source.toImage()
    if color.upper() != ATLAS_COLORS[index].upper():
        target = QColor(color)
        if target.isValid():
            tile = tinted_body(tile, look, target, QColor(ATLAS_COLORS[index]))
    return QPixmap.fromImage(tile)


@lru_cache(maxsize=96)
def fitted_sprite(look, color, blink, pixels):
    """The sprite averaged down to the size it is drawn at.

    Drawing the 512 px art straight into a small rectangle skips most of its pixels and turns
    the felt and satin texture into grain; averaging them first keeps the surface smooth.
    """
    source = (blinking_sprite if blink else sprite)(look, color)
    if source.isNull() or pixels >= source.width() * 0.8:
        return source
    image = source.toImage().scaled(
        pixels,
        pixels,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    return QPixmap.fromImage(image)


def paint_bud(p, rect, config, *, phase=0, blink=False, look=0, rotation=0):
    side = min(rect.width(), rect.height())
    ratio = p.device().devicePixelRatioF() if hasattr(p.device(), "devicePixelRatioF") else 1.0
    pixels = min(512, max(16, -(-round(side * ratio) // 16) * 16))
    pixmap = fitted_sprite(
        appearance(config), str(config.get("color", "#4388F5")), bool(blink), pixels
    )
    if pixmap.isNull():
        return False
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.translate(rect.center())
    p.rotate(rotation)
    breathing = 1 + math.sin(phase * 1.7) * 0.015

    p.scale(breathing, breathing)
    p.translate(max(-1, min(1, look)) * rect.width() * 0.012, math.sin(phase) * 0.4)
    paint_ground_shadow(p, side)
    p.drawPixmap(QRectF(-side / 2, -side / 2, side, side), pixmap, QRectF(pixmap.rect()))
    p.restore()
    return True


def paint_ground_shadow(p, side):
    """A soft contact shadow under the feet: dark in the middle, fading to nothing at the edge."""
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    # The feet rest near 97% of the way down the art; squash a circle into a flat ellipse there.
    p.translate(0, side * 0.468)
    p.scale(1.0, 0.16)
    glow = QRadialGradient(QPointF(0, 0), side * 0.36)
    glow.setColorAt(0.0, QColor(0, 0, 0, 120))
    glow.setColorAt(0.55, QColor(0, 0, 0, 55))
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.setBrush(glow)
    p.drawEllipse(QPointF(0, 0), side * 0.36, side * 0.36)
    p.restore()


EYES = {
    "builder": ((270, 178, 29, 60), (332, 178, 27, 59)),
    "designer": ((216, 203, 30, 62), (292, 203, 29, 62)),
    "marketing": ((179, 176, 31, 63), (261, 176, 30, 63)),
    "finance": ((255, 117, 28, 54), (331, 117, 25, 54)),
    "research": ((223, 183, 29, 56), (288, 183, 28, 56)),
    "product": ((173, 163, 29, 58), (238, 163, 29, 58)),
}


def close_eyes(image, look):
    """Replace each eye within its own lens, preserving the rest of the transparent art."""
    closed = image.convertToFormat(QImage.Format.Format_ARGB32)
    sx, sy = image.width() / 512, image.height() / 512
    for x, y, width, height in EYES[look]:
        left, top = round(x * sx), round(y * sy)
        right, bottom = round((x + width) * sx), round((y + height) * sy)
        for row in range(top, bottom):
            first = image.pixelColor(max(0, left - 2), row)
            last = image.pixelColor(min(image.width() - 1, right + 2), row)
            for column in range(left, right):
                fraction = (column - left + 1) / (right - left + 1)
                color = QColor.fromRgbF(
                    first.redF() + (last.redF() - first.redF()) * fraction,
                    first.greenF() + (last.greenF() - first.greenF()) * fraction,
                    first.blueF() + (last.blueF() - first.blueF()) * fraction,
                    image.pixelColor(column, row).alphaF(),
                )
                closed.setPixelColor(column, row, color)
    painter = QPainter(closed)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for x, y, width, height in EYES[look]:
        pen = QPen(QColor(24, 24, 30, 235), 4.2 * sx)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        lid = QPainterPath(QPointF((x + 3) * sx, (y + height / 2 - 2) * sy))
        lid.quadTo(
            QPointF((x + width / 2) * sx, (y + height / 2 + 9) * sy),
            QPointF((x + width - 3) * sx, (y + height / 2 - 2) * sy),
        )
        painter.drawPath(lid)
    painter.end()
    return closed


@lru_cache(maxsize=32)
def blinking_sprite(look, color=""):
    """Close only the eyes: fill them with adjacent satin, then draw a soft lid line."""
    exact = generated_frame(look, color, blink=True)
    if exact is not None:
        return exact
    original = sprite(look, color)
    return QPixmap.fromImage(close_eyes(original.toImage(), look))
