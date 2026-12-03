"""What makes a build feel finished: a design bar, and polish rounds that look at the result.

A model left alone ships the first screen that works. The brief below sets the bar before it
starts, and the polish rounds make it run the app, look at it and fix what it sees, so the
person gets something they would show someone.
"""

from __future__ import annotations

import hashlib
import subprocess

POLISH_ROUNDS = 2

BUILD_BRIEF = (
    "\nQuality bar. Anything a person will look at must feel designed and finished, not a "
    "demo. Build every screen and step the request implies, not only the first one: if it "
    "asks for an onboarding, build the whole flow with its steps, progress, a way back and a "
    "finish, and make it work. Cover the empty, loading and error state of anything that can "
    "have one. Keep one restrained palette: a neutral base, one accent, and meaning colours "
    "only for status; never several competing colours. Use a real type scale with a clear "
    "hierarchy, a consistent spacing scale, comfortable line length and sufficient contrast. "
    "Make it responsive from phone width up, with keyboard focus and readable labels. Use "
    "motion sparingly: short and purposeful, never decoration, and respect reduced motion. "
    "Write real, specific copy, never lorem ipsum or placeholders. Where the project already "
    "has a design, its existing conventions, components and tokens win over all of this. "
    "Work fast: write whole files in one edit rather than many small ones, and skip "
    "exploratory commands you do not need. If you cannot look at the app, because screenshots "
    "are refused or the tools are missing, say so once, never build your own preview tool, "
    "native window or compiler to get around it, and review the code instead. "
    "Do not stop at the first version that runs: finish the whole job.\n"
)

UPDATES_BRIEF = (
    "\nKeep the person informed as you work, the way a good colleague would. Before each "
    "meaningful step, say in one or two short plain sentences what you are about to do, and "
    "after you finish something, say in one or two sentences what you just built or found. "
    "No lists, no code, no headings and never more than two sentences per update. Do not "
    "narrate every command; update at the moments that matter. Your very first message "
    "comes before you read or run anything: one sentence on what you are about to do. Your "
    "last message is the final report.\n"
)

PLAN_BRIEF = (
    "\nFor anything a person will look at, the plan must list every screen and every state "
    "(empty, loading, error, success) and the flow between them, name the single accent colour "
    "and type approach, and say how it will be checked by running the app and looking at it.\n"
)


def polish_prompt(task, number, total):
    """The instruction for one look-and-fix round after a working first version exists."""
    return (
        f"\nPolish round {number} of {total}. A first version of this request now exists in "
        "the current folder. Do not rebuild it. Run it with app_start, open every screen and "
        "state with the screenshot tools, and look at each picture honestly as a demanding "
        "designer would: hierarchy, spacing, alignment, contrast, colour discipline, empty "
        "and error states, missing steps, copy, responsiveness, anything broken or unfinished. "
        "List what is weak, then fix it in the files, run the app again and check that the "
        "fix worked. Keep what already works. If a screenshot is refused, say so and review "
        "the code instead. If you look and find nothing to improve, change nothing and say "
        "plainly that there is nothing to improve; never invent changes. Finish with a short "
        "report of what you saw and what you changed.\nOriginal request:\n" + task
    )


def fingerprint(project):
    """A short hash of every edit in the folder since its last commit, new files included."""

    def git(*args):
        return subprocess.run(
            ["git", "-C", str(project), *args],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        ).stdout

    digest = hashlib.sha256()
    digest.update(git("status", "--porcelain").encode())
    digest.update(git("diff", "HEAD").encode())
    for name in git("ls-files", "--others", "--exclude-standard").splitlines():
        try:
            digest.update((project / name).read_bytes())
        except OSError:
            digest.update(name.encode())
    return digest.hexdigest()
