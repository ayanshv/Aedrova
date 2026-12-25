"""Which AI runs are open, so one left behind by a closed app can be given back.

The service holds a workspace's slot until the run is closed or times out. Only run IDs are
kept here; closing one still needs the signed-in person's own access.
"""

import json
import os
import threading
from pathlib import Path

_lock = threading.Lock()


def ledger_path():
    from PySide6.QtCore import QStandardPaths

    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    return Path(base) / "open-runs.json"


def _read():
    try:
        data = json.loads(ledger_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data):
    try:
        path = ledger_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass  # the service still times the run out


def remember(origin, run_id, pid=None):
    with _lock:
        data = _read()
        data[run_id] = {"origin": origin, "pid": pid or os.getpid()}
        _write(data)


def forget(run_id):
    with _lock:
        data = _read()
        if data.pop(run_id, None) is not None:
            _write(data)


def _alive(pid):
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
        return bool(handle)
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except OSError:
        return True
    return True


def abandoned(origin):
    """Runs this computer opened whose app is no longer running."""
    with _lock:
        return [
            run_id
            for run_id, row in _read().items()
            if row.get("origin") == origin and not _alive(int(row.get("pid") or 0) or 999_999_999)
        ]
