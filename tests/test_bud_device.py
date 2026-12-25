from concurrent.futures import Future
from threading import current_thread, main_thread
from uuid import uuid4

import pytest

from aedrova.browser.policy import Refusal
from aedrova.desktop.bud_device import BudDeviceWorker


class Fake:
    def __init__(self):
        self.workspace = str(uuid4())
        self.step = dict(
            id=str(uuid4()),
            task_id=str(uuid4()),
            workspace=self.workspace,
            action="read",
            args={},
            task_title="Prices",
        )
        self.requests, self.jobs, self.results, self.beats = [], [], [], []
        self.on = True

    def enabled(self):
        assert current_thread() != main_thread()
        return self.on

    def call(self, path, body, **kwargs):
        assert current_thread() != main_thread()
        self.requests.append(path)
        if path.endswith("/claim"):
            assert body["workspace"] == self.workspace
            return {"step": self.step}
        if path.endswith("/heartbeat"):
            self.beats.append(body)
        if path.endswith("/result"):
            self.results.append(body)
        return {"ok": True}

    def submit_bud(self, action, args, task_id, title):
        assert task_id == self.step["task_id"]
        self.jobs.append(Future())
        return self.jobs[-1]


@pytest.fixture
def pair(qtbot):
    f = Fake()
    worker = BudDeviceWorker(lambda: f, lambda: f, f.workspace, lambda: True)
    yield worker, f
    worker.stop()


def begin(pair, qtbot):
    worker, f = pair
    worker.start()
    qtbot.waitUntil(lambda: bool(f.jobs))
    return worker, f


def test_heartbeat_and_claim_cycle(pair, qtbot):
    w, f = begin(pair, qtbot)
    qtbot.waitUntil(lambda: len(f.requests) == 2)
    assert sorted(p.split("/")[-1] for p in f.requests) == ["claim", "heartbeat"]
    assert (w.beat.interval(), w.poll.interval()) == (30000, 3000)


def test_heartbeat_names_the_workspace_open_in_the_app(pair, qtbot):
    w, f = begin(pair, qtbot)
    qtbot.waitUntil(lambda: bool(f.beats))
    assert f.beats[0] == {"device_id": w.device_id, "workspace": f.workspace}


@pytest.mark.parametrize(
    "change",
    [{"workspace": "another"}, {"task_id": "not-a-uuid"}, {"args": None, "action": None}],
)
def test_a_leased_step_that_cannot_run_here_is_answered_not_dropped(qtbot, change):
    f = Fake()
    f.step = {key: value for key, value in f.step.items() if key not in ("args", "action")}
    f.step.update({k: v for k, v in change.items() if v is not None})
    if "args" not in change:
        f.step.update(action="read", args={})
    worker = BudDeviceWorker(lambda: f, lambda: f, f.workspace, lambda: True)
    worker.start()
    qtbot.waitUntil(lambda: bool(f.results))
    worker.stop()
    assert not f.jobs
    assert f.results[0]["ok"] is False and f.results[0]["result"]
    # The first heartbeat runs alongside the claim, so it may land after the result.
    assert any(p.endswith(f"/steps/{f.step['id']}/result") for p in f.requests)


def test_a_step_without_an_id_is_ignored(qtbot):
    f = Fake()
    f.step = {"workspace": f.workspace, "action": "read"}
    worker = BudDeviceWorker(lambda: f, lambda: f, f.workspace, lambda: True)
    worker.start()
    qtbot.waitUntil(lambda: len(f.requests) >= 2)
    qtbot.wait(50)
    worker.stop()
    assert not f.results and not f.jobs and not worker.busy


def test_runs_one_step_at_a_time_and_posts_result(pair, qtbot):
    w, f = begin(pair, qtbot)
    w.claim()
    f.jobs[0].set_result("Prices")
    qtbot.waitUntil(lambda: bool(f.results))
    assert len(f.jobs) == 1 and f.results[0]["result"] == "Prices"


def test_policy_refusal_becomes_not_ok(pair, qtbot):
    w, f = begin(pair, qtbot)
    f.jobs[0].set_exception(Refusal("Not allowed."))
    qtbot.waitUntil(lambda: bool(f.results))
    assert not f.results[0]["ok"] and f.results[0]["result"] == "Not allowed."


@pytest.mark.parametrize("value", ["x" * 13000, {"image": "private", "path": "private"}])
def test_text_only_and_capped(pair, qtbot, value):
    w, f = begin(pair, qtbot)
    f.jobs[0].set_result(value)
    qtbot.waitUntil(lambda: bool(f.results))
    text = f.results[0]["result"]
    assert "private" not in text and len(text) <= 12000


def test_step_timeout(pair, qtbot):
    w, f = begin(pair, qtbot)
    assert w.timeout.interval() == 120000
    w.expire()
    qtbot.waitUntil(lambda: bool(f.results))
    assert f.jobs[0].cancelled() and f.results[0]["result"] == "The page took too long."


def test_stops_on_signout_and_quit(pair, qtbot):
    w, f = begin(pair, qtbot)
    w.stop()
    w.claim()
    assert f.jobs[0].cancelled() and not w.poll.isActive() and not f.results


def test_no_polling_when_tasks_disabled(pair, qtbot):
    w, f = pair
    f.on = False
    w.start()
    qtbot.waitUntil(lambda: not w.busy)
    assert not f.requests and not f.jobs


def test_sensitive_result_stays_local(pair, qtbot, monkeypatch):
    monkeypatch.setattr("aedrova.security.credentials.credential_rules", lambda data: ["match"])
    w, f = begin(pair, qtbot)
    f.jobs[0].set_result("sensitive content")
    qtbot.waitUntil(lambda: bool(f.results))
    assert not f.results[0]["ok"] and "sensitive content" not in f.results[0]["result"]


def test_result_delivery_retries_without_repeating_click(pair, qtbot):
    w, f = pair
    f.step["action"] = "click"
    call = f.call
    attempts = []

    def fail_once(path, body, **kwargs):
        if path.endswith("/result"):
            attempts.append(body.copy())
            if len(attempts) == 1:
                raise TimeoutError()
        return call(path, body, **kwargs)

    f.call = fail_once
    begin(pair, qtbot)
    f.jobs[0].set_result("Done")
    qtbot.waitUntil(lambda: bool(f.results), timeout=2500)
    assert attempts[0] == attempts[1] and len(f.jobs) == 1


def test_session_end_forgets_same_task_document(pair, qtbot):
    w, f = begin(pair, qtbot)
    f.bud_document = "existing grant"
    f.navigation = lambda: setattr(f, "bud_document", None)
    w.stop()
    assert f.bud_document is None


def test_call_signals_outlive_the_worker_until_delivered(qtbot):
    """The worker thread must never hold the last reference to a main-thread signal object.

    Otherwise Qt deletes it on the worker while its result still waits on the main thread,
    and the app crashes as soon as anything looks at that event.
    """
    import gc

    from PySide6.QtCore import QThreadPool
    from shiboken6 import isValid

    from aedrova.desktop.bud_task_view import Call
    from aedrova.desktop.jobs import HOLDER

    results = []
    job = Call(lambda: 42)
    job.signals.result.connect(results.append)
    signals = job.signals
    assert signals.parent() is HOLDER  # owned on the main thread, not by the worker
    QThreadPool.globalInstance().start(job)
    del job
    gc.collect()
    qtbot.waitUntil(lambda: results == [{"value": 42}], timeout=3000)
    qtbot.waitUntil(lambda: not isValid(signals), timeout=1000)  # then cleaned up there
