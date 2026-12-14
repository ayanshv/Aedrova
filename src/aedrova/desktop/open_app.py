"""'@Aedrova open forma': start the connected project and show it, with no model involved.

Which command starts a project is read from its own files, so the answer is quick and says
plainly what is missing. The app runs inside the same sandbox the agent's run tools use, stays
running until the person says "stop forma" (or Aedrova quits), and opens in the browser panel.
"""

from __future__ import annotations

import tempfile
import threading
from types import SimpleNamespace

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

from aedrova.agents import run_request, toolchain
from aedrova.agents.context import authorize
from aedrova.agents.runtime import PRIVATE_HOME_PATHS
from aedrova.desktop.jobs import owns_signals
from aedrova.desktop.projects import binding
from aedrova.runner import policy
from aedrova.runner.controller import RunController


class RunningApp:
    """The person's project, running now."""

    def __init__(self, name, url, controller, folder):
        self.name, self.url, self.controller, self.folder = name, url, controller, folder

    def stop(self):
        self.controller.shutdown()


class Signals(QObject):
    done = Signal(object)


@owns_signals()
class Job(QRunnable):
    def __init__(self, work):
        super().__init__()
        self.work, self.signals = work, Signals()

    def run(self):
        try:
            outcome = self.work()
        except Exception:
            outcome = {"text": "I couldn't start your app. Check the project and try again."}
        self.signals.done.emit(outcome)


def show_in_panel(window, url):
    """Open the app in the browser panel beside the conversation."""
    from aedrova.desktop.window_browser import set_browser_visible

    set_browser_visible(window, True)
    window.browser_panel.go(url)


def start_work(folder, previous):
    """Runs off the interface thread: plan, start, and report in plain words."""
    if previous is not None:
        previous.stop()
    found = toolchain.detect()
    plan = run_request.plan_run(folder, found, port=run_request.free_port())
    if plan.command is None:
        return {"text": plan.problem}
    if not policy.available():
        return {"text": policy.unavailable_reason()}
    controller = RunController(
        folder,
        mode=lambda: "auto",  # the person asked for exactly this, and the sandbox still applies
        approve=lambda *_: True,
        emit=lambda _text: None,
        shots_dir=tempfile.mkdtemp(prefix="aedrova-open-"),
        private_paths=PRIVATE_HOME_PATHS,
        local_ports=set(),
    )
    try:
        controller.do_start({"command": plan.command})
    except policy.Refusal as refusal:
        return {"text": str(refusal)}
    if not controller.app.running:
        output = controller.app.logs(8).strip()
        controller.shutdown()
        return {
            "text": f"{plan.name} stopped right after it started."
            + (f" Its last output:\n```\n{output}\n```" if output else "")
        }
    ports = controller.app.ports()
    port = plan.port or (ports[0] if ports else None)
    if port is None:
        return {
            "app": RunningApp(plan.name, "", controller, folder),
            "text": f"**{plan.name}** is running. It opens its own window. "
            f"Say “stop {plan.name}” when you're done.",
        }
    url = f"http://localhost:{port}"
    return {
        "app": RunningApp(plan.name, url, controller, folder),
        "text": f"**{plan.name}** is running at {url}, and I opened it in the browser panel. "
        f"Say “stop {plan.name}” when you're done.",
    }


def stop_running(window):
    running = getattr(window, "running_app", None)
    window.running_app = None
    if running is not None:
        running.stop()


def act(window, action):
    """Start or stop the connected project's app, as the agent decided. True when under way."""
    user = window.current_user()
    folder = binding(window).get("folder", "") if user else ""
    if not folder:
        return False
    running = getattr(window, "running_app", None)
    if action == "stop":
        if running is None:
            return deliver(window, lambda: {"text": "Nothing is running right now."}, stopping=True)
        return deliver(window, lambda: stop_work(running), stopping=True)
    if action == "run":
        return deliver(window, lambda: start_work(folder, running))
    return False


def stop_work(running):
    running.stop()
    return {"text": f"Stopped {running.name}."}


def deliver(window, work, *, stopping=False):
    """Do `work` in the background and answer in the conversation, like a local greeting."""
    if not window.connected or not window.connected.active or not window.current_user():
        return False
    workspace, channel = window.workspace_id, window.channel_id
    user = str(window.current_user().id)
    service = window.account_dialog.service
    try:
        if channel not in authorize(window.account_dialog.snapshot, workspace, user):
            return False
    except PermissionError:
        return False
    stopped = threading.Event()
    pending = SimpleNamespace(
        workspace=workspace,
        channel=channel,
        bud=None,
        runner=SimpleNamespace(cancel=stopped.set, cancelled=stopped),
    )
    window.dot_query = pending
    if not stopping:
        window.agent_activity(workspace, "Starting your app…")
    job = Job(work)

    def finish(outcome):
        if window.dot_query is not pending:
            return
        window.dot_query = None
        app = outcome.get("app")
        if stopped.is_set() or not window.current_user():
            if app is not None:
                app.stop()
            return
        if stopping:
            window.running_app = None
        if app is not None:
            window.running_app = app
            if not getattr(window, "running_app_cleanup", False):
                window.running_app_cleanup = True
                from PySide6.QtWidgets import QApplication

                QApplication.instance().aboutToQuit.connect(lambda: stop_running(window))
            if app.url:
                show_in_panel(window, app.url)
        if (
            str(window.current_user().id) != user
            or window.account_dialog.service is not service
            or (window.workspace_id, window.channel_id) != (workspace, channel)
        ):
            return
        origin = getattr(window, "agent_request_origin", None)
        parent = origin[2] if origin and origin[:2] == (workspace, channel) else None
        prompt_id = origin[3] if origin and origin[:2] == (workspace, channel) else None
        nickname = next(
            (
                row["nickname"]
                for row in window.account_dialog.snapshot.get("agent_preferences", [])
                if row["workspace_id"] == workspace
            ),
            "Aedrova",
        )
        window.agent_feed.clear()
        window.finish_conversation_response(
            workspace, channel, parent, outcome["text"], nickname, prompt_id
        )

    job.signals.done.connect(lambda outcome: QTimer.singleShot(0, window, lambda: finish(outcome)))
    window._open_app_job = job  # the signals live as long as the job
    QThreadPool.globalInstance().start(job)
    return True
