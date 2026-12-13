"""Fetch the steps written for a request without holding up the request itself."""

import threading

from PySide6.QtCore import QObject, QRunnable, Signal

from aedrova.agents import step_plan


class StepPlanSignals(QObject):
    ready = Signal(object)


class StepPlanJob(QRunnable):
    def __init__(self, access, task, flow, cancelled):
        super().__init__()
        self.signals = StepPlanSignals()
        self.arguments = (access, task, flow, cancelled)

    def run(self):
        self.signals.ready.emit(step_plan.steps_for(*self.arguments))


def request_steps(window, task, flow, access, cancelled=None, current=lambda: True):
    """Ask included AI for this request's steps, through the request's own run.

    The task list swaps them in on arrival. Without included AI (the person's own Codex),
    there is no access and the standard steps simply stay.
    """
    if access is None or not current():
        return None
    workspace = window.workspace_id
    feed = window.agent_feed
    job = StepPlanJob(access, task, flow, cancelled or threading.Event())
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
    from aedrova.desktop.jobs import start as start_job

    start_job(job)
    return job
