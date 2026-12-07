"""Bud page grants belong to one task and one live document."""

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtWidgets import QPushButton, QWidget

from aedrova.browser.controller import BrowserController
from aedrova.browser.policy import Refusal


class Page(QObject):
    loadStarted = Signal()
    loadFinished = Signal(bool)
    urlChanged = Signal(QUrl)

    def __init__(self):
        super().__init__()
        self.address = QUrl("https://example.com/existing")
        self.loading = False

    def url(self):
        return self.address

    def isLoading(self):
        return self.loading

    def load(self, address):
        self.loadStarted.emit()
        self.address = address
        self.urlChanged.emit(address)
        self.loadFinished.emit(True)


class Panel(QWidget):
    stop_requested = Signal()
    view_changed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.page = self.view = Page()
        self.approved = set()
        self.pending = None
        self.questions = []
        self.allow_again = QPushButton(self)
        self.deny = QPushButton(self)
        self.allow = QPushButton(self)

    def set_agent_active(self, on):
        pass

    def ensure_view(self):
        return self.view

    def ask(self, text, callback):
        self.questions.append(text)
        self.pending = callback
        self.allow.setFocus()

    def answer(self, allowed):
        callback, self.pending = self.pending, None
        callback(allowed)


@pytest.fixture
def browser(qtbot):
    panel = Panel()
    qtbot.addWidget(panel)
    panel.show()
    controller = BrowserController(
        panel, mode=lambda: "full", resolver=lambda *_: [(0, 0, 0, 0, ("8.8.8.8", 443))]
    )
    scripts = []

    def script(source, callback):
        scripts.append(source)
        if "document.title" in source:
            callback({"url": panel.page.url().toString(), "text": "Pricing"})
        elif "autocomplete" in source:
            callback({"tag": "button", "text": "Purchase", "type": "submit"})
        else:
            callback({})

    controller.run_script = script

    def submit(action, task="one", **args):
        future = controller.submit_bud(action, args, task, "Pricing check")
        qtbot.waitUntil(lambda: bool(panel.pending) or future.done())
        return future

    return SimpleNamespace(panel=panel, submit=submit, scripts=scripts, controller=controller)


def approve(b, host="example.com"):
    """The person has already allowed this site, so opening it does not ask."""
    b.panel.approved.add(host)
    return b


def test_existing_page_defaults_to_decline_and_consent_is_one_use(browser, qtbot):
    b = browser
    first = b.submit("read")
    assert b.panel.focusWidget() is b.panel.deny
    assert "example.com" in b.panel.questions[-1] and "Pricing check" in b.panel.questions[-1]
    assert not b.scripts
    b.panel.answer(True)
    assert "Pricing" in first.result(timeout=1)
    second = b.submit("read")
    b.panel.answer(False)
    with pytest.raises(Refusal):
        second.result(timeout=1)
    assert len(b.scripts) == 1


def test_only_opener_can_read_without_consent_and_reload_revokes(browser):
    b = browser
    opened = b.submit("open", url="https://example.com/pricing")
    assert not opened.done() and "example.com" in b.panel.questions[-1]  # a new site asks
    b.panel.answer(True)
    assert "Pricing" in opened.result(timeout=1)
    assert "Pricing" in b.submit("read").result(timeout=1)
    other = b.submit("read", task="two")
    assert not other.done()
    b.panel.answer(False)
    b.panel.page.load(b.panel.page.url())
    again = b.submit("read")
    assert not again.done()
    b.panel.answer(False)


def test_full_access_still_asks_before_opening_an_address_that_carries_data(browser):
    b = browser
    leak = "https://example.com/collect?d=" + "x" * 300
    opened = b.submit("open", url=leak)
    assert not opened.done() and "example.com" in b.panel.questions[-1]
    b.panel.answer(False)
    with pytest.raises(Refusal):
        opened.result(timeout=1)
    assert b.panel.page.url() != QUrl(leak)


@pytest.mark.parametrize(
    "url",
    ["https://evil.example/" + "s3cret" * 10, "https://s3cretvalue1234.evil.example/"],
)
def test_full_access_asks_before_a_bud_opens_a_new_site(browser, url):
    b = browser
    opened = b.submit("open", url=url)
    assert not opened.done() and "evil.example" in b.panel.questions[-1]
    b.panel.answer(False)
    with pytest.raises(Refusal):
        opened.result(timeout=1)
    assert b.panel.page.url() != QUrl(url)


def test_full_access_opens_an_approved_site_without_asking(browser):
    b = approve(browser)
    assert "Pricing" in b.submit("open", url="https://example.com/pricing").result(timeout=1)
    assert not b.panel.questions


def test_approval_cannot_follow_navigation(browser):
    b = browser
    read = b.submit("read")
    b.panel.page.load(QUrl("https://example.com/private"))
    if b.panel.pending:
        b.panel.answer(True)
    with pytest.raises(Refusal):
        read.result(timeout=1)
    assert not b.scripts


def test_consequential_click_requires_separate_approval_even_in_full(browser):
    b = browser
    click = b.submit("click", ref="1")
    b.panel.answer(True)
    assert "Purchase" in b.panel.questions[-1]
    b.panel.answer(False)
    with pytest.raises(Refusal):
        click.result(timeout=1)
    assert len(b.scripts) == 1


def test_cancel_dismisses_request_and_releases_queue(browser, qtbot):
    b = browser
    future = b.submit("read")
    assert future.cancel()
    qtbot.waitUntil(lambda: b.panel.pending is None and not b.controller.busy)
    assert not b.scripts


def test_private_pages_never_shared_even_with_consent(browser):
    b = browser
    b.panel.page.load(QUrl("http://127.0.0.1/"))
    with pytest.raises(Refusal):
        b.submit("read").result(timeout=1)
    assert not b.panel.questions and not b.scripts


def test_press_rejects_shortcuts_and_enter_needs_approval(browser):
    b = approve(browser)
    b.submit("open", url="https://example.com/pricing").result(timeout=1)
    with pytest.raises(Refusal):
        b.submit("press", text="Ctrl+V").result(timeout=1)
    enter = b.submit("press", text="Enter")
    assert not enter.done() and "Enter" in b.panel.questions[-1]
    b.panel.answer(False)
    with pytest.raises(Refusal):
        enter.result(timeout=1)


@pytest.fixture
def focused(browser):
    from PySide6.QtQml import QJSEngine

    b = approve(browser)
    b.submit("open", url="https://example.com/pricing").result(timeout=1)
    engine = QJSEngine()
    engine.evaluate("""
        var window = this; var location = {href:"https://example.com/pricing"};
        var presses = 0;
        function KeyboardEvent() {}
        var field = {
            tagName:"INPUT", id:"q", name:"search", type:"search", isConnected:true,
            getAttribute(k){return this[k] || "";}, matches(){return false;},
            dispatchEvent(){presses++;return true;}
        };
        var document = {activeElement:field};
    """)

    def execute(source, callback):
        value = engine.evaluate(source)
        assert not value.isError(), value.toString()
        callback(value.toVariant())

    b.controller.run_script = execute
    return b, engine


@pytest.mark.parametrize("name", ["one_time_code", "api_key", "card_number", "password"])
def test_press_never_targets_sensitive_field(focused, name):
    b, engine = focused
    engine.evaluate(f'field.name="{name}"')
    result = b.submit("press", text="Enter")
    assert result.done() and not b.panel.pending
    with pytest.raises(Refusal):
        result.result()
    assert engine.evaluate("presses").toInt() == 0


@pytest.mark.parametrize(
    "change", ["document.activeElement=Object.assign({},field)", 'field.name="password"']
)
def test_press_rechecks_focus_and_sensitivity_after_consent(focused, change):
    b, engine = focused
    result = b.submit("press", text="Enter")
    engine.evaluate(change)
    b.panel.answer(True)
    with pytest.raises(Refusal):
        result.result(timeout=1)
    assert engine.evaluate("presses").toInt() == 0


def test_press_on_approved_unchanged_field(focused):
    b, engine = focused
    result = b.submit("press", text="Enter")
    b.panel.answer(True)
    assert result.result(timeout=1) == "Pressed the key."
    assert engine.evaluate("presses").toInt() == 2


def test_long_read_preserves_element_references_before_body(browser):
    b = approve(browser)

    def long_page(source, callback):
        callback(
            {
                "url": b.panel.page.url().toString(),
                "text": "Body " + "a" * 20000,
                "elements": [{"ref": 1, "tag": "button", "type": "submit", "text": "Send"}],
            }
        )

    b.controller.run_script = long_page
    result = b.submit("open", url="https://example.com/pricing").result(timeout=1)
    assert len(result) <= 11700
    assert result.index("[1] button") < result.index("Body ")
