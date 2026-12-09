"""One model request at a time per run, and how the main work waits for its turn.

The included AI service runs one model request per build run. The step checklist borrows
the request's own run, so the main work can arrive while the checklist is still being
written. The main work waits briefly for its turn; the checklist never waits.
"""

BUSY = "This build already has a model request running."
WAIT_SECONDS = 25.0  # longer than the checklist's own 20-second limit
POLL_SECONDS = 1.0


def is_busy(message):
    return isinstance(message, str) and message.startswith(BUSY)
