"""Fetch the steps written for a request without holding up the request itself."""

import threading

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from aedrova.agents import step_plan
from aedrova.agents.managed import application_ai_origin


class StepPlanSignals(QObject):
    ready = Signal(object)


class StepPlanJob(QRunnable):
    def __init__(self, origin, token, workspace, task, flow, cancelled):
        super().__init__()
        self.signals = StepPlanSignals()
        self.arguments = (origin, token, workspace, "codex", task, flow, cancelled)

    def run(self):
        self.signals.ready.emit(step_plan.steps_for(*self.arguments))


def request_steps(window, task, flow, cancelled=None, current=lambda: True):
    """Ask included AI for this request's steps; the task list swaps them in on arrival.

    Without included AI (the person's own Codex), the standard steps simply stay.
    """
    try:
        origin = application_ai_origin()
        token = window.account_dialog.service.realtime_credentials()[2]
    except Exception:
        return None
    if not origin or not token:
        return None
    workspace = window.workspace_id
    feed = window.agent_feed
    job = StepPlanJob(origin, token, workspace, task, flow, cancelled or threading.Event())
    window.step_plan_job = job

    def ready(steps):
        # A newer request, a finished one or another workspace means these steps are stale.
        if (
            getattr(window, "step_plan_job", None) is not job
            or window.workspace_id != workspace
            or not current()
        ):
            return
        window.step_plan_job = None
        if steps:
            feed.personalize(steps, flow)

    job.signals.ready.connect(ready)
    QThreadPool.globalInstance().start(job)
    return job
