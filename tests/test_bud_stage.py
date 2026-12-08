"""The painted Bud stage: one set of characters that move between onboarding screens."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication

from aedrova.desktop.bud_intro_copy import ORDER
from aedrova.desktop.bud_stage import BudStage


@pytest.fixture
def stage(qtbot):
    widget = BudStage()
    qtbot.addWidget(widget)
    widget.resize(860, 640)
    widget.show()
    yield widget
    QApplication.instance().setProperty("reduceMotion", None)


def test_meet_lines_up_all_six_in_an_arc(stage):
    stage.set_scene("meet", "builder", animate=False)
    targets = stage.targets()
    xs = [targets[key][0].x() for key in ORDER]
    assert xs == sorted(xs)
    ys = [targets[key][0].y() for key in ORDER]
    assert ys[0] > ys[2] and ys[-1] > ys[3]
    assert all(targets[key][2] == 1 for key in ORDER)


def test_pick_enlarges_the_chosen_bud_and_lights_only_its_glow(stage):
    stage.set_scene("pick", "finance", animate=False)
    targets = stage.targets()
    assert max(targets, key=lambda key: targets[key][1]) == "finance"
    assert stage.glow_level("finance") > 0
    assert all(stage.glow_level(key) == 0 for key in ORDER if key != "finance")


def test_switching_the_pick_fades_glows_in_place(stage):
    stage.set_scene("pick", "finance", animate=False)
    before = stage.glow_center("research")
    stage.set_scene("pick", "research", animate=False)
    assert stage.glow_level("research") > 0 and stage.glow_level("finance") == 0
    assert stage.glow_center("research") == before


def test_switching_with_animation_never_moves_a_glow(stage):
    stage.set_scene("pick", "finance", animate=False)
    centre = stage.glow_center("finance")
    stage.set_scene("pick", "builder")
    assert stage.glow_center("finance") == centre


def test_connect_shows_only_the_chosen_bud(stage):
    stage.set_scene("connect", "designer", animate=False)
    targets = stage.targets()
    assert targets["designer"][2] == 1
    assert all(targets[key][2] == 0 for key in ORDER if key != "designer")


def test_clicking_a_bud_picks_it(stage, qtbot):
    stage.set_scene("pick", "builder", animate=False)
    centre = stage.targets()["product"][0]
    with qtbot.waitSignal(stage.picked) as signal:
        qtbot.mouseClick(
            stage, Qt.MouseButton.LeftButton, pos=QPoint(int(centre.x()), int(centre.y()))
        )
    assert signal.args == ["product"]


def test_arrow_keys_move_the_pick(stage, qtbot):
    stage.set_scene("pick", "builder", animate=False)
    stage.setFocus()
    with qtbot.waitSignal(stage.picked) as signal:
        qtbot.keyClick(stage, Qt.Key.Key_Right)
    assert signal.args == ["marketing"]


def test_clicks_do_nothing_outside_the_pick_screen(stage, qtbot):
    stage.set_scene("meet", "builder", animate=False)
    centre = stage.targets()["product"][0]
    fired = []
    stage.picked.connect(fired.append)
    qtbot.mouseClick(stage, Qt.MouseButton.LeftButton, pos=QPoint(int(centre.x()), int(centre.y())))
    assert fired == []


def test_connected_tool_settles_closer_to_the_bud(stage):
    stage.set_scene("connect", "builder", animate=False)
    stage.set_tools(["github", "supabase"], animate=False)
    bud = stage.targets()["builder"][0]
    before = stage.tool_center("github")
    stage.set_tool_state("github", "connected", animate=False)
    after = stage.tool_center("github")

    def distance(point):
        return ((point.x() - bud.x()) ** 2 + (point.y() - bud.y()) ** 2) ** 0.5

    assert distance(after) < distance(before)
    assert stage.tool_state("github") == "connected"


def test_reduced_motion_keeps_every_timer_still(stage):
    QApplication.instance().setProperty("reduceMotion", True)
    stage.set_scene("pick", "finance")
    assert not stage.frame.isActive()
    assert stage.glow_level("finance") > 0


def test_hidden_stage_stops_animating(stage):
    stage.set_scene("meet", "builder")
    assert stage.frame.isActive()
    stage.hide()
    assert not stage.frame.isActive()


def test_resize_relays_out_without_stale_positions(stage):
    stage.set_scene("pick", "finance", animate=False)
    stage.resize(1100, 700)
    resized = stage.targets()
    fresh = BudStage()
    fresh.resize(1100, 700)
    fresh.set_scene("pick", "finance", animate=False)
    assert resized == fresh.targets()


def test_speech_bubble_anchors_above_the_speaker(stage):
    stage.set_scene("meet", "finance", animate=False)
    stage.say("Hey Ayansh!")
    bubble = stage.bubble_rect()
    navigator = stage.targets()["builder"][0]
    assert bubble.bottom() < navigator.y() and abs(bubble.center().x() - navigator.x()) < 80
    stage.say("")
    assert stage.bubble_rect().isNull()


def test_scene_can_sit_inside_a_larger_layer_so_glows_are_not_clipped(stage):
    from PySide6.QtCore import QRectF

    stage.set_scene("pick", "designer", animate=False)
    plain = stage.targets()["designer"][0]
    glow = stage.glow_center("designer")
    stage.resize(1000, 800)
    stage.set_area(QRectF(90, 120, 860, 640))
    moved = stage.targets()["designer"][0]
    assert moved.y() - 120 == plain.y()
    assert stage.glow_center("designer").y() - 120 == glow.y()


def test_the_area_growing_mid_glide_keeps_the_bud_moving(stage):
    from PySide6.QtCore import QRectF

    stage.set_area(QRectF(0, 0, 860, 640))
    stage.set_scene("pick", "finance", animate=False)
    stage.set_scene("connect", "finance")
    now = stage.now()
    assert stage.buds["finance"]["x"].moving(now)
    # The next screen is taller, so its scrolled canvas grows while the Bud is gliding.
    stage.set_area(QRectF(0, 0, 860, 900))
    assert stage.buds["finance"]["x"].moving(stage.now())


def test_scrolling_moves_the_scene_with_the_words_without_stopping_it(stage):
    from PySide6.QtCore import QRectF

    stage.set_area(QRectF(0, 0, 860, 640))
    stage.set_scene("pick", "finance", animate=False)
    stage.set_scene("connect", "finance")
    end = stage.buds["finance"]["y"].end
    stage.set_area(QRectF(0, -40, 860, 640))
    assert stage.buds["finance"]["y"].moving(stage.now())
    assert stage.buds["finance"]["y"].end == pytest.approx(end - 40)


def test_a_slightly_narrower_area_mid_glide_keeps_the_bud_moving(stage):
    from PySide6.QtCore import QRectF

    stage.set_area(QRectF(0, 0, 820, 640))
    stage.set_scene("pick", "finance", animate=False)
    stage.set_scene("connect", "finance")
    stage.set_area(QRectF(0, 0, 813, 640))  # a scrollbar appeared
    bud = stage.buds["finance"]
    assert bud["x"].moving(stage.now())
    assert bud["x"].end == pytest.approx(stage.scene_targets()["finance"][0].x())
