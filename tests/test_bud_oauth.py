"""Browser sign-in for one tool row: same checks as the gallery, reported as plain signals."""

import pytest
from PySide6.QtWidgets import QWidget

from aedrova.desktop import bud_oauth
from aedrova.desktop.bud_oauth import BudOAuth

ORIGIN, STATE = "http://127.0.0.1:8090", "a" * 43
GITHUB = {"id": "github", "name": "GitHub", "oauth_available": True}


@pytest.fixture
def flow(qtbot, monkeypatch):
    host = QWidget()
    qtbot.addWidget(host)
    host.show()
    replies, calls, opened = {}, [], []

    class API:
        def request(self, path, body=None, **kwargs):
            calls.append((path, body))
            key = path.split("?")[0]
            value = replies[key]
            if isinstance(value, Exception):
                raise value
            return value

    monkeypatch.setattr(bud_oauth, "client", lambda service: API())
    monkeypatch.setattr(bud_oauth, "connector_origin", lambda: ORIGIN)
    monkeypatch.setattr(
        bud_oauth.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True
    )
    session = BudOAuth(host, lambda operation, done: done(operation(None)), "w")
    events = []
    session.waiting.connect(lambda: events.append("waiting"))
    session.connected.connect(lambda: events.append("connected"))
    session.failed.connect(lambda message: events.append(("failed", message)))
    session.choose_resource.connect(lambda rows, link: events.append(("choose", rows, link)))
    replies["/api/buds/oauth/start"] = {"url": ORIGIN + "/buds/authorize/" + STATE, "state": STATE}
    return session, replies, calls, opened, events, host


def test_start_opens_browser_and_waits(flow):
    session, replies, calls, opened, events, _ = flow
    session.start(GITHUB, "bud-1")
    assert opened == [ORIGIN + "/buds/authorize/" + STATE]
    assert session.timer.isActive() and session.active and events == ["waiting"]
    assert calls[0][1] == {
        "workspace": "w",
        "dot": "bud-1",
        "provider": "github",
        "resource": "",
        "hours": 720,
    }


def test_connected_status_stops_polling(flow):
    session, replies, calls, opened, events, _ = flow
    session.start(GITHUB, "bud-1")
    replies["/api/buds/oauth/status"] = {"status": "connected"}
    session.poll()
    assert events[-1] == "connected" and not session.timer.isActive() and not session.active


def test_choose_resource_keeps_the_sign_in_open(flow):
    session, replies, calls, opened, events, _ = flow
    session.start(GITHUB, "bud-1")
    replies["/api/buds/oauth/status"] = {
        "status": "choose_resource",
        "resources": [{"id": "r", "name": "team/app"}],
    }
    session.poll()
    assert events[-1] == ("choose", [{"id": "r", "name": "team/app"}], False)
    assert session.active
    replies["/api/buds/oauth/select"] = {"connected": True}
    session.select("r")
    assert calls[-1] == ("/api/buds/oauth/select", {"state": STATE, "resource": "r"})
    assert events[-1] == "connected" and not session.active


def test_failed_status_reports_plainly(flow):
    session, replies, calls, opened, events, _ = flow
    session.start(GITHUB, "bud-1")
    replies["/api/buds/oauth/status"] = {"status": "failed"}
    session.poll()
    assert events[-1] == ("failed", "Sign-in did not finish. Try again.")
    assert not session.timer.isActive()


def test_expired_sign_in_stops(flow, monkeypatch):
    session, replies, calls, opened, events, _ = flow
    session.start(GITHUB, "bud-1")
    session.deadline = 0
    session.poll()
    assert events[-1] == ("failed", "Sign-in expired. Try again.")
    assert not session.timer.isActive() and not session.active


def test_hidden_host_stops_waiting(flow):
    session, replies, calls, opened, events, host = flow
    session.start(GITHUB, "bud-1")
    host.hide()
    session.poll()
    assert events[-1] == ("failed", "Sign-in expired. Try again.") and not session.active


def test_external_redirect_opens_nothing(flow):
    session, replies, calls, opened, events, _ = flow
    replies["/api/buds/oauth/start"] = {"url": "https://evil.test/x/" + STATE, "state": STATE}
    session.start(GITHUB, "bud-1")
    assert opened == [] and events == [("failed", "The service returned an invalid sign-in link.")]
    assert not session.active


def test_browser_that_cannot_open(flow, monkeypatch):
    session, replies, calls, opened, events, _ = flow
    monkeypatch.setattr(bud_oauth.QDesktopServices, "openUrl", lambda url: False)
    session.start(GITHUB, "bud-1")
    assert events == [("failed", "Your browser could not open. Try again.")]


def test_managed_search_needs_no_browser(flow):
    session, replies, calls, opened, events, _ = flow
    replies["/api/buds/connections/search"] = {"connected": True}
    session.enable_search("bud-1", "Acme research")
    assert opened == [] and events == ["connected"]
    assert calls[-1][1]["topic"] == "Acme research"


def test_service_error_before_browser_returns_the_row_to_ready(flow):
    session, replies, calls, opened, events, _ = flow
    session.attempt = object()  # a start request is in flight and then fails
    session.request_failed()
    assert events == [("failed", "Sign-in did not finish. Try again.")] and not session.active


def test_service_error_while_waiting_keeps_waiting(flow):
    session, *_ = flow
    session.start(GITHUB, "bud-1")
    session.timer.stop()
    session.request_failed()
    assert session.active and session.timer.isActive()


def test_poll_skipped_by_a_busy_dialog_tries_again(flow):
    session, replies, calls, opened, events, host = flow
    session.start(GITHUB, "bud-1")
    session.run = lambda operation, done: False  # the dialog was busy and ran nothing
    session.poll()
    assert session.active and session.timer.isActive()


def test_start_skipped_by_a_busy_dialog_is_reported(flow):
    session, replies, calls, opened, events, host = flow
    session.run = lambda operation, done: False
    session.start(GITHUB, "bud-1")
    assert events == [("failed", "Sign-in did not finish. Try again.")] and not session.active


def test_search_skipped_by_a_busy_dialog_is_reported(flow):
    session, replies, calls, opened, events, host = flow
    session.run = lambda operation, done: False
    session.enable_search("bud-1", "Acme research")
    assert events == [("failed", "Sign-in did not finish. Try again.")]


def test_stop_clears_state(flow):
    session, *_ = flow
    session.start(GITHUB, "bud-1")
    session.stop()
    assert not session.timer.isActive() and session.state == ""


def test_choosing_a_resource_still_expires(flow):
    session, replies, calls, opened, events, _ = flow
    session.start(GITHUB, "bud-1")
    replies["/api/buds/oauth/status"] = {"status": "choose_resource", "resources": []}
    session.poll()
    assert session.expiry.isActive()
    session.expiry.timeout.emit()
    assert events[-1] == ("failed", "Sign-in expired. Try again.") and not session.active


def test_failed_search_enable_is_reported(flow):
    session, replies, calls, opened, events, _ = flow
    session.run = lambda operation, done: None  # started; the dialog will report the failure
    session.enable_search("bud-1", "Acme research")
    assert session.active
    session.request_failed()
    assert events[-1] == ("failed", "Sign-in did not finish. Try again.")


def test_select_waits_for_a_busy_dialog_instead_of_dropping_the_choice(qtbot, monkeypatch):
    from aedrova.desktop import bud_oauth

    calls = []
    busy = {"value": True}

    def run(operation, completed, **options):
        if busy["value"]:
            return False
        calls.append(True)
        completed({})
        return True

    session = bud_oauth.BudOAuth(None, run, "w")
    session.state, session.deadline = "s" * 43, float("inf")
    with qtbot.waitSignal(session.connected, timeout=3000):
        session.select("r1")
        busy["value"] = False
    assert calls == [True]


def test_workspace_sign_in_without_a_bud_names_none(flow):
    session, replies, calls, opened, events, _ = flow
    session.start(GITHUB, None)
    assert calls[0][1] == {"workspace": "w", "provider": "github", "resource": "", "hours": 720}
    assert events == ["waiting"]
