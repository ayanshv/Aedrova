"""Rare moments worth a short celebration. Each plays at most once on this computer."""

from aedrova.desktop.onboarding_art import Confetti


def celebrate(window, key, over=None):
    """Confetti over `over` (or the main window). Nothing is spent while it cannot be seen."""
    name = f"celebrated/{key}"
    target = over or window.centralWidget()
    if window.settings.value(name, False, type=bool) or not target.isVisible():
        return False
    window.settings.setValue(name, True)
    if window.reduced_motion:
        return False
    Confetti(target)
    return True


def build_finished(window, queue, run_id, workspace):
    """The first successful build. People who had builds before this are not congratulated."""
    if queue is not None and any(
        row["state"] == "completed" and row["id"] != run_id
        for row in queue.ledger.rows(queue.identity(), workspace)
    ):
        window.settings.setValue("celebrated/build", True)
        return False
    return celebrate(window, "build")


def bud_saved(window, dialog, *, was_first):
    return was_first and celebrate(window, "bud", over=dialog)
