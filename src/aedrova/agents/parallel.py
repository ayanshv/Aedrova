"""Run independent reads at the same time instead of one after another.

Context for a reply comes from many small database reads (one per channel, thread or
source). Each waits a full network round trip, so reading them one by one made a workspace
question wait several seconds before the model was even asked.

The reads keep their own checks: each still carries the person's session and runs under
row-level security. A read session that is open on the calling thread (see
IdentityService.background_read) is the same operation, so the workers join it for the
duration of these calls and leave it afterwards.
"""

from concurrent.futures import ThreadPoolExecutor, wait

WORKERS = 8  # enough to hide round trips without flooding the database with one request


def run_all(service, calls, workers=WORKERS):
    """Results in the order of `calls`. Every call finishes before anything is raised, then
    the first failure in that order is raised, so an error never depends on timing."""
    calls = list(calls)
    if len(calls) <= 1:
        return [call() for call in calls]
    state = getattr(service, "_read_state", None)
    batch = getattr(state, "batch", None) if state is not None else None

    def joined(call):
        if batch is None:
            return call()
        previous = getattr(state, "batch", None)
        state.batch = batch
        try:
            return call()
        finally:
            state.batch = previous

    with ThreadPoolExecutor(max_workers=min(workers, len(calls))) as pool:
        futures = [pool.submit(joined, call) for call in calls]
        wait(futures)
    for future in futures:
        error = future.exception()
        if error is not None:
            raise error
    return [future.result() for future in futures]
