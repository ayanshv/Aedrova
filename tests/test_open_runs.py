"""A request the app never closed must not keep the workspace's one AI slot."""

import os

from aedrova.agents import open_runs
from aedrova.agents.managed import BUSY_SLOT, ManagedClient, ServiceRefused

DEAD = 999_999_999  # no such process


def client(monkeypatch, refuse_until_closed):
    made = ManagedClient("https://aedrova.com", "t" * 40)
    calls = []

    def request(path, body=None, **kwargs):
        calls.append(path)
        if path == "/api/runs" and refuse_until_closed and refuse_until_closed not in calls:
            raise ServiceRefused(BUSY_SLOT, 429)
        return {"ok": True}

    monkeypatch.setattr(made, "request", request)
    return made, calls


def test_a_run_left_by_a_dead_app_is_closed_when_the_slot_is_busy(monkeypatch):
    open_runs.remember("https://aedrova.com", "old" * 10, pid=DEAD)
    made, calls = client(monkeypatch, "/api/runs/" + "old" * 10 + "/close")
    assert made.request_run({}) == {"ok": True}
    assert calls[:3] == ["/api/runs", "/api/runs/" + "old" * 10 + "/close", "/api/runs"]
    assert not open_runs.abandoned("https://aedrova.com")


def test_a_run_still_owned_by_a_live_app_is_left_alone():
    open_runs.remember("https://aedrova.com", "live" * 8, pid=os.getpid())
    assert open_runs.abandoned("https://aedrova.com") == []


def test_closing_forgets_the_run(monkeypatch):
    open_runs.remember("https://aedrova.com", "done" * 8, pid=DEAD)
    made, _ = client(monkeypatch, "")
    made._run_id = "done" * 8
    made.close()
    assert open_runs.abandoned("https://aedrova.com") == []
