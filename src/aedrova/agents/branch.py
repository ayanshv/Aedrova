"""The agent works on its own branch of the person's real folder.

Aedrova alone runs git here. The agent's sandbox keeps `.git` read-only, so it can edit files
but cannot commit, push or switch branches. Everything on the branch can be undone by deleting it.
"""

import os
import re
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from aedrova.agents.checkout import excluded, git

PREFIX = "aedrova/"
NAME_LIMIT = 40
IDENTITY = (
    "-c",
    "user.name=Aedrova",
    "-c",
    "user.email=build@aedrova.local",
    "-c",
    "commit.gpgsign=false",
)


@dataclass(frozen=True)
class BranchRun:
    folder: Path
    branch: str
    base_branch: str
    base_commit: str


@dataclass(frozen=True)
class Authority:
    """What the agent allowance lets Aedrova do without asking.

    `commit` False means the person approves the commit. `push` and `pull_request` are
    "ask" or "auto": the person approves, or Aedrova goes ahead on the agent branch only.
    """

    commit: bool
    push: str
    pull_request: str


AUTHORITY = {
    "ask": Authority(False, "ask", "ask"),
    "auto": Authority(True, "ask", "ask"),
    "full": Authority(True, "auto", "auto"),
}


def authority(mode):
    return AUTHORITY.get(mode, AUTHORITY["ask"])


def preflight(folder):
    """None when the folder can be worked on directly, otherwise a plain reason why not."""
    try:
        root = Path(folder).expanduser().resolve(strict=True)
    except OSError:
        return "The project folder could not be found."
    if not root.is_dir() or root in {Path.home().resolve(), Path(root.anchor)}:
        return "Choose a specific project folder, not your home or disk root."
    try:
        top = git(root, "rev-parse", "--show-toplevel").strip()
    except ValueError:
        return "This folder is not a Git project, so the agent works in a safe copy."
    if Path(top).resolve() != root:
        return "This folder is inside a larger Git project, so the agent works in a safe copy."
    try:
        git(root, "rev-parse", "--verify", "-q", "HEAD")
    except ValueError:
        return "This Git project has no commits yet, so the agent works in a safe copy."
    try:
        git(root, "symbolic-ref", "-q", "HEAD")
    except ValueError:
        return "Git is not on a branch right now, so the agent works in a safe copy."
    if git(root, "status", "--porcelain").strip():
        return "You have uncommitted changes, so the agent works in a safe copy."
    return None


def branch_name(task, existing):
    text = unicodedata.normalize("NFKD", str(task or "")).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:NAME_LIMIT].strip("-") or "task"
    name = PREFIX + slug
    number = 2
    while name in existing:
        name = f"{PREFIX}{slug}-{number}"
        number += 1
    return name


def start(folder, task):
    reason = preflight(folder)
    if reason:
        raise ValueError(reason)
    root = Path(folder).expanduser().resolve()
    base_branch = git(root, "symbolic-ref", "--short", "HEAD").strip()
    base_commit = git(root, "rev-parse", "HEAD").strip()
    existing = set(git(root, "branch", "--format=%(refname:short)").split())
    name = branch_name(task, existing)
    git(root, "checkout", "-q", "-b", name)
    return BranchRun(root, name, base_branch, base_commit)


def commit(run, message):
    """Commit what the agent changed. Returns the new commit, or None when nothing changed."""
    git(run.folder, "add", "--all")
    for name in git(run.folder, "diff", "--cached", "--name-only", "-z").split("\0"):
        if name and excluded(Path(name)):
            git(run.folder, "reset", "-q", "--", name)
    if not git(run.folder, "diff", "--cached", "--name-only").strip():
        return None
    git(run.folder, *IDENTITY, "commit", "-q", "-m", message)
    return git(run.folder, "rev-parse", "HEAD").strip()


def undo(run):
    """Drop everything the agent did and put the person back on their own branch."""
    git(run.folder, "reset", "-q", "--hard")
    git(run.folder, "clean", "-fdq")
    git(run.folder, "checkout", "-q", run.base_branch)
    git(run.folder, "branch", "-D", run.branch)
    for ref in git(
        run.folder, "for-each-ref", "--format=%(refname)", "refs/aedrova/checkpoints/" + run.branch
    ).split():
        git(run.folder, "update-ref", "-d", ref)  # the run's saved checkpoints go with it


def _guard(run):
    if run.branch == run.base_branch or not run.branch.startswith(PREFIX):
        raise ValueError("Aedrova only publishes its own agent branch, never your main branch.")


def _remote(run):
    remotes = git(run.folder, "remote").split()
    if not remotes:
        raise ValueError("This project has no Git remote, so there is nowhere to push.")
    return "origin" if "origin" in remotes else remotes[0]


def push(run):
    """Push the agent branch with the person's own Git sign-in. Never forced, never main."""
    _guard(run)
    remote = _remote(run)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(run.folder),
                "-c",
                "core.hooksPath=/dev/null",
                "push",
                "--set-upstream",
                remote,
                f"refs/heads/{run.branch}:refs/heads/{run.branch}",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Git could not reach the remote. Check your connection.") from exc
    if result.returncode:
        # Git's own message can include the remote address, so it is not shown.
        raise ValueError(
            f"Git could not push {run.branch}. Check your Git sign-in and access, "
            f"then run: git push --set-upstream {remote} {run.branch}"
        )


def open_pull_request(run, title, body):
    """Open a pull request for the pushed agent branch with the GitHub helper. Returns its URL."""
    _guard(run)
    from aedrova.delivery.github import gh_path, github_environment

    try:
        result = subprocess.run(
            [
                gh_path(),
                "pr",
                "create",
                "--head",
                run.branch,
                "--base",
                run.base_branch,
                "--title",
                title,
                "--body",
                body,
            ],
            cwd=run.folder,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            env=github_environment(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("The GitHub helper could not open the pull request.") from exc
    lines = [line for line in result.stdout.splitlines() if line.startswith("https://")]
    if result.returncode or not lines:
        raise ValueError("GitHub did not open the pull request. Open it from the pushed branch.")
    return lines[-1]


def has_changes(run):
    return bool(git(run.folder, "status", "--porcelain").strip())


def settle(run, mode, message, *, verification="missing"):
    """Commit, push and open a pull request as far as the agent allowance goes by itself.

    Returns what happened and what still needs the person's approval, for the chat to show.
    A failed push or pull request never undoes the commit.
    """
    allowed = authority(mode if verification == "passed" else "ask")
    outcome = {
        "commit": None,
        "pushed": False,
        "pull_request_url": None,
        "needs_approval": [],
        "problems": [],
    }
    pending = has_changes(run)
    if pending:
        if allowed.commit:
            outcome["commit"] = commit(run, message)
        else:
            outcome["needs_approval"].append("commit")
    changed = bool(outcome["commit"]) or pending
    if changed and outcome["commit"]:
        if allowed.push == "auto":
            try:
                push(run)
                outcome["pushed"] = True
            except ValueError as exc:
                outcome["problems"].append(str(exc))
        if outcome["pushed"] and allowed.pull_request == "auto":
            try:
                outcome["pull_request_url"] = open_pull_request(run, message, PULL_REQUEST_BODY)
            except ValueError as exc:
                outcome["problems"].append(str(exc))
    if changed and not outcome["pushed"] and allowed.push == "ask":
        outcome["needs_approval"].append("push")
    if changed and not outcome["pull_request_url"] and allowed.pull_request == "ask":
        outcome["needs_approval"].append("pull_request")
    outcome["changed"] = changed
    outcome["git_note"] = describe(run, outcome, changed)
    return outcome


PULL_REQUEST_BODY = "Opened by the Aedrova agent from a request in chat. Review before merging."


def describe(run, outcome, changed):
    where = f"`{run.branch}`"
    if not changed:
        return f"No files changed, so there is nothing on {where} to keep."
    undo_hint = f"To undo, switch back to `{run.base_branch}` and delete {where}."
    if "commit" in outcome["needs_approval"]:
        return f"The changes are on {where} and not committed yet. {undo_hint}"
    if outcome["pull_request_url"]:
        url = outcome["pull_request_url"]
        return f"Committed on {where}, pushed, and opened a pull request: {url}"
    if outcome["pushed"]:
        sentence = f"Committed on {where} and pushed it."
    else:
        sentence = f"Committed on {where}."
    if outcome["problems"]:
        return f"{sentence} {' '.join(outcome['problems'])} {undo_hint}"
    return f"{sentence} {undo_hint}"


def act(run, action, message=""):
    """Do one step the person approved from the chat card. Raises ValueError with a plain reason.

    "pull_request" pushes the branch first, so it is one approval for both.
    """
    if action == "commit":
        if not commit(run, message):
            raise ValueError("There was nothing new to commit.")
        return {"commit": True}
    if action == "push":
        push(run)
        return {"pushed": True}
    if action == "pull_request":
        push(run)
        return {
            "pushed": True,
            "pull_request_url": open_pull_request(run, message, PULL_REQUEST_BODY),
        }
    raise ValueError("Unknown action.")


def _numstat(folder, *args):
    files = added = removed = 0
    for line in git(folder, "diff", "--numstat", *args).splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        files += 1
        added += int(parts[0]) if parts[0].isdigit() else 0
        removed += int(parts[1]) if parts[1].isdigit() else 0
    return files, added, removed


def summary(run):
    """(files, added lines, removed lines) the agent changed: committed or still waiting."""
    if not has_changes(run):
        return _numstat(run.folder, run.base_commit, "HEAD")
    files, added, removed = _numstat(run.folder, "HEAD")
    for name in git(run.folder, "ls-files", "--others", "--exclude-standard", "-z").split("\0"):
        if not name or excluded(Path(name)):
            continue
        files += 1
        try:
            path = run.folder / name
            if path.stat().st_size <= 1024 * 1024:
                added += len(path.read_text(encoding="utf-8").splitlines())
        except (OSError, UnicodeDecodeError):
            pass
    return files, added, removed
