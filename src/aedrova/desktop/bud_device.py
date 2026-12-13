"""One signed-in desktop session executes browser requests in its current workspace."""

from uuid import UUID, uuid4

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication

from aedrova.browser.controller import Stopped
from aedrova.browser.policy import Refusal
from aedrova.desktop.bud_task_view import Call
from aedrova.desktop.jobs import deliver

ROOT = "/api/buds/device/"
OTHER_WORKSPACE = "This step is for another workspace. Open that workspace in Aedrova to run it."
UNREADABLE = "Couldn’t read this browser step."


class BudDeviceWorker(QObject):
    completed = Signal(object)

    def __init__(self, tasks, controller, workspace, valid, parent=None, device_id=None):
        super().__init__(parent)
        self.tasks, self.controller, self.valid = tasks, controller, valid
        self.workspace = workspace
        self.device_id = device_id or str(uuid4())
        self.active = self.busy = self.beating = False
        self.browser = None
        self.future = None
        self.beat, self.poll, self.timeout = QTimer(self), QTimer(self), QTimer(self)
        for timer, interval, callback in (
            (self.beat, 30000, self.heartbeat),
            (self.poll, 3000, self.claim),
            (self.timeout, 120000, self.expire),
        ):
            timer.setInterval(interval)
            timer.timeout.connect(callback)
        self.retry = QTimer(self)
        self.retry.setSingleShot(True)
        self.retry.timeout.connect(self.send_result)
        self.timeout.setSingleShot(True)
        self.completed.connect(self.finish)
        QApplication.instance().aboutToQuit.connect(self.stop)

    def start(self):
        self.active = True
        self.beat.start()
        self.poll.start()
        self.heartbeat()
        self.claim()

    def stop(self):
        self.active = False
        for timer in (self.beat, self.poll, self.timeout, self.retry):
            timer.stop()
        future, self.future = self.future, None
        if future is not None:
            future.cancel()

        if self.browser is not None:
            self.browser.bud_document = None
            self.browser = None

    def live(self):
        if self.active and not self.valid():
            self.stop()
        return self.active

    def request(self, path, callback, **fields):
        body = dict(device_id=self.device_id, **fields)

        def send():
            if not self.active:
                return None
            tasks = self.tasks()
            if self.active and tasks.enabled() and self.active:
                return tasks.call(ROOT + path, body, timeout=10)
            return None

        job = Call(send)
        job.signals.result.connect(callback)
        from aedrova.desktop.jobs import start as start_job

        start_job(job)

    def heartbeat(self):
        if self.live() and not self.beating:
            self.beating = True
            self.request("heartbeat", self.beaten, workspace=self.workspace)

    @Slot(object)
    def beaten(self, result):
        self.beating = False

    def claim(self):
        if self.live() and not self.busy:
            self.busy = True
            self.request("claim", self.claimed, workspace=self.workspace)

    @Slot(object)
    def claimed(self, result):
        if not self.live():
            self.busy = False
            return
        try:
            step = (result.get("value") or {}).get("step")
            if not step:
                self.busy = False
                return
            self.step = str(UUID(step["id"]))
        except (AttributeError, TypeError, KeyError, ValueError):
            self.busy = False
            return
        # From here the server has leased this step to this device: always answer it.
        if step.get("workspace") != self.workspace:
            self.post(False, OTHER_WORKSPACE)
            return
        try:
            task = str(UUID(step["task_id"]))
            action, args = step["action"], step["args"]
            title = step["task_title"]
        except (TypeError, KeyError, ValueError):
            self.post(False, UNREADABLE)
            return
        try:
            self.browser = self.controller()
            self.future = self.browser.submit_bud(action, args, task, title)
            self.timeout.start()
            signal = self.completed
            self.future.add_done_callback(lambda done: deliver(signal, done))
        except Exception:
            self.post(False, "Couldn’t start the browser.")

    @Slot(object)
    def finish(self, future):
        if future is not self.future or not self.live():
            return
        self.future = None
        self.timeout.stop()
        try:
            value = future.result()
        except (Refusal, Stopped) as exc:
            self.post(False, str(exc))
        except Exception:
            self.post(False, "Couldn’t complete this browser step.")
        else:
            if isinstance(value, str):
                self.post(True, value)
            elif isinstance(value, dict) and "image" in value:
                self.post(True, "Screenshot kept on this computer.")
            else:
                self.post(False, "The browser returned no text.")

    def expire(self):
        if self.future is not None:
            future, self.future = self.future, None
            future.cancel()
            self.post(False, "The page took too long.")

    def post(self, ok, text):
        from aedrova.security.credentials import credential_rules

        if credential_rules(text.encode("utf-8", "replace")):
            ok, text = False, "The page may contain private credentials. Nothing was shared."
        self.payload = {"ok": ok, "result": text[:12000]}
        self.attempts = 0
        self.send_result()

    def send_result(self):
        if self.live():
            self.attempts += 1
            self.request(f"steps/{self.step}/result", self.posted, **self.payload)

    @Slot(object)
    def posted(self, result):
        if "error" in result and not result.get("gone") and self.attempts < 3 and self.live():
            self.retry.start(1000)
            return
        self.payload = None
        self.busy = False


def sync_device(dashboard):
    """Discard in-flight callbacks when the account or workspace changes."""
    from aedrova.desktop.window_browser import ensure_browser
    from aedrova.dots.client import client
    from aedrova.dots.tasks import TaskClient

    window = dashboard.window
    service = dashboard.account.service
    workspace = str(window.workspace_id)
    user = getattr(getattr(service, "user", None), "id", None)
    scope = (id(service), user, workspace)
    old = getattr(dashboard, "bud_device", None)
    if old is not None:
        if old.scope == scope and old.live():
            return
        old.stop()
        old.deleteLater()
        dashboard.bud_device = None

    def valid():
        return (
            dashboard.active
            and dashboard.account.service is service
            and getattr(service.user, "id", None) == user
            and str(window.workspace_id) == workspace
            and window.settings.value("browser/enabled", True, type=bool)
        )

    if not user or not valid():
        return
    try:
        UUID(workspace)
    except ValueError:
        return

    def controller():
        ensure_browser(window)
        return window.browser_controller

    if not hasattr(window, "bud_device_id"):
        window.bud_device_id = str(uuid4())
    worker = BudDeviceWorker(
        lambda: TaskClient(client(service)),
        controller,
        workspace,
        valid,
        window,
        window.bud_device_id,
    )
    worker.scope = scope
    dashboard.bud_device = worker
    worker.start()
