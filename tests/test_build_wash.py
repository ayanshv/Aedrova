"""While the agent works, the empty panel moves; when it stops, it rests."""

from test_build_on_this import ready
from test_build_run_view import send


def panel(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    window.resize(1300, 800)
    page = send(window, qtbot, monkeypatch)
    qtbot.wait(50)
    return window, page, page.side.empty


def test_the_wash_moves_only_while_the_agent_works(qtbot, tmp_path, monkeypatch):
    window, page, wash = panel(qtbot, tmp_path, monkeypatch)
    wash.still = False
    wash.hide()
    wash.show()  # a panel shown with motion allowed
    monkeypatch.setattr(wash, "busy", lambda: True)
    first = wash.grab().toImage()
    qtbot.wait(1200)
    assert wash.grab().toImage() != first
    monkeypatch.setattr(wash, "busy", lambda: False)
    qtbot.wait(150)
    rest = wash.grab().toImage()
    qtbot.wait(300)
    assert wash.grab().toImage() == rest


def test_reduced_motion_and_a_hidden_panel_stay_still(qtbot, tmp_path, monkeypatch):
    window, page, wash = panel(qtbot, tmp_path, monkeypatch)
    wash.still = True
    wash.hide()
    wash.show()
    assert not wash.timer.isActive()
    wash.still = False
    wash.hide()
    assert not wash.timer.isActive()


def test_there_are_no_words_and_the_wash_stays_faint(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QLabel

    window, page, wash = panel(qtbot, tmp_path, monkeypatch)
    assert not wash.findChildren(QLabel)
    assert "when the build finishes" in wash.accessibleName()  # still said aloud
    wash.timer.stop()
    wash.moving, wash.phase = True, 0.5
    shot = wash.grab().toImage()
    lows = [
        shot.pixelColor(x, y).lightness()
        for x in range(0, shot.width(), 7)
        for y in range(0, shot.height(), 7)
    ]
    tinted = sorted(lows)[len(lows) // 10]
    assert 225 <= tinted < 255  # there, but never competing with the run beside it


def test_each_pass_leaves_and_returns_from_the_same_side_on_a_new_heading(
    qtbot, tmp_path, monkeypatch
):
    import math

    window, page, wash = panel(qtbot, tmp_path, monkeypatch)
    wash.timer.stop()
    monkeypatch.setattr(wash, "busy", lambda: True)
    headings = [wash.heading]
    for _ in range(2000):
        before = wash.phase
        wash.advance()
        if wash.phase < before:
            headings.append(wash.heading)
    assert len(headings) > 6
    turns = [(b - a) % (2 * math.pi) for a, b in zip(headings, headings[1:], strict=False)]
    assert all(math.pi - 1.1 <= turn <= math.pi + 1.1 for turn in turns)  # back from that side
    assert len({round(turn, 3) for turn in turns}) > 3  # never the same way twice
