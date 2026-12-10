import pytest

from aedrova.desktop import bud_art

# Points on each 512 px tile: the body, and clothes or props that must keep their own color.
BODY_AND_CLOTHES = {
    "builder": ([(315, 160), (315, 208)], [(200, 80), (256, 400)]),
    "designer": ([(268, 170), (268, 230)], [(256, 400)]),
    "marketing": ([(234, 150), (234, 207)], [(256, 410)]),
    "finance": ([(306, 100), (306, 185)], [(256, 400)]),
    "research": ([(270, 240), (330, 220)], [(256, 400)]),
    "product": ([(220, 140), (220, 190)], [(256, 380)]),
}

COLORS = [("#E5484D", 358), ("#30A46C", 150), ("#8E4EC6", 271)]


def hue_gap(pixel, degrees):
    return abs((pixel.hslHueF() * 360 - degrees + 180) % 360 - 180)


def channel_gap(first, second):
    return max(
        abs(first.red() - second.red()),
        abs(first.green() - second.green()),
        abs(first.blue() - second.blue()),
    )


@pytest.mark.parametrize("look", bud_art.LOOKS)
@pytest.mark.parametrize("color,hue", COLORS)
def test_body_takes_the_chosen_color(qapp, look, color, hue):
    image = bud_art.sprite(look, color).toImage()
    for x, y in BODY_AND_CLOTHES[look][0]:
        assert hue_gap(image.pixelColor(x, y), hue) < 25, (look, x, y)


@pytest.mark.parametrize("look", bud_art.LOOKS)
@pytest.mark.parametrize("color", ["#E5484D", "#30A46C", "#8E4EC6", "#111111", "#FFFFFF"])
def test_clothes_and_props_keep_their_own_colors(qapp, look, color):
    original = bud_art.sprite(look).toImage()
    image = bud_art.sprite(look, color).toImage()
    for x, y in BODY_AND_CLOTHES[look][1]:
        assert channel_gap(image.pixelColor(x, y), original.pixelColor(x, y)) < 14, (look, x, y)
