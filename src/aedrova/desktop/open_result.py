"""Open what was built, when the whole message only asks for that.

The agent works sandboxed in a copy of the project and cannot launch anything, so the app does
it. Only the person's own project folder is ever opened: work that has not been reviewed and
applied stays in the build copy.
"""

import re
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from aedrova.delivery.files import make_review, read_version

OPEN_ONLY = re.compile(
    r"^(?:(?:ok(?:ay)?|now|please|can you|could you|and)[\s,]+)*"
    r"(?:open|show|reveal|launch)(?:\s+me)?(?:\s+up)?\s+"
    r"(?P<what>it|this|that|(?:the\s+|my\s+)?"
    r"(?:web\s?page|page|website|site|app|result|project\s+folder|project|folder|files))"
    r"(?:\s+up)?"
    r"(?:\s+(?:locally|on\s+my\s+(?:computer|mac|machine|pc)|"
    r"in\s+(?:my\s+|the\s+|a\s+)?(?:browser|finder)))*"
    r"(?:\s+(?:please|for me|now))*[\s.!?]*$",
    re.IGNORECASE,
)


def open_target(text):
    """'folder' or 'page' when the whole message asks to open the result, otherwise None."""
    match = OPEN_ONLY.match(" ".join(str(text or "").split()))
    if not match:
        return None
    return "folder" if re.search(r"folder|files", match["what"], re.IGNORECASE) else "page"


def unapplied(window, folder):
    """Files from the latest finished build that the project folder does not have."""
    from aedrova.desktop.execution import execution_queue

    user = window.current_user()
    if not user:
        return []
    for row in execution_queue(window).ledger.rows(str(user.id), window.workspace_id):
        if row["state"] != "completed" or not row["project"]:
            continue
        try:
            review = make_review(row["project"])
            if review.source.resolve() != folder.resolve():
                continue
            return [
                change.path
                for change in review.changes
                if read_version(folder / change.path) != change.after
            ]
        except (OSError, ValueError, KeyError):
            return []
    return []


def open_result(window, text, composer, nickname, candidate):
    """True when the app handled the message itself."""
    from aedrova.desktop.projects import binding

    target = open_target(candidate)
    saved = binding(window).get("folder")
    folder = Path(saved) if saved else None
    if not target or folder is None or not folder.is_dir():
        return False
    page = folder / "index.html"
    if target != "page" or page.is_symlink() or not page.is_file():
        page = folder
    pending = unapplied(window, folder)
    opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(page)))
    what = f"`{page.name}`" if page != folder else f"the project folder `{folder.name}`"
    reply = (
        f"I opened {what} from `{folder}`."
        if opened
        else f"I could not open it. It is at `{page}`."
    )
    if pending:
        names = ", ".join(f"`{name}`" for name in pending[:5])
        more = f" and {len(pending) - 5} more" if len(pending) > 5 else ""
        reply += (
            f"\n\nThe latest build has changes that are not in your folder yet: {names}{more}. "
            "Use **Review changes** on that build to apply them, then ask me to open it again."
        )
    window._answer_directly(text, composer, nickname, reply)
    return True
