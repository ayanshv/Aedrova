import pytest

from aedrova.desktop import bud_art

# Where the tile (512 px square) shows body just under the Navigator's cap brim, and the cap.
UNDER_BRIM = [(270, 224), (300, 226), (340, 224), (380, 226)]
CAP = [(270, 150), (300, 150), (340, 160), (200, 170)]
NAVY_HUE = 224


def hue_gap(pixel, degrees):
    return abs((pixel.hslHueF() * 360 - degrees + 180) % 360 - 180)


@pytest.mark.parametrize("color,hue", [("#E5484D", 358), ("#30A46C", 150), ("#8E4EC6", 271)])
def test_navigator_body_under_the_brim_takes_the_chosen_color(qapp, color, hue):
    image = bud_art.sprite("builder", color).toImage()
    for x, y in UNDER_BRIM:
        assert hue_gap(image.pixelColor(x, y), hue) < 25, (x, y)


@pytest.mark.parametrize("color", ["#E5484D", "#30A46C", "#8E4EC6", "#111111"])
def test_navigator_cap_stays_navy(qapp, color):
    image = bud_art.sprite("builder", color).toImage()
    for x, y in CAP:
        assert hue_gap(image.pixelColor(x, y), NAVY_HUE) < 8, (x, y)
