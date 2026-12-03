"""Saved points in an agent run that it can go back to.

A checkpoint is a commit object of the whole working tree, made with a private index and kept
under a hidden ref (`refs/aedrova/checkpoints/<branch>/<n>`). It never moves the branch, never
changes the person's staged files and never includes secret or ignored files. Restoring puts the
tracked and new files back as they were and removes files added since, leaving secret and ignored
files alone.
"""

import os
import re
import subprocess
import tempfile
from pathlib import Path

from aedrova.agents.branch import IDENTITY, PREFIX
from aedrova.agents.checkout import excluded

ROOT = "refs/aedrova/checkpoints/"
LIMIT = 50  # checkpoints kept per branch


def _global_excludes():
    """The person's own global ignore file, so their ignored files stay out and untouched."""
    try:
        value = subprocess.run(
            ["git", "config", "--global", "--get", "core.excludesFile"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not value:
        default = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "git"
        value = str(default / "ignore")
    if value.startswith("~"):  # git expands ~ with HOME on every platform, Windows included
        value = (os.environ.get("HOME") or str(Path.home())) + value[1:]
    path = Path(value)
    return path if path.is_file() else None


def _git(folder, *args, index=None, stdin=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    excludes = _global_excludes()
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
    result = subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "core.fsmonitor=false",
            *(["-c", f"core.excludesFile={excludes}"] if excludes else []),
            "-C",
            str(folder),
            *args,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        input=stdin,
        env=env,
        timeout=120,
    )
    if result.returncode:
        raise ValueError("Git could not save or restore this checkpoint: " + result.stderr[-300:])
    return result.stdout


def _guard(run):
    if not run.branch.startswith(PREFIX) or run.branch == run.base_branch:
        raise ValueError("Checkpoints work only on the agent branch, never on your own branch.")
    current = _git(run.folder, "symbolic-ref", "--short", "HEAD").strip()
    if current != run.branch:
        raise ValueError(f"The project is not on {run.branch} any more, so nothing was changed.")


def _prefix(run):
    return ROOT + run.branch + "/"


def _snapshot(run):
    """Tree of the working folder as it is now, minus secret files, with a private index."""
    with tempfile.TemporaryDirectory(prefix="aedrova-checkpoint-") as scratch:
        index = Path(scratch) / "index"
        _git(run.folder, "read-tree", "HEAD", index=index)
        _git(run.folder, "add", "--all", index=index)
        nested = [
            line.split("\t", 1)[1]
            for line in _git(run.folder, "ls-files", "-s", index=index).splitlines()
            if line.startswith("160000 ") and "\t" in line
        ]
        if nested:
            raise ValueError(
                f"This project has another Git repository inside it ({nested[0]}), so "
                "checkpoints are off here. Commit or remove that folder's own .git first."
            )
        names = [n for n in _git(run.folder, "ls-files", "-z", index=index).split("\0") if n]
        secret = [n for n in names if excluded(Path(n))]
        if secret:
            _git(run.folder, "rm", "--cached", "-q", "--", *secret, index=index)
        return _git(run.folder, "write-tree", index=index).strip(), [
            n for n in names if n not in secret
        ]


def listing(run):
    _guard(run)
    rows = []
    output = _git(
        run.folder,
        "for-each-ref",
        "--format=%(refname)%00%(objectname)%00%(contents:subject)",
        _prefix(run),
    )
    for line in output.splitlines():
        ref, commit, label = (line.split("\0") + ["", ""])[:3]
        number = ref.rsplit("/", 1)[-1]
        if number.isdigit():
            rows.append({"id": number, "commit": commit, "label": label})
    return sorted(rows, key=lambda r: int(r["id"]))


def create(run, label):
    _guard(run)
    label = " ".join(str(label or "Checkpoint").split())[:120] or "Checkpoint"
    tree, files = _snapshot(run)
    commit = _git(
        run.folder, *IDENTITY, "commit-tree", tree, "-p", "HEAD", stdin=label + "\n"
    ).strip()
    existing = listing(run)
    number = str(int(existing[-1]["id"]) + 1 if existing else 1)
    _git(run.folder, "update-ref", _prefix(run) + number, commit)
    for old in existing[: max(0, len(existing) + 1 - LIMIT)]:
        _git(run.folder, "update-ref", "-d", _prefix(run) + old["id"])
    return {"id": number, "label": label, "files": files}


def restore(run, checkpoint_id):
    _guard(run)
    if not re.fullmatch(r"[0-9]{1,6}", str(checkpoint_id)):
        raise ValueError("That checkpoint is not one of this run's checkpoints.")
    saved = next((r for r in listing(run) if r["id"] == str(checkpoint_id)), None)
    if saved is None:
        raise ValueError("That checkpoint is not one of this run's checkpoints.")
    _tree, now = _snapshot(run)
    then = {
        n
        for n in _git(run.folder, "ls-tree", "-r", "-z", "--name-only", saved["commit"]).split("\0")
        if n
    }
    removed = sorted(n for n in now if n not in then and not excluded(Path(n)))
    root = run.folder.resolve()
    for name in removed:  # check every path first, then delete: never half a restore
        parent = (run.folder / name).parent.resolve()
        if parent != root / Path(name).parent or not parent.is_relative_to(root):
            raise ValueError("A file to remove is behind a link, so nothing was restored.")
    try:
        for name in removed:
            (run.folder / name).unlink(missing_ok=True)
        # Puts each saved file back; the person's staged files are left as they are.
        with tempfile.TemporaryDirectory(prefix="aedrova-checkpoint-") as scratch:
            index = Path(scratch) / "index"
            _git(run.folder, "read-tree", saved["commit"], index=index)
            _git(run.folder, "checkout-index", "-a", "-f", index=index)
    except OSError as error:
        raise ValueError("The checkpoint could not be fully restored: " + str(error)) from error
    return {"restored": saved["id"], "label": saved["label"], "removed": removed}
