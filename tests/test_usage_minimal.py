"""The usage meter is one quiet line."""

from PySide6.QtWidgets import QLabel, QProgressBar
from test_build_on_this import ready


def balance(spent=25):
    return {
        "status": "active",
        "weekly_budget": 100,
        "weekly_settled": 10,
        "five_hour_budget": 100,
        "five_hour_settled": spent,
    }


def test_the_sidebar_shows_only_a_small_ring(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.show()
    meter = window.workspace_usage
    meter.show()
    meter.show_balance(balance())
    qtbot.wait(20)
    assert meter.caption.isHidden() and meter.remaining.isHidden()
    assert meter.bar.width() == meter.bar.height() == 16 and meter.height() <= 28
    assert meter.toolTip() == "75% left · click for details"


def test_words_appear_only_when_there_is_little_left(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.show()
    meter = window.workspace_usage
    meter.show()
    meter.show_balance(balance(spent=85))
    assert not meter.remaining.isHidden() and meter.remaining.text() == "15% left"
    meter.show_balance(balance(spent=100))
    assert not meter.remaining.isHidden() and meter.remaining.text() == "Limit reached"


def test_the_details_are_two_plain_lines(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.show()
    meter = window.workspace_usage
    meter.show()
    meter.show_balance(balance())
    meter.show_details()
    pop = meter.popover
    assert not pop.findChildren(QProgressBar)
    words = " ".join(item.text() for item in pop.findChildren(QLabel))
    assert "75% left" in words and "5 hours" in words and "never use your AI allowance" not in words
    pop.close()


def test_a_limit_outside_both_windows_is_named(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.show()
    meter = window.workspace_usage
    meter.show()
    held = {"five_hour_spent": 25, "weekly_spent": 10}  # nothing still running
    meter.show_balance({**balance(), **held, "available": 0, "reset_at": 1_798_761_600})
    assert meter.note.text().startswith("This month’s AI limit is reached")
