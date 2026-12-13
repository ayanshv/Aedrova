"""Background jobs: starting them, and handing results back to a screen that may have closed.

A job's result object (its signals) is created on the interface thread. If the job is the
only thing holding it, the object is freed on the worker thread the moment the job ends,
while the interface thread may still be delivering its result. PySide then reads a
half-deleted object and the app crashes. `start` keeps those objects alive until the
interface thread has delivered everything the job sent, then frees them there.
"""

from PySide6.QtCore import QObject, QThreadPool, Signal, Slot

_held = set()  # result objects of running jobs, freed only on the interface thread
_patched = set()  # job classes whose run() hands their result objects back when done
_relay = None


class _Relay(QObject):
    finished = Signal(object)

    def __init__(self):
        super().__init__()
        self.finished.connect(self.free)

    @Slot(object)
    def free(self, objects):
        # Queued from the worker, so it runs after every result that job already sent.
        for item in objects:
            _held.discard(item)


def _hand_back(run):
    def wrapped(self):
        try:
            run(self)
        finally:
            objects = self.__dict__.pop("_job_objects", ())
            if objects:
                _relay.finished.emit(objects)

    return wrapped


def start(job, pool=None):
    """Run `job` on a pool thread, keeping its result objects alive until delivered."""
    global _relay
    if _relay is None:
        _relay = _Relay()
    objects = tuple(value for value in vars(job).values() if isinstance(value, QObject))
    if objects:
        kind = type(job)
        if kind not in _patched:
            kind.run = _hand_back(kind.run)
            _patched.add(kind)
        _held.update(objects)
        job._job_objects = objects
    (pool or QThreadPool.globalInstance()).start(job)


def deliver(signal, value):
    """Emit a result, doing nothing when the listener was destroyed while we were working."""
    try:
        signal.emit(value)
    except RuntimeError as error:
        if "deleted" not in str(error):
            raise
