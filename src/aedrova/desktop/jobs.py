"""Handing a background result back to a screen that may already be closed."""

from PySide6.QtCore import QObject

# Owns every background job's signal object on the main thread. Without an owner, the worker
# thread can drop the last Python reference when the job ends, and Qt then deletes the object
# on the worker while its result is still queued on the main thread: the next thing that looks
# at that event (an application-wide filter, say) touches freed memory and the app crashes.
HOLDER = QObject()


def deliver(signal, value):
    """Emit a result, doing nothing when the listener was destroyed while we were working."""
    try:
        signal.emit(value)
    except RuntimeError as error:
        if "deleted" not in str(error):
            raise


def owns_signals(attribute="signals"):
    """Class decorator for a QRunnable whose results travel through ``self.<attribute>``.

    The signal object is owned on the main thread while the job runs, and once the job is done
    it is deleted there, after every result it sent has been delivered.
    """

    def wrap(cls):
        setup, work = cls.__init__, cls.run

        def __init__(self, *args, **kwargs):
            setup(self, *args, **kwargs)
            signals = getattr(self, attribute, None)
            if isinstance(signals, QObject):
                signals.setParent(HOLDER)

        def run(self):
            try:
                work(self)
            finally:
                signals = getattr(self, attribute, None)
                if isinstance(signals, QObject):
                    try:
                        signals.deleteLater()  # queued behind its results, on its own thread
                    except RuntimeError:
                        pass

        __init__.__doc__, run.__doc__ = setup.__doc__, work.__doc__
        cls.__init__, cls.run = __init__, run
        return cls

    return wrap
