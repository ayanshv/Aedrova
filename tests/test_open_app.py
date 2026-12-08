"""'@Aedrova open forma' starts the connected project and shows it, without asking a model."""

import sys

import pytest
from test_connected import setup

from aedrova.desktop import open_app
from aedrova.desktop.projects import save_binding

TOOLS = {
    "python3": "Python 3.9.6",
    "python": "Python 3.12.0",  # Windows names it python.exe
    "node": None,
    "npm": None,
    "bun": None,
}
PYTHON = "python" if sys.platform == "win32" else "python3"


class FakeApp:
    def __init__(self, ports=(), running=True, output=""):
        self._ports, self.running, self.output = list(ports), running, output
        self.command = ""

    def ports(self):
        return self._ports

    def logs(self, count=60):
        return self.output


class FakeController:
    made = []
    behaviour = {}

    def __init__(self, project, **kwargs):
        self.project, self.kwargs, self.stopped = project, kwargs, False
        self.app = FakeApp(**FakeController.behaviour)
        FakeController.made.append(self)

    def do_start(self, args):
        self.app.command = args["command"]
        self.started = args["command"]
        return "The app is up."

    def shutdown(self):
        self.stopped = True


@pytest.fixture
def opened(monkeypatch):
    FakeController.made, FakeController.behaviour = [], {}
    shown = []
    monkeypatch.setattr(open_app, "RunController", FakeController)
    monkeypatch.setattr(open_app, "show_in_panel", lambda window, url: shown.append(url))
    monkeypatch.setattr("aedrova.agents.toolchain.detect", lambda *a, **k: dict(TOOLS))
    monkeypatch.setattr("aedrova.agents.run_request.free_port", lambda: 4321)
    monkeypatch.setattr("aedrova.runner.policy.available", lambda: True)
    return shown


def connected_window(qtbot, tmp_path, folder_files):
    window, _service = setup(qtbot, tmp_path)
    qtbot.waitUntil(lambda: not window.account_dialog.busy)
    project = tmp_path / "forma"
    project.mkdir()
    for name, content in folder_files.items():
        (project / name).write_text(content)
    save_binding(window, {"folder": str(project), "provider": "codex", "background_build": True})
    return window, project


def run(window, action="run"):
    """What happens once the agent has chosen to start or stop the app."""
    assert open_app.act(window, action)


def last_reply(window):
    return window.connected.agent_replies[("w", "c")][-1]["body"]


def test_open_forma_serves_a_web_page_and_shows_it(qtbot, tmp_path, opened):
    window, project = connected_window(qtbot, tmp_path, {"index.html": "<h1>hi</h1>"})
    run(window)
    qtbot.waitUntil(
        lambda: window.dot_query is None and bool(window.connected.agent_replies), timeout=5000
    )
    controller = FakeController.made[0]
    assert controller.started == f"{PYTHON} -m http.server 4321 --bind 127.0.0.1"
    assert opened == ["http://localhost:4321"]
    reply = last_reply(window)
    assert "forma" in reply.lower() and "http://localhost:4321" in reply
    assert "stop forma" in reply.lower()
    assert window.running_app.url == "http://localhost:4321"


def test_it_is_started_in_the_sandbox_without_a_prompt(qtbot, tmp_path, opened):
    window, project = connected_window(qtbot, tmp_path, {"index.html": "x"})
    run(window)
    qtbot.waitUntil(lambda: bool(FakeController.made), timeout=5000)
    controller = FakeController.made[0]
    assert controller.kwargs["mode"]() == "auto"  # the person asked for exactly this
    assert str(controller.project) == str(project)


def test_a_missing_tool_is_said_plainly_and_nothing_starts(qtbot, tmp_path, opened):
    window, _ = connected_window(
        qtbot, tmp_path, {"package.json": '{"name": "forma", "scripts": {"dev": "vite"}}'}
    )
    run(window)
    qtbot.waitUntil(
        lambda: window.dot_query is None and bool(window.connected.agent_replies), timeout=5000
    )
    assert "Node.js" in last_reply(window) and "isn't installed" in last_reply(window)
    assert FakeController.made == [] and opened == []
    assert getattr(window, "running_app", None) is None


def test_an_app_that_stops_straight_away_reports_its_last_words(qtbot, tmp_path, opened):
    FakeController.behaviour = {"running": False, "output": "Error: port busy"}
    window, _ = connected_window(qtbot, tmp_path, {"index.html": "x"})
    run(window)
    qtbot.waitUntil(
        lambda: window.dot_query is None and bool(window.connected.agent_replies), timeout=5000
    )
    assert "stopped" in last_reply(window).lower() and "port busy" in last_reply(window)
    assert opened == [] and getattr(window, "running_app", None) is None


def test_the_sandbox_being_unavailable_is_explained(qtbot, tmp_path, opened, monkeypatch):
    monkeypatch.setattr("aedrova.runner.policy.available", lambda: False)
    window, _ = connected_window(qtbot, tmp_path, {"index.html": "x"})
    run(window)
    qtbot.waitUntil(
        lambda: window.dot_query is None and bool(window.connected.agent_replies), timeout=5000
    )
    reply = last_reply(window).lower()
    assert "sandbox" in reply or "reinstall aedrova" in reply  # the Mac's reason, or Windows'
    assert FakeController.made == []


def test_stopping_stops_the_app_and_says_so(qtbot, tmp_path, opened):
    window, _ = connected_window(qtbot, tmp_path, {"index.html": "x"})
    run(window)
    qtbot.waitUntil(lambda: getattr(window, "running_app", None) is not None, timeout=5000)
    qtbot.waitUntil(lambda: window.dot_query is None, timeout=5000)
    run(window, "stop")
    qtbot.waitUntil(lambda: getattr(window, "running_app", None) is None, timeout=5000)
    assert FakeController.made[0].stopped
    qtbot.waitUntil(lambda: "stopped" in last_reply(window).lower(), timeout=5000)


def test_opening_again_replaces_the_first_run(qtbot, tmp_path, opened):
    window, _ = connected_window(qtbot, tmp_path, {"index.html": "x"})
    run(window)
    qtbot.waitUntil(lambda: getattr(window, "running_app", None) is not None, timeout=5000)
    qtbot.waitUntil(lambda: window.dot_query is None, timeout=5000)
    run(window)
    qtbot.waitUntil(lambda: len(FakeController.made) == 2, timeout=5000)
    assert FakeController.made[0].stopped


def test_without_a_project_there_is_nothing_to_start(qtbot, tmp_path, opened):
    window, _ = setup(qtbot, tmp_path)
    assert open_app.act(window, "run") is False
    assert open_app.act(window, "stop") is False


def test_an_unknown_action_does_nothing(qtbot, tmp_path, opened):
    window, _ = connected_window(qtbot, tmp_path, {"index.html": "x"})
    assert open_app.act(window, "build") is False


def test_stopping_when_nothing_runs_says_so(qtbot, tmp_path, opened):
    window, _ = connected_window(qtbot, tmp_path, {"index.html": "x"})
    run(window, "stop")
    qtbot.waitUntil(
        lambda: window.dot_query is None and bool(window.connected.agent_replies), timeout=5000
    )
    assert "Nothing is running" in last_reply(window)


def test_every_command_the_planner_writes_passes_the_run_policy(tmp_path):
    from aedrova.agents import run_request
    from aedrova.runner import policy

    found = {"python3": "3", "python": "3", "node": "1", "npm": "1", "bun": None, "pnpm": None}
    shapes = {
        "web": {"index.html": "x"},
        "node": {"package.json": '{"scripts": {"dev": "vite"}}', "node_modules/x": ""},
        "streamlit": {"app.py": "import streamlit\n", "requirements.txt": "streamlit\n"},
    }
    for name, files in shapes.items():
        folder = tmp_path / name
        for path, content in files.items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(content)
        plan = run_request.plan_run(folder, found, port=4000, importable=lambda module: True)
        assert plan.command, name
        policy.check_command(plan.command, folder)  # must not refuse


def test_a_real_page_really_starts_in_the_sandbox_and_stops(tmp_path):
    import urllib.request

    from aedrova.runner import policy

    if sys.platform != "darwin" or not policy.available():
        pytest.skip("needs the macOS sandbox")
    (tmp_path / "index.html").write_text("<h1>Forma</h1>")
    outcome = open_app.start_work(tmp_path, None)
    app = outcome.get("app")
    try:
        assert app is not None, outcome["text"]
        assert b"Forma" in urllib.request.urlopen(app.url, timeout=10).read()
        assert app.url in outcome["text"]
    finally:
        if app is not None:
            app.stop()
