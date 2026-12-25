"""Where a reply's time goes, measured on this computer and kept on this computer.

Each reply records when its stages finished, in milliseconds from the moment the request
started: workspace context read, run ready, question sent, first visible words, answer
complete and result shown. Only timings, the request kind and the model id are kept: never
the question, the answer or any workspace content. The newest records stay in a small local
file so a slow reply can be explained later (scripts/latency_bench.py reads the same fields).
"""

import json
import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger("aedrova.latency")
KEEP = 500  # records kept in the local file
_write_lock = threading.Lock()


def log_path():
    override = os.environ.get("AEDROVA_LATENCY_LOG")
    if override:
        return Path(override)
    try:
        from PySide6.QtCore import QStandardPaths

        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    except Exception:
        return None
    return Path(base) / "diagnostics" / "latency.jsonl" if base else None


class Trace:
    def __init__(self, kind):
        self.kind = kind
        self.model = ""
        self.started = time.perf_counter()
        self.marks = {}

    def mark(self, stage):
        """The first time a stage is reached counts; later calls change nothing."""
        self.marks.setdefault(stage + "_ms", round((time.perf_counter() - self.started) * 1000))

    def finish(self, *, error=False):
        self.mark("closed")
        record = {
            "at": int(time.time()),
            "kind": self.kind,
            "model": self.model,
            "error": error,
            **self.marks,
        }
        log.info("reply latency %s", json.dumps(record, sort_keys=True))
        testing = "PYTEST_CURRENT_TEST" in os.environ and "AEDROVA_LATENCY_LOG" not in os.environ
        path = None if testing else log_path()
        if path is None:
            return record
        try:
            with _write_lock:
                path.parent.mkdir(parents=True, exist_ok=True)
                lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
                lines = [*lines[-(KEEP - 1) :], json.dumps(record, sort_keys=True)]
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            pass  # diagnostics never stop a reply
        return record


class Background:
    """Run one call on its own thread and collect its result (or its error) later."""

    def __init__(self, call, *args):
        self._result = None
        self._error = None
        self._thread = threading.Thread(target=self._run, args=(call, args), daemon=True)
        self._thread.start()

    def _run(self, call, args):
        try:
            self._result = call(*args)
        except BaseException as error:  # handed to the waiting thread, never lost
            self._error = error

    def wait(self):
        self._thread.join()

    def result(self):
        self.wait()
        if self._error is not None:
            raise self._error
        return self._result
