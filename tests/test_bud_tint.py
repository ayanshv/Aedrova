import pytest

from aedrova.desktop import bud_art

# Points on each 512 px tile: the body, and clothes or props that must keep their own color.
BODY_AND_CLOTHES = {
    "builder": ([(300, 250), (330, 160)], [(190, 70), (250, 400)]),
    "designer": ([(256, 100), (200, 140)], [(300, 330), (256, 380)]),
    "marketing": ([(256, 140), (256, 210)], [(150, 300)]),
    "finance": ([(260, 300), (300, 230)], [(200, 330), (160, 400)]),
    "research": ([(265, 262), (330, 190)], [(300, 380), (180, 300)]),
    "product": ([(250, 230), (256, 320)], [(160, 380)]),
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
