"""Work that finishes after its screen is gone must end quietly, not with a crash report."""

from shiboken6 import delete

from aedrova.desktop.ai_teammates import RoleJob
from aedrova.desktop.meeting_transcript import ReviewJob
from aedrova.desktop.projects import Job


def test_a_project_job_may_outlive_its_listener(qapp):
    job = Job(lambda: "done")
    delete(job.signals)

    job.run()


def test_a_review_job_may_outlive_its_listener(qapp):
    job = ReviewJob(lambda: "done")
    delete(job.signals)

    job.run()


def test_a_role_job_may_outlive_its_listener(qapp, monkeypatch):
    monkeypatch.setattr("aedrova.teammates.advisor.advise", lambda *a: "advice")
    job = RoleJob("engineering", "codex")
    delete(job.signals)

    job.run()


def test_a_job_with_a_listener_still_delivers(qapp):
    job, got = Job(lambda: "done"), []
    job.signals.finished.connect(got.append)

    job.run()

    assert got == [{"value": "done"}]
