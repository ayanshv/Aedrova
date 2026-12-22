"""The quiet chrome hides rows and icons; every one of them still has a route."""

from test_connected import setup

ROUTES = (
    "Home",
    "Share join code…",
    "Notifications",
    "Browser",
    "Show or hide sidebar",
    "Switch light or dark",
    "Take meeting notes",
    "Meeting options",
)


def titles(window):
    return [title for title, _ in window.top_tabs.extras()]


def test_workspace_menu_reaches_every_hidden_control(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    shown = titles(window)
    for route in ROUTES:
        assert any(t.startswith(route) for t in shown), route


def test_notifications_route_shows_the_unread_count(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.notification_bell.set_count(3)
    assert "Notifications (3)" in titles(window)


def test_theme_and_sidebar_routes_work(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    routes = dict(window.top_tabs.extras())
    before = window.theme_mode
    routes["Switch light or dark"]()
    assert window.theme_mode != before
    shown = window.sidebar.isVisibleTo(window)
    routes["Show or hide sidebar"]()
    assert window.sidebar.isVisibleTo(window) != shown


def test_home_route_opens_the_build_page(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    dict(window.top_tabs.extras())["Home"]()
    assert window.pages.currentIndex() == window.build_index


def test_reply_actions_show_on_hover_or_selection_without_moving_the_text(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    from aedrova.desktop.state import Message

    reply = Message("a1", "Bud", "B", "9:52 AM", "Taking this.", agent=True, sequence=9)
    delegate = window.messages.delegate
    resting = delegate.document(reply, 600).size().height()
    delegate.reveal[reply.id] = True
    shown = delegate.document(reply, 600).size().height()
    assert resting == shown  # same room either way: nothing reflows on hover
    assert delegate.document(reply, 600) is not None
