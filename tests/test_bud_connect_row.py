"""One tool row: every step of connecting happens in place, in plain words."""

import pytest
from PySide6.QtCore import QObject, Qt, Signal

from aedrova.desktop.bud_connect_row import ConnectRow

STRIPE = {"id": "stripe", "name": "Stripe", "oauth_available": True}


class FakeOAuth(QObject):
    waiting = Signal()
    choose_resource = Signal(list, bool)
    connected = Signal()
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.calls = []

    def start(self, provider, bud_id):
        self.calls.append(("start", provider["id"], bud_id))

    def select(self, resource):
        self.calls.append(("select", resource))

    def enable_search(self, bud_id, topic):
        self.calls.append(("search", bud_id, topic))


@pytest.fixture
def make(qtbot):
    def build(provider=STRIPE, **kwargs):
        starts = []
        row = ConnectRow(provider, "Finance", starts.append, **kwargs)
        qtbot.addWidget(row)
        row.show()
        return row, starts

    return build


def test_ready_row_reads_its_reason_and_offers_connect(make):
    row, _ = make()
    assert row.state == "ready"
    assert row.subtitle.text() == "Reads payments, refunds and payouts"
    assert row.action.text() == "Connect"


def test_clicking_anywhere_on_the_row_starts_once(make, qtbot):
    row, starts = make()
    qtbot.mouseClick(row, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(row, Qt.MouseButton.LeftButton)
    assert starts == [row]
    assert row.state == "busy"


def test_keyboard_starts_the_row(make, qtbot):
    row, starts = make()
    row.setFocus()
    qtbot.keyClick(row, Qt.Key.Key_Return)
    assert starts == [row]


def test_waiting_then_connected_reads_honestly(make):
    row, _ = make()
    oauth = FakeOAuth()
    row.activate()
    row.begin(oauth, "bud-1")
    assert oauth.calls == [("start", "stripe", "bud-1")]
    oauth.waiting.emit()
    assert row.subtitle.text() == "Finish in your browser. We'll pick up right here."
    assert row.action.text() == "Connecting"
    oauth.connected.emit()
    assert row.state == "connected"
    assert row.subtitle.text() == "Connected · Finance asks before any change"
    assert row.action.text() == "Connected"


def test_choose_resource_opens_in_place_and_selects(make):
    row, _ = make({"id": "github", "name": "GitHub", "oauth_available": True})
    oauth = FakeOAuth()
    row.activate()
    row.begin(oauth, "bud-1")
    oauth.choose_resource.emit([{"id": "r1", "name": "team/app"}], False)
    assert row.state == "choose" and row.picker.isVisible() and not row.link.isVisible()
    row.picker.setCurrentIndex(row.picker.findData("r1"))
    row.use.click()
    assert oauth.calls[-1] == ("select", "r1")


def test_figma_link_is_normalised_before_select(make):
    row, _ = make({"id": "figma", "name": "Figma", "oauth_available": True})
    oauth = FakeOAuth()
    row.activate()
    row.begin(oauth, "bud-1")
    oauth.choose_resource.emit([], True)
    assert row.link.isVisible()
    row.link.setText("https://www.figma.com/design/AbCdEf123456/Onboarding")
    row.use.click()
    assert oauth.calls[-1] == ("select", "AbCdEf123456")


def test_failure_returns_to_ready_with_try_again(make, qtbot):
    row, starts = make()
    oauth = FakeOAuth()
    row.activate()
    row.begin(oauth, "bud-1")
    oauth.failed.emit("Sign-in expired. Try again.")
    assert row.state == "ready"
    assert row.subtitle.text() == "Sign-in expired. Try again."
    assert row.action.text() == "Try again"
    qtbot.mouseClick(row, Qt.MouseButton.LeftButton)
    assert len(starts) == 2


def test_unavailable_tool_is_honest_and_inert(make, qtbot):
    row, starts = make({"id": "quickbooks", "name": "QuickBooks"})
    assert row.state == "unavailable"
    assert row.subtitle.text() == "Sign-in isn't available for this tool yet."
    assert row.action.text() == "Not available yet" and not row.action.isEnabled()
    qtbot.mouseClick(row, Qt.MouseButton.LeftButton)
    assert starts == []


def test_existing_connection_starts_connected(make, qtbot):
    row, starts = make(connected=True)
    assert row.state == "connected"
    qtbot.mouseClick(row, Qt.MouseButton.LeftButton)
    assert starts == []


def test_managed_search_asks_for_a_topic_in_place(make):
    row, _ = make(
        {"id": "search", "name": "Web search", "managed_available": True},
        topic_hint="Acme research",
    )
    oauth = FakeOAuth()
    row.activate()
    row.begin(oauth, "bud-1")
    assert row.state == "choose" and row.link.text() == "Acme research"
    row.use.click()
    assert oauth.calls == [("search", "bud-1", "Acme research")]
    oauth.connected.emit()
    assert row.state == "connected"


def test_state_changes_are_announced(make):
    row, _ = make()
    seen = []
    row.state_changed.connect(lambda key, state: seen.append((key, state)))
    oauth = FakeOAuth()
    row.activate()
    row.begin(oauth, "bud-1")
    oauth.connected.emit()
    assert seen == [("stripe", "busy"), ("stripe", "connected")]


def test_choose_with_nothing_to_pick_can_try_again(make):
    row, starts = make({"id": "notion", "name": "Notion", "oauth_available": True})
    oauth = FakeOAuth()
    oauth.stop = lambda: oauth.calls.append(("stop",))
    row.activate()
    row.begin(oauth, "bud-1")
    oauth.choose_resource.emit([], False)
    assert row.action.isEnabled() and row.action.text() == "Try again"
    row.action.click()
    assert ("stop",) in oauth.calls and len(starts) == 2 and row.state == "busy"


def test_a_released_row_ignores_its_old_session(make):
    row, _ = make()
    oauth = FakeOAuth()
    row.activate()
    row.begin(oauth, "bud-1")
    row.release()
    oauth.connected.emit()
    assert row.state == "busy"


def test_use_this_answers_at_once_while_the_service_connects(make):
    row, _ = make({"id": "github", "name": "GitHub", "oauth_available": True})
    oauth = FakeOAuth()
    row.activate()
    row.begin(oauth, "bud-1")
    oauth.choose_resource.emit([{"id": "r1", "name": "team/app"}], False)
    row.picker.setCurrentIndex(row.picker.findData("r1"))
    row.use.click()
    assert row.state == "busy" and not row.chooser.isVisible()
    assert row.subtitle.text() == "Connecting team/app…"
