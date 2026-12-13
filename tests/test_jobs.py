"""Background jobs hand their result objects back to the interface thread to be freed."""

import re
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, Signal

from aedrova.desktop.jobs import deliver, start


class Done(QObject):
    ready = Signal(object)


class Work(QRunnable):
    def __init__(self, freed):
        super().__init__()
        self.signals = Done()
        self.signals.destroyed.connect(
            lambda: freed.append(threading.current_thread() is threading.main_thread()),
            Qt.ConnectionType.DirectConnection,
        )

    def run(self):
        deliver(self.signals.ready, 1)


def test_result_objects_are_freed_on_the_interface_thread(qtbot):
    # Freeing them on the worker thread races the interface thread delivering the result,
    # which crashes the app (PySide reads the half-deleted object).
    freed, got, ours = [], [], set()
    for _ in range(20):
        job = Work(freed)
        ours.add(id(job.signals))
        job.signals.ready.connect(got.append)
        start(job)
        del job
    from aedrova.desktop import jobs

    qtbot.waitUntil(
        lambda: len(got) == 20 and not ours & {id(o) for o in jobs._held}, timeout=5000
    )
    # PySide may keep the last queued arguments a little longer, so a few can still be alive.
    assert len(freed) >= 15
    assert all(freed)


def test_jobs_are_started_through_the_helper():
    source = Path(__file__).parents[1] / "src" / "aedrova"
    offenders = [
        str(path.relative_to(source))
        for path in source.rglob("*.py")
        if re.search(r"(globalInstance\(\)|_pool)\.start\(", path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
