"""The review panel docks beside the chat and drives the guarded review flow."""

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, QPoint, QSettings, Qt, Signal
from PySide6.QtWidgets import QWidget

from aedrova.delivery.files import Change, FileVersion
from aedrova.desktop.window import AedrovaWindow

REVIEW = SimpleNamespace(
    source=Path("/tmp/site"),
    changes=(Change("a.py", FileVersion(b"x = 1\n"), FileVersion(b"x = 2\n")),),
)


class FakeFlow(QObject):
    """Stands in for the never-shown ReviewDialog: same signal, same two calls."""

    state = Signal(str, object)

    def __init__(self):
        super().__init__()
        self.cancelled = threading.Event()
        self.refreshes, self.applies = 0, []
        self.job = self.review = None

    def refresh(self):
        self.refreshes += 1
        self.review = REVIEW
        self.state.emit("loaded", REVIEW)

    def apply(self, checked=False, *, confirmed=False):
        self.applies.append(confirmed)
        self.job = True


def studio(flow=None):
    flow = flow or FakeFlow()
    return SimpleNamespace(delivery_review=lambda: flow, flow=flow)


def window(qtbot, tmp_path, width=1500):
    w = AedrovaWindow(settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(w)
    w.resize(width, 900)
    w.show()
    qtbot.waitExposed(w)
    w.reduced_motion = True  # set after showing: the window settles its motion preference then
    return w


def test_opening_shows_the_panel_and_closes_a_thread(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    w.open_thread(w.channel.messages[0].id)
    w.open_review_panel(studio())
    assert w.review_panel.isVisible()
    assert not w.thread_panel.isVisible() and w.thread_id == ""
    assert w.review_panel.kind_label.text() == "Edited"


def test_approve_calls_apply_confirmed_and_shows_approved(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    s = studio()
    w.open_review_panel(s)
    w.review_panel.approve_button.click()
    assert s.flow.applies == [True]
    assert w.review_panel.approve_button.text() == "Approving…"
    s.flow.state.emit("applied", "/recovery")
    assert w.review_panel.approve_button.text() == "Approved"
    assert w.review_panel.status.text() == "Copied into site"


def test_an_error_from_the_review_shows_in_the_footer(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    s = studio()
    w.open_review_panel(s)
    w.review_panel.approve_button.click()
    s.flow.state.emit("error", "Local files changed since this build started: a.py")
    assert w.review_panel.status.text() == "Local files changed since this build started: a.py"
    assert w.review_panel.approve_button.isEnabled()


def test_reopening_reloads_instead_of_stacking(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    s = studio()
    shown = []
    original = w.review_panel.show_review
    w.review_panel.show_review = lambda review: (shown.append(review), original(review))
    w.open_review_panel(s)
    w.open_review_panel(s)
    assert s.flow.refreshes == 2
    assert len(shown) == 2  # one connection, so each load arrives once


def test_a_new_build_ignores_the_previous_review_flow(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    old, new = studio(), studio()
    w.open_review_panel(old)
    w.open_review_panel(new)
    old.flow.state.emit("error", "stale")
    assert w.review_panel.status.text() != "stale"


def test_close_hides_the_panel_and_shadow(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    w.open_review_panel(studio())
    w.review_panel.close_button.click()
    assert not w.review_panel.isVisible() and not w.review_shadow.isVisible()
    assert w.chat_column.isVisible()


def test_narrow_windows_give_the_panel_full_width(qtbot, tmp_path):
    w = window(qtbot, tmp_path, width=820)
    w.open_review_panel(studio())
    qtbot.wait(20)
    assert w.chat_page.width() < 940
    assert not w.chat_column.isVisible()
    assert not w.review_shadow.isVisible()


def test_wide_windows_share_the_page_with_the_chat(qtbot, tmp_path):
    w = window(qtbot, tmp_path, width=1800)
    w.open_review_panel(studio())
    qtbot.wait(20)
    page = w.chat_page.width()
    assert page >= 940 and w.chat_column.isVisible()
    assert max(520, round(page * 0.55)) == w.review_panel.width()


def test_workspace_switch_closes_the_panel(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    w.open_review_panel(studio())
    other = next(k for k in w.workspace_buttons if k != w.workspace_id)
    w.switch_workspace(other)
    assert not w.review_panel.isVisible()


def test_reduced_motion_opens_without_animation(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    w.open_review_panel(studio())
    assert w.review_panel.graphicsEffect() is None
    assert w.review_animation is None


def test_motion_slides_the_panel_in_once(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    w.reduced_motion = False
    w.open_review_panel(studio())
    assert w.review_animation is not None
    qtbot.waitUntil(lambda: w.review_panel.graphicsEffect() is None, timeout=2000)


def test_the_shadow_sits_on_the_panel_edge_and_ignores_the_mouse(qtbot, tmp_path):
    w = window(qtbot, tmp_path, width=1800)
    w.open_review_panel(studio())
    qtbot.wait(20)
    edge = w.review_panel.mapTo(w.chat_page, QPoint(0, 0)).x()
    shadow = w.review_shadow.geometry()
    assert w.review_shadow.isVisible()
    assert shadow.x() + shadow.width() == edge
    assert shadow.height() == w.review_panel.height()
    assert w.review_shadow.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


def test_theme_switch_reaches_the_panel(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    w.open_review_panel(studio())
    w.set_theme("dark", persist=False)
    assert w.review_panel.theme.name == "dark" and w.review_shadow.theme.name == "dark"


def built(qtbot, tmp_path, monkeypatch):
    """A real background build that adds hello.py; returns the chat's Review changes action."""
    from test_background_builds import configured

    from aedrova.agents.runtime import LocalRunner

    window_, service, _ = configured(qtbot, tmp_path, monkeypatch)
    service.fork_for_context = lambda: service
    service.close_context = lambda: None

    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Implement hello.py. [message:requirement]"
        (project / "hello.py").write_text("hello = True\n")
        return "Implemented hello.py"

    monkeypatch.setattr(LocalRunner, "run", run)
    actions = []
    finish = window_.finish_agent_response
    monkeypatch.setattr(
        window_,
        "finish_agent_response",
        lambda *a, **k: actions.append(k.get("open_changes")) or finish(*a, **k),
    )
    window_.composer.editor.setPlainText("@Aedrova build our feature")
    window_.send_message(window_.composer.editor.toPlainText())
    qtbot.waitUntil(lambda: window_.build_dialog.successful_build, timeout=10000)
    qtbot.waitUntil(lambda: any(actions), timeout=10000)
    return window_, next(a for a in actions if a)


@pytest.mark.usefixtures("agent_decides_to_build")
def test_the_chat_review_link_opens_the_docked_panel(qtbot, tmp_path, monkeypatch):
    w, review_changes = built(qtbot, tmp_path, monkeypatch)
    review_changes()
    assert not w.review_panel.isHidden()
    qtbot.waitUntil(lambda: w.review_panel.kind_label.text() == "New", timeout=10000)
    assert "hello.py" in w.review_panel.path_label.text()
    dialog = w.build_dialog.review_dialog
    assert dialog is not None and not dialog.isVisible()


@pytest.mark.usefixtures("agent_decides_to_build")
def test_the_review_link_stays_closed_in_another_workspace(qtbot, tmp_path, monkeypatch):
    w, review_changes = built(qtbot, tmp_path, monkeypatch)
    # A finished build opens its own changes on the next event-loop turn. Let that happen,
    # then close it, so the link is the only thing under test.
    qtbot.waitUntil(lambda: w.review_panel.isVisible(), timeout=5000)
    w.close_review_panel()
    w.build_dialog.workspace = "someone-elses-workspace"
    review_changes()
    assert w.review_panel.isHidden()


def test_a_busy_connection_ends_loading_with_a_message():
    """Without this, the panel would wait on "Loading changes…" forever."""
    from aedrova.desktop.review import ReviewDialog

    states = []
    flow = SimpleNamespace(
        job=None,
        cancelled=threading.Event(),
        status=SimpleNamespace(setText=lambda text: None),
        window=SimpleNamespace(connected=SimpleNamespace(enqueue=lambda *a: None)),
        set_busy=lambda value: None,
        state=SimpleNamespace(emit=lambda *a: states.append(a)),
    )
    ReviewDialog.run(flow, lambda guard: None, lambda value: None)
    assert states == [("error", "Connection busy. Try again shortly.")]


def test_escape_closes_the_panel_in_the_active_window(qtbot, tmp_path):
    """The window's own Escape shortcut sees the key first in a real, active window."""
    from PySide6.QtWidgets import QApplication

    w = window(qtbot, tmp_path)
    w.activateWindow()
    qtbot.waitActive(w)
    w.open_review_panel(studio())
    w.review_panel.code.setFocus()
    qtbot.waitUntil(lambda: QApplication.activeWindow() is w)
    qtbot.keyClick(w.review_panel.code, Qt.Key.Key_Escape)
    assert w.review_panel.isHidden()


def test_closing_forgets_the_review(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    w.open_review_panel(studio())
    w.close_review_panel()
    assert w.review_panel.review is None


def test_log_out_closes_the_panel(qtbot, tmp_path, monkeypatch):
    w = window(qtbot, tmp_path)
    w.open_review_panel(studio())
    w.account_dialog = SimpleNamespace(service=None, show=lambda: None, sign_out=lambda: None)
    with monkeypatch.context() as signed_in:
        signed_in.setattr(w, "current_user", lambda: SimpleNamespace(id="u"))
        w.log_out()
    assert w.review_panel.isHidden()
    # Timers can flush after the signed-in test override has been restored.
    assert w.current_user() is None
    from aedrova.desktop.notifications import controller

    controller(w).flush()


def test_a_revoked_flow_closes_the_panel(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    s = studio()
    w.open_review_panel(s)
    s.flow.state.emit("revoked", None)
    assert w.review_panel.isHidden()


def test_approve_while_another_action_runs_explains_instead_of_waiting(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    s = studio()
    w.open_review_panel(s)
    s.flow.job = True
    w.review_panel.approve_button.click()
    assert s.flow.applies == []
    assert w.review_panel.status.text() == "Another action is still running. Try again shortly."
    assert w.review_panel.approve_button.isEnabled()


def test_reopening_during_approve_keeps_the_review_and_finishes(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    s = studio()
    w.open_review_panel(s)
    w.review_panel.approve_button.click()
    w.open_review_panel(s)
    assert s.flow.refreshes == 1
    assert w.review_panel.review is REVIEW
    assert not w.review_panel.approve_button.isEnabled()
    s.flow.state.emit("applied", "/recovery")
    assert w.review_panel.approve_button.text() == "Approved"


@pytest.mark.usefixtures("agent_decides_to_build")
def test_revoking_the_real_flow_closes_the_panel(qtbot, tmp_path, monkeypatch):
    w, review_changes = built(qtbot, tmp_path, monkeypatch)
    review_changes()
    qtbot.waitUntil(lambda: w.review_panel.review is not None, timeout=10000)
    w.build_dialog.review_dialog.revoke()
    assert w.review_panel.isHidden()


class FakeBrowser(QWidget):
    """The browser side panel without a web page."""

    def __init__(self):
        super().__init__()
        self.pending = None
        self.address = QWidget(self)

    def release_view(self):
        pass


def with_browser(w):
    browser = FakeBrowser()
    w.chat_row.addWidget(browser)
    browser.hide()
    w.browser_panel = browser
    return browser


def test_opening_the_browser_closes_the_review(qtbot, tmp_path):
    from aedrova.desktop.window_browser import set_browser_visible

    w = window(qtbot, tmp_path)
    browser = with_browser(w)
    w.open_review_panel(studio())
    set_browser_visible(w, True)
    assert browser.isVisible() and w.review_panel.isHidden()


def test_opening_the_review_closes_the_browser(qtbot, tmp_path):
    from aedrova.desktop.window_browser import set_browser_visible

    w = window(qtbot, tmp_path)
    browser = with_browser(w)
    set_browser_visible(w, True)
    w.open_review_panel(studio())
    assert not browser.isVisible() and w.review_panel.isVisible()


def test_the_review_waits_on_the_chat_tab_while_another_tab_is_open(qtbot, tmp_path):
    w = window(qtbot, tmp_path)
    w.open_review_panel(studio())
    w.select_tab(1)
    assert not w.review_panel.isVisible()
    w.select_tab(0)
    assert w.review_panel.isVisible() and w.review_panel.review is REVIEW
