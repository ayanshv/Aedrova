"""'Open it' is answered by the app: the agent runs sandboxed and cannot launch anything."""

from pathlib import Path

import pytest
from PySide6.QtGui import QDesktopServices
from test_background_builds import configured

from aedrova.agents.runtime import LocalRunner
from aedrova.desktop.builds import start_background_build
from aedrova.desktop.open_result import open_target


@pytest.mark.parametrize(
    "text",
    [
        "open it",
        "open it locally on my computer",
        "Can you open the page in my browser?",
        "ok now open the website please",
        "show me the folder",
        "launch the app on my mac",
    ],
)
def test_requests_that_only_ask_to_open(text):
    assert open_target(text)


@pytest.mark.parametrize(
    "text",
    [
        "open the settings modal when the button is clicked",
        "make it open locally on my computer",
        "open it and add a dark mode",
        "don't open it",
        "open a pull request",
        "create a hello world web page",
    ],
)
def test_other_requests_still_reach_the_agent(text):
    assert open_target(text) is None


def opened_by(qtbot, window, monkeypatch, message):
    opened, replies = [], []
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        lambda url: opened.append(str(Path(url.toLocalFile()))) or True,  # native separators
    )
    monkeypatch.setattr(
        window, "finish_conversation_response", lambda *a: replies.append(a[3])
    )
    # Finish the previous send before submitting the same idempotent request again.
    qtbot.waitUntil(lambda: not window.connected.pending, timeout=5000)
    window.composer.editor.setPlainText(message)
    window.send_message(message)
    qtbot.waitUntil(lambda: bool(replies), timeout=5000)
    return opened, replies[-1]


def test_open_it_opens_the_applied_page_without_a_model_call(qtbot, tmp_path, monkeypatch):
    window, _, root = configured(qtbot, tmp_path, monkeypatch)
    monkeypatch.setattr(LocalRunner, "run", lambda *a, **k: pytest.fail("no model call"))
    (root / "index.html").write_text("<h1>Hi</h1>")
    opened, reply = opened_by(qtbot, window, monkeypatch, "@Aedrova open it locally")
    assert opened == [str(root / "index.html")]
    assert "I opened" in reply


@pytest.mark.usefixtures("agent_decides_to_build")
def test_open_it_never_opens_unapplied_work_and_says_so(qtbot, tmp_path, monkeypatch):
    window, _, root = configured(qtbot, tmp_path, monkeypatch)

    def run(self, provider, project, prompt, *, plan):
        if plan:
            return "Implement hello. [message:requirement]"
        (project / "index.html").write_text("<h1>Hi</h1>")
        return "Built."

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Build a page")
    queue = window.execution_queue
    qtbot.waitUntil(
        lambda: queue.ledger.rows("u", "w")[0]["state"] == "completed", timeout=15000
    )
    opened, reply = opened_by(qtbot, window, monkeypatch, "@Aedrova open it")
    assert opened == [str(root)]
    assert "not in your folder yet" in reply and "index.html" in reply
    # Once applied, the page itself opens and nothing is reported as pending.
    (root / "index.html").write_text("<h1>Hi</h1>")
    opened, reply = opened_by(qtbot, window, monkeypatch, "@Aedrova open it")
    assert opened == [str(root / "index.html")]
    assert "not in your folder yet" not in reply
