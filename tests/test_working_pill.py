"""A quiet cue that the agent is still working when its live feed is scrolled out of view."""

from test_connected import setup
from test_unread_line import make_view

from aedrova.desktop.theme import DARK


def working_view(qtbot, **kwargs):
    view = make_view(qtbot, **kwargs)
    view.agent_visible = True
    return view


def test_nothing_shows_when_the_agent_is_idle(qtbot):
    view = working_view(qtbot)
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    assert not view.working_pill.isVisible()


def test_it_stays_away_while_the_work_is_in_view(qtbot):
    view = working_view(qtbot)
    view.set_working(True, "Making changes")
    view.scrollToBottom()
    view.update_working_pill()
    assert not view.working_pill.isVisible()


def test_it_appears_once_the_person_scrolls_up_and_names_what_is_happening(qtbot):
    view = working_view(qtbot)
    view.set_working(True, "Making changes on aedrova/onboarding")
    view.scrollToBottom()
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    assert view.working_pill.isVisible()
    assert view.working_pill.text() == "Making changes on aedrova/onboarding"
    assert view.working_pill.dots.isVisible()  # the same four dots as the live feed


def test_it_follows_the_latest_step_while_shown(qtbot):
    view = working_view(qtbot)
    view.set_working(True, "Reading the project")
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    view.set_working(True, "Running checks")
    assert view.working_pill.text() == "Running checks"


def test_it_goes_when_the_work_ends_or_the_feed_is_not_for_this_conversation(qtbot):
    view = working_view(qtbot)
    view.set_working(True, "Making changes")
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    assert view.working_pill.isVisible()
    view.agent_visible = False
    view.update_working_pill()
    assert not view.working_pill.isVisible()
    view.agent_visible = True
    view.update_working_pill()
    view.set_working(False, "")
    assert not view.working_pill.isVisible()


def test_it_sits_low_and_centred_inside_the_list(qtbot):
    view = working_view(qtbot)
    view.set_working(True, "Making changes")
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    pill, viewport = view.working_pill, view.viewport()
    assert abs(pill.geometry().center().x() - viewport.width() / 2) <= 2
    assert pill.geometry().bottom() <= viewport.height() - 8
    assert pill.geometry().bottom() >= viewport.height() - 24
    assert pill.height() <= 36  # minimal, not a banner


def test_a_long_step_name_is_trimmed_to_fit(qtbot):
    view = working_view(qtbot)
    view.resize(360, 480)
    view.set_working(True, "Making a very long series of changes to many files " * 5)
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    assert view.working_pill.width() <= view.viewport().width() - 24


def test_clicking_it_returns_to_the_live_end_and_it_hides(qtbot):
    view = working_view(qtbot)
    view.set_working(True, "Making changes")
    view.verticalScrollBar().setValue(0)
    view.update_working_pill()
    view.working_pill.click()
    # Wait for the scroll to arrive. Stopping at exactly 24 px still counts as away, so a check
    # made mid-scroll could see the pill rightly still shown.
    qtbot.waitUntil(
        lambda: view.verticalScrollBar().value() >= view.verticalScrollBar().maximum()
    )
    view.update_working_pill()
    assert not view.working_pill.isVisible()


def test_it_draws_in_light_and_dark(qtbot):
    for theme in (None, DARK):
        view = working_view(qtbot) if theme is None else working_view(qtbot, theme=theme)
        view.set_working(True, "Making changes")
        view.verticalScrollBar().setValue(0)
        view.update_working_pill()
        assert not view.working_pill.grab().isNull()


def test_the_window_feeds_it_from_the_agent_activity_line(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.messages.agent_visible = True
    window.build_activity.configure(window.theme, window.reduced_motion, True)
    window.build_activity.setText("Editing src/main.tsx")
    assert window.messages.agent_hint == "Editing src/main.tsx"
    assert window.messages.agent_working
    window.build_activity.configure(window.theme, window.reduced_motion, False)
    assert not window.messages.agent_working
