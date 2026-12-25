"""The shadow under a live card leaves the page with its card."""

import pytest
from test_build_on_this import ready


def on_screen(widget):
    """What is really showing, unlike grab(), which paints everything afresh."""
    window = widget.window()
    corner = widget.mapTo(window, widget.rect().topLeft())
    shot = window.screen().grabWindow(
        window.winId(), corner.x(), corner.y(), widget.width(), widget.height()
    )
    return shot.toImage()


def leftovers(area):
    shown, fresh = on_screen(area), area.window().grab().toImage()
    corner = area.mapTo(area.window(), area.rect().topLeft())
    assert not shown.isNull()
    return [
        (x, y)
        for x in range(0, area.width(), 2)
        for y in range(0, area.height(), 2)
        if shown.pixelColor(x, y).lightness()
        < fresh.pixelColor(x + corner.x(), y + corner.y()).lightness() - 1
    ]


@pytest.mark.parametrize("end", ["finished", "cleared"])
def test_no_shadow_stays_after_the_card_goes(qtbot, tmp_path, monkeypatch, end):
    window = ready(qtbot, tmp_path)
    window.resize(1440, 900)
    window.show()
    window.set_mode("build")
    feed, page = window.agent_feed, window.build_page

    def start(text, composer=None, pinned=()):
        feed.set_status("Aedrova", "Checking access")
        window.messages.set_agent_visible(True)
        return True

    monkeypatch.setattr(window, "start_agent_request", start)
    page.submit("make a calculator")
    qtbot.wait(150)
    if end == "finished":
        window.finish_conversation_response(
            window.workspace_id, window.channel_id, None, "Done.", "Aedrova", None
        )
    else:
        feed.clear()
        window.messages.set_agent_visible(False)
    qtbot.wait(150)
    assert leftovers(page.run_area) == []


def test_the_limit_note_sits_under_the_composer(qtbot, tmp_path):
    window = ready(qtbot, tmp_path)
    window.resize(1440, 900)
    window.show()
    window.set_mode("build")
    page = window.build_page
    page.limit_note.setText("This month’s AI limit is reached. Resets Jan 1.")
    page.limit_note.show()
    qtbot.wait(50)

    def top(part):
        return part.mapTo(page, part.rect().topLeft()).y()

    assert top(page.limit_note) >= top(page.composer) + page.composer.height()
    assert top(page.limit_note) < top(page.starters[0])
