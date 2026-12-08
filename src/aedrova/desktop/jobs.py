"""Handing a background result back to a screen that may already be closed."""


def deliver(signal, value):
    """Emit a result, doing nothing when the listener was destroyed while we were working."""
    try:
        signal.emit(value)
    except RuntimeError as error:
        if "deleted" not in str(error):
            raise
