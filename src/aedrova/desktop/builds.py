"""Private local build studio using real provider runtimes."""

import json
import logging
import shutil
import sys
import tempfile
import threading
import time
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from aedrova.agents import branch, toolchain
from aedrova.agents.checkout import changes, git, prepare
from aedrova.agents.context import WorkspaceContext, authorize, gather
from aedrova.agents.craft import POLISH_ROUNDS, fingerprint, polish_prompt
from aedrova.agents.file_lock import open_private_file
from aedrova.agents.intent import asks_for_standalone_build
from aedrova.agents.managed import ManagedClient, ai_access_mode, application_ai_origin
from aedrova.agents.retrieval import cited_plan, retrieval_record
from aedrova.agents.runtime import (
    CLARIFICATION,
    BuildCancelled,
    LocalRunner,
    already_asked,
    clarification_question,
    context_path,
    instructions,
    readable_error,
)
from aedrova.desktop.clarification import ClarificationForm
from aedrova.desktop.controls import (
    AppDialog,
    CodingProviderChoice,
    PermissionChoice,
    choose_project,
)
from aedrova.desktop.conversation import markdown_html
from aedrova.desktop.dialog_frame import actions, frame
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.first_time import build_finished
from aedrova.desktop.jobs import deliver, owns_signals
from aedrova.desktop.materials import system_font
from aedrova.desktop.response_actions import CHOICE_MARKER
from aedrova.identity.service import ReadInterrupted

logger = logging.getLogger(__name__)


class Signals(QObject):
    progress = Signal(str)
    started_reading = Signal()
    live = Signal(object)
    access = Signal(object)  # the run's included AI access, once open, for the checklist
    reply = Signal(str)
    permission = Signal(object)
    finished = Signal(object)


@owns_signals()
class ContextJob(QRunnable):
    def __init__(
        self,
        service,
        workspace,
        cancelled,
        generation,
        managed_origin="",
        query="",
        preferred_channel="",
        teammate=None,
        standalone=False,
        pinned=(),
    ):
        super().__init__()
        self.signals = Signals()
        self.service, self.workspace = service, workspace
        self.cancelled, self.generation = cancelled, generation
        self.managed_origin = managed_origin
        self.query = query
        self.preferred_channel = preferred_channel
        self.teammate = teammate
        self.standalone = standalone
        self.pinned = tuple(pinned)

    def run(self):
        try:
            batch = getattr(self.service, "background_read", None)
            with batch(self.cancelled.is_set) if batch else nullcontext():
                if self.standalone and not self.pinned:
                    self.signals.progress.emit("Checking workspace access…")
                    user = str(self.service.user.id)
                    if hasattr(self.service, "context_snapshot"):
                        snapshot = self.service.context_snapshot(
                            self.workspace, self.cancelled.is_set
                        )
                    else:
                        snapshot = self.service.snapshot()
                    allowed = authorize(snapshot, self.workspace, user)
                    if self.preferred_channel and self.preferred_channel not in allowed:
                        raise PermissionError("The original conversation is unavailable.")
                    context = WorkspaceContext(
                        self.workspace, user, frozenset(), "", 0, "Aedrova", "codex"
                    )
                else:
                    context = gather(
                        self.service,
                        self.workspace,
                        self.cancelled.is_set,
                        self.signals.progress.emit,
                        query=self.query,
                        preferred_channel=self.preferred_channel,
                        pinned=self.pinned,
                    )
            result = {"context": context}
            if self.teammate:
                live = next(
                    (
                        r
                        for r in self.service.ai_teammates(self.workspace)["items"]
                        if r["id"] == self.teammate["id"]
                    ),
                    None,
                )
                if not live or live["paused"] or live["version"] != self.teammate["version"]:
                    raise PermissionError("Teammate settings changed. Send a fresh assignment.")
                from aedrova.connectors.service import evidence

                self.signals.progress.emit("Reading the teammate’s connected tool resources…")
                external = evidence(
                    str(self.service.user.id),
                    self.workspace,
                    live,
                    cancelled=self.cancelled.is_set,
                )

                authorize(self.service.snapshot(), self.workspace, str(self.service.user.id))
                fresh = next(
                    (
                        r
                        for r in self.service.ai_teammates(self.workspace)["items"]
                        if r["id"] == live["id"]
                    ),
                    None,
                )
                if not fresh or fresh["paused"] or fresh["version"] != live["version"]:
                    raise PermissionError("Teammate settings changed during tool retrieval.")
                context = result["context"]
                result["context"] = replace(context, text=context.text + "\n" + external)
            from aedrova.agents.managed import application_origin

            if not self.standalone and application_origin():
                buds = self.service.dots(self.workspace)["items"]
                if buds:
                    from aedrova.dots.client import client

                    result["buds"] = buds
                    result["dot_client"] = client(self.service)
            if self.managed_origin:
                _, _, access, user = self.service.realtime_credentials()
                if user != str(self.service.user.id):
                    raise PermissionError("Your build account changed. Sign in again.")
                result["managed"] = ManagedClient(self.managed_origin, access)
        except ReadInterrupted:
            result = {"error": "Context collection cancelled."}
        except (PermissionError, ValueError, InterruptedError, TimeoutError) as exc:
            result = {"error": readable_error(exc, str(exc))}
        except Exception:
            result = {
                "error": "Could not retrieve workspace context. Check your connection "
                "and sign in again before retrying. If context decisions are not configured, "
                "the workspace owner must apply the context scalability SQL migration."
            }
        finally:
            close = getattr(self.service, "close_context", None)
            if (
                getattr(self.service, "is_context_clone", False)
                and not self.standalone
                and "result" in locals()
                and "error" not in result
            ):
                result["context_service"] = self.service
            elif close:
                close()
        deliver(self.signals.finished, {"generation": self.generation, "result": result})


WORKSPACE_TOOLS_BRIEF = (
    "\nAedrova's workspace tools are available: project_map, workspace_search and "
    "workspace_read (the team's chat, meetings, decisions and product memory for this run), "
    "workspace_search with refresh=true for missing or updated requirements, "
    "team_activity (recent Bud findings and build progress), connected_resources and github "
    "(the project's issues and pull requests). "
    "Use them to find requirements and decisions before you change code, instead of asking "
    "the person for something the workspace already says."
)
BUD_TOOLS_BRIEF = (
    " When specialist input would materially improve the build, check team_activity for prior "
    "findings, use team_buds to choose a specialist, then use bud_delegate. Include the objective, "
    "deliverable, relevant approved context and source references. Send independent assignments "
    "separately, continue work while they run, and check progress with bud_task. If the plan only "
    "has one active workflow slot, a Bud may have to wait for this build to finish. Report pending "
    "work rather than waiting indefinitely. Use a follow-up "
    "assignment with the earlier task reference and the requested revision. Reconcile findings "
    "with project evidence and be explicit about any work still pending. After reading each "
    "completed result, call bud_task again with reconciliation explaining what changed or why "
    "you declined the advice. Use revision_of to link follow-ups. Pending reviews hold delivery."
)
CHECKPOINT_BRIEF = (
    " Save a checkpoint when a meaningful part works, and restore_checkpoint to go back when "
    "an approach fails."
)


ACTIVITY_SUMMARY_LIMIT = 500
ACTIVITY_REF_LIMIT = 300
ACTIVITY_REFS = 20
ACTIVITY_TIMEOUT = 15
FAILURE_REASON_LIMIT = 200
REDACTED = "[redacted]"
_activity_pool = None


def activity_pool():
    """One worker, so one build's events reach the server in the order they happened."""
    global _activity_pool
    if _activity_pool is None:
        _activity_pool = QThreadPool()
        _activity_pool.setMaxThreadCount(1)
    return _activity_pool


def redacted(text):
    """Credential-looking words replaced; None when a credential still remains."""
    from aedrova.security.credentials import credential_rules

    words = [REDACTED if credential_rules(word.encode()) else word for word in text.split(" ")]
    text = " ".join(words)
    return None if credential_rules(text.encode()) else text


class ActivityPost(QRunnable):
    def __init__(self, service, body):
        super().__init__()
        self.service, self.body = service, body

    def run(self):
        try:
            from aedrova.dots import client
            from aedrova.dots.tasks import TaskClient

            tasks = TaskClient(client.client(self.service))
            # A server with Bud tasks off has no activity route; the cached check spares it
            # a 404 on every build, and a 404 here forgets the cached yes.
            if not tasks.enabled():
                return
            tasks.call("/api/activity", self.body, timeout=ACTIVITY_TIMEOUT)
        except Exception as exc:  # noqa: BLE001 - activity is best effort; the build goes on
            # The reply body could echo the request, so only the type and status are logged.
            logger.info(
                "Build activity not recorded (%s, status %s)",
                type(exc).__name__,
                getattr(exc, "status", "none"),
            )


def post_build_activity(service, workspace, kind, summary, refs=(), visible_to="workspace"):
    """Record a build in the shared workspace activity, on a background thread, never failing."""
    summary = (summary or "").strip()
    if not summary or not workspace:
        return
    summary = redacted(summary) or kind.replace("_", " ").capitalize()
    # A reference is a branch or link: one holding a credential is dropped, not half-kept.
    refs = [str(ref) for ref in refs if ref and redacted(str(ref)) == str(ref)]
    body = {
        "workspace": str(workspace),
        "kind": kind,
        "summary": summary[:ACTIVITY_SUMMARY_LIMIT],
        "refs": [ref[:ACTIVITY_REF_LIMIT] for ref in refs][:ACTIVITY_REFS],
        "visible_to": visible_to,
    }
    activity_pool().start(ActivityPost(service, body))


def first_line(text):
    return next((line.strip() for line in (text or "").splitlines() if line.strip()), "")


def completion_activity(request_line, result):
    """The finished build in one line for the activity log: never its output, files or diff."""
    commands = result.get("commands") or []
    if result.get("verification"):
        from aedrova.agents.checks import kind

        commands = list({r["command"]: r for r in commands if kind(r.get("command"))}.values())
    passed = sum(check.get("state") == "passed" for check in commands)
    failed = sum(check.get("state") == "failed" for check in commands)
    unknown = len(commands) - passed - failed
    refs = [ref for ref in (result.get("branch"), result.get("pull_request_url")) if ref]
    parts = [request_line or "Build"]
    if result.get("branch"):
        parts.append("Branch " + result["branch"])
    if result.get("pull_request_url"):
        parts.append("Pull request " + result["pull_request_url"])
    parts.append(
        f"Checks: {passed} passed · {failed} failed · {unknown} unverified"
        if commands
        else "Checks: none recorded"
    )
    return ". ".join(parts), refs


def private_origin(window, workspace, channel_id):
    """True when a build came from a direct or private conversation, or one we cannot find."""
    try:
        channel = window.store.channel(workspace, channel_id)
    except Exception:  # noqa: BLE001 - an unknown origin stays private
        return True
    return bool(channel.direct or channel.private)


def resumed_branch(session):
    """The agent branch a saved session worked on, if it is still the one checked out."""
    folder = Path(session.get("project", "")).expanduser()
    name = session.get("branch", "")
    if not session.get("thread") or not Path(session.get("home", "")).is_dir():
        raise ValueError("This run's saved session is gone, so it cannot resume. Send it again.")
    try:
        current = git(folder, "symbolic-ref", "--short", "HEAD").strip()
    except (ValueError, OSError):
        current = ""
    if not name.startswith(branch.PREFIX) or current != name:
        raise ValueError(
            f"The agent's branch {name} is not checked out in this folder any more, so its "
            "session cannot resume. Switch back to it, or send the request again."
        )
    return branch.BranchRun(
        folder.resolve(), name, session.get("base_branch", ""), session.get("base_commit", "")
    )


@owns_signals()
class BuildJob(QRunnable):
    def __init__(
        self, context, repository, task, provider, plan, project=None, approved="", baseline=""
    ):
        super().__init__()
        self.signals = Signals()
        self.baseline = baseline
        self.context, self.repository, self.task = context, repository, task
        self.provider, self.plan, self.project, self.approved = "codex", plan, project, approved
        self.teammate = None
        self.bud = None
        self.ledger = None
        self.managed_client = None
        self.model_choice = None
        self.context_service = None
        self.assignments = {}
        self.dot_client = None
        self.requests = []  # what was asked for, by whom, and what was seen to work
        self.workspace_buds = ()
        self.run_id = None
        self.shots_dir = None  # set by the dialog: where this run's pictures are kept
        self.run_ports = None  # shared with the browser panel: ports of the app being run
        self.resume = None  # a saved session to carry on instead of starting fresh
        self.standalone = False
        self.new_project = False  # building the plan of an empty folder: no code or chat to read
        self.new_project_model = ""  # the model that planned this new project, when Auto chose
        self.copy_session = False  # this phase's conversation is deleted when the phase ends
        self.runner = LocalRunner(self.signals.progress.emit, self.permission)
        self.runner.live_item = self.signals.live.emit

    def planning_session(self):
        if not (self.plan and self.ledger and self.run_id and self.provider == "codex"):
            return
        if (
            self.bud
            or self.teammate
            or self.standalone
            or getattr(self, "interactive_telemetry", False)
        ):
            return
        model = getattr(self.runner.managed, "model", None)
        digest, thread = self.ledger.planning_thread(
            self.run_id, self.context, [self.provider, model]
        )
        if not digest:
            return
        if sys.platform == "win32":
            from aedrova.agents.windows_sandbox import state_folder

            home = state_folder()
        else:
            home = self.ledger.directory / "planning" / self.run_id
        self.runner.session_home = home
        if thread and already_asked(self.task):
            self.runner.resume_thread = thread
        self.runner.on_session = lambda value: self.ledger.save_planning_thread(
            self.run_id, digest, value
        )

    def start_run_tools(self):
        """Tools to run the app and look at it, or None where that is not available."""
        from aedrova.agents.runtime import PRIVATE_HOME_PATHS
        from aedrova.runner import policy as run_policy
        from aedrova.runner.bridge import RunBridge
        from aedrova.runner.controller import RunController

        if self.shots_dir is None or not run_policy.available():
            return None
        controller = RunController(
            self.project,
            mode=lambda: self.runner.permission_mode,
            approve=self.permission,
            emit=lambda text: self.runner.emit(text),
            shots_dir=self.shots_dir,
            private_paths=PRIVATE_HOME_PATHS,
            local_ports=self.run_ports,
        )
        bridge = RunBridge(controller)
        self.runner.run_tools = bridge.launch_config()
        return controller, bridge

    def polish(self, prompt, result, untouched):
        """Look at the first version and fix what is weak, for a few rounds at most.

        A round that changes nothing ends it early; its "nothing to improve" note is not
        the report, so the last round that did change something stays the report.
        """
        from aedrova.agents.routing import CodingAdapter

        before = fingerprint(self.project)
        if before == untouched:
            return result  # nothing was built, so there is nothing to look at
        for number in range(1, POLISH_ROUNDS + 1):
            self.signals.progress.emit(
                "First version ready. Polishing it…"
                if number == 1
                else f"Polishing it further, round {number}…"
            )
            again = CodingAdapter(self.provider, self.runner).execute(
                self.project,
                prompt + polish_prompt(self.task, number, POLISH_ROUNDS),
                plan=False,
            )
            if self.runner.cancelled.is_set():
                raise BuildCancelled()
            after = fingerprint(self.project)
            if after == before:
                break
            result, before = again, after
        return result

    def refresh_context(self, query):
        return gather(
            self.context_service,
            self.context.workspace_id,
            self.runner.cancelled.is_set,
            self.signals.progress.emit,
            query=query,
        )

    def start_workspace_tools(self, branch_run):
        """Project, workspace and checkpoint tools for the agent, or None if they cannot start."""
        from aedrova.agents.workspace_tools import WorkspaceBridge, WorkspaceController

        try:
            controller = WorkspaceController(
                self.project,
                self.context,
                cache_dir=self.map_cache(),
                refresh=self.refresh_context if self.context_service else None,
                bud_client=self.dot_client,
                buds=self.workspace_buds,
                delegation_scope=str((self.resume or {}).get("scope") or self.run_id or uuid4()),
                assignments=self.assignments,
                save_assignments=self.save_assignments,
                approve=(
                    self.permission if not self.plan and not (self.bud or self.teammate) else None
                ),
                branch_run=branch_run,
                emit=self.runner.emit,
            )
            bridge = WorkspaceBridge(controller)
            self.runner.workspace_tools = bridge.launch_config()
        except OSError:
            return None
        return controller, bridge

    def map_cache(self):
        return (
            self.ledger.directory / "project-maps"
            if self.ledger
            else Path(tempfile.gettempdir()) / "aedrova-project-maps"
        )

    def project_map_text(self):
        """A short map of the project so the agent starts oriented. Never fatal."""
        from aedrova.agents import project_map

        folder = self.project if self.project is not None else self.repository
        try:
            return project_map.summary(project_map.cached(Path(folder), self.map_cache()))
        except Exception:  # noqa: BLE001 - a map is a help, never a reason a build fails
            return ""

    def save_assignments(self, assignments):
        self.assignments = {key: dict(item) for key, item in assignments.items()}
        if self.runner.thread_id and self.runner.session_home:
            self.runner.on_session(self.runner.thread_id)

    def keep_session(self, branch_run, home=None):
        """Keep the agent's conversation on disk so this run can resume if it is stopped.

        A resumed run passes the saved home, and records the session on its own row too.
        """
        if not (self.ledger and self.run_id) or self.bud or self.teammate:
            return
        if home:
            home = Path(home)
        elif sys.platform == "win32":
            from aedrova.agents import windows_sandbox

            # The sandbox setup lives in Windows' one lasting Codex home, so sessions do too.
            home = windows_sandbox.state_folder()
        else:
            home = self.ledger.directory / "sessions" / self.run_id
        record = {
            "home": str(home),
            "scope": (self.resume or {}).get("scope") or self.run_id,
            "provider": self.provider,
            "project": str(branch_run.folder),
            "branch": branch_run.branch,
            "base_branch": branch_run.base_branch,
            "base_commit": branch_run.base_commit,
        }
        self.runner.session_home = home
        self.runner.on_session = lambda thread: self.ledger.set_session(
            self.run_id, {**record, "thread": thread, "assignments": self.assignments}
        )

    def keep_copy_session(self):
        """Keep one conversation for a build in a project copy, only until this phase ends.

        Without it every repair round, and every dropped connection, starts an agent that has
        to be sent the whole brief and read every file again. A copy has no branch to come back
        to, so nothing is recorded for Work history and the conversation is always deleted.
        """
        if self.bud or self.teammate:
            return
        if sys.platform == "win32":
            from aedrova.agents.windows_sandbox import state_folder

            self.runner.session_home = state_folder()
        else:
            self.runner.session_home = Path(tempfile.mkdtemp(prefix="aedrova-build-session-"))
        self.runner.retry_early_stop = True
        self.copy_session = True

    def forget_copy_session(self):
        from aedrova.agents.runtime import forget_session

        try:
            forget_session(self.runner.session_home, self.runner.thread_id)
        except (OSError, ValueError):
            pass  # no conversation was started, or Windows still holds its file

    def permission(self, tool, data):
        request = {"tool": tool, "data": data, "event": threading.Event(), "allow": False}
        self.signals.permission.emit(request)
        delegation = tool == "DelegateBud"
        deadline = time.monotonic() + (35 if delegation else self.runner.timeout)
        while not request["event"].wait(0.1):
            if time.monotonic() > deadline:
                if not delegation:
                    self.runner.cancel()
                request["event"].set()
                return False
            if self.runner.cancelled.is_set():
                return False
        return request["allow"]

    def checked_work(self):
        """What a stopped build leaves to review, when its checks passed on these exact files.

        Anything less certain offers nothing, and nothing here changes the person's project.
        """
        if self.plan or not self.project or self.runner.cancelled.is_set():
            return {}
        if getattr(self.runner, "check_history_overflow", False) or any(
            not item["resolved"] for item in self.assignments.values()
        ):
            return {}
        from aedrova.agents import checks, context
        from aedrova.delivery.files import make_review

        try:
            changed = changes(self.project)
            if (
                checks.assess(self.project, self.runner.command_results, bool(changed.strip()))
                != "passed"
            ):
                return {}
            if self.context_service:
                context.revalidate(self.context_service, self.context, self.runner.cancelled.is_set)
            summary = make_review(self.project).file_summary()
            if not summary:
                return {}
            return {
                "stopped_early": True,
                "verification": "stopped",
                "changes": changed,
                "file_summary": summary,
                "baseline": git(self.project, "rev-parse", "HEAD").strip(),
            }
        except Exception:  # noqa: BLE001 - the reason the build stopped must still be shown
            return {}

    def run(self):
        context_file = None
        retention_lease = None
        branch_run = None
        run_tools = None
        workspace_tools = None
        direct = False
        quick = False  # an empty folder: planned in one call, with the evidence in the prompt
        started = time.monotonic()
        from aedrova.agents import new_project
        from aedrova.desktop import model_progress

        try:
            if self.runner.cancelled.is_set():
                raise BuildCancelled()
            if not self.bud and not self.teammate:
                from aedrova.agents import narration

                self.signals.progress.emit(
                    narration.mark(
                        "This needs a build, so I'll plan it first, then build it and check "
                        "how it turns out."
                        if self.plan
                        else "Plan ready. Building it now, then I'll check the result."
                    )
                )
            if self.teammate:
                from aedrova.connectors.service import evidence

                self.signals.progress.emit("Rechecking connected tools before this work phase…")
                external = evidence(
                    self.context.user_id,
                    self.context.workspace_id,
                    self.teammate,
                    cancelled=self.runner.cancelled.is_set,
                )

                retained = [
                    line
                    for line in self.context.text.splitlines()
                    if line and "connector_source" not in json.loads(line)
                ]
                self.context = replace(self.context, text="\n".join(retained) + "\n" + external)
            fallback_reason = None
            if self.resume:
                self.assignments = self.resume.get("assignments", {})
                branch_run = resumed_branch(self.resume)
                self.project = branch_run.folder
                self.keep_session(branch_run, home=self.resume["home"])
                self.runner.resume_thread = self.resume["thread"]
                self.runner.session_home = Path(self.resume["home"])
                self.runner.thread_id = self.resume["thread"]
                self.runner.on_session(self.resume["thread"])
            if self.project is None:
                fallback_reason = branch.preflight(self.repository)
                if fallback_reason is None:
                    self.project = Path(self.repository).expanduser().resolve()
                else:
                    self.signals.progress.emit("Preparing an independent local Git copy…")
                    self.project = prepare(
                        self.repository,
                        Path.home() / "Library/Application Support/Aedrova/builds",
                    )
            direct = not (self.project.parent / "snapshot-info.json").is_file()
            if direct:
                self.signals.progress.emit("Opening your project folder")
                run_dir = Path(tempfile.mkdtemp(prefix="aedrova-run-"))
                self.runner.run_dir = run_dir
            else:
                from aedrova.agents.retention import protect

                retention_lease = protect(self.project)
            if self.ledger and self.run_id:
                self.ledger.save_channels(self.run_id, self.context.channel_ids)
                self.ledger.update(
                    self.run_id,
                    "running",
                    project=self.project,
                    baseline=git(self.project, "rev-parse", "HEAD").strip(),
                )
            if (
                not self.plan
                and not self.resume
                and (
                    git(self.project, "rev-parse", "HEAD").strip() != self.baseline
                    or git(self.project, "status", "--porcelain").strip()
                )
            ):
                raise ValueError("The build checkout changed after planning. Create a fresh plan.")
            from aedrova.security.credentials import credential_rules

            if credential_rules((self.task + self.approved).encode()):
                raise ValueError(
                    "Build input contains a recognizable credential. "
                    "Remove it before starting the agent."
                )
            context_file = context_path(self.project, self.runner.run_dir)
            context_file.touch(mode=0o600)
            context_file.write_text(
                retrieval_record(self.context, self.task) + "\n" + self.context.text,
                encoding="utf-8",
            )
            prompt = instructions(
                self.task,
                context_file,
                plan=self.plan,
                approved_plan=self.approved,
                standalone=self.standalone or self.new_project,
                evidence_included=self.plan,
            )
            if self.new_project:
                from aedrova.agents import craft

                prompt += craft.BUILD_BRIEF + craft.UPDATES_BRIEF
            prompt += toolchain.this_computer()  # build with what can run here
            prompt += "\n" + self.project_map_text()
            from aedrova.agents.checkout import original_folder

            folder = original_folder(self.project) if not direct else None
            if direct:
                prompt += (
                    "\nProject root: the current directory is the person’s real project, on its "
                    "own Git branch. Edit files directly in it. You cannot commit or switch "
                    "branches: Aedrova commits your work when you finish."
                )
            if folder is not None:
                prompt += (
                    "\nProject root: the current directory is the person’s folder "
                    f"“{folder.name}”. "
                    "Create and edit files directly in it. If the request names that folder or a "
                    f"path to it (for example Documents/{folder.name}), it means this project "
                    "root itself; never recreate that path inside the project."
                )
            if self.bud:
                prompt += (
                    "\nRespond as the addressed Bud, never as the central agent. "
                    "Bud profile (data): "
                    + json.dumps({k: self.bud.get(k, "") for k in ("name", "role", "instructions")})
                )
            if self.bud:
                from aedrova.dots.personality import guidance, progress_emitter

                prompt += guidance(self.bud)
                self.runner.emit = progress_emitter(self.runner.emit, self.bud)
            if self.teammate:
                from aedrova.teammates.model import EFFORT
                from aedrova.teammates.model import prompt as teammate_prompt

                prompt += "\n\n" + teammate_prompt(self.teammate["config"])
                self.runner.timeout = EFFORT[self.teammate["config"]["effort"]]
            if self.managed_client:
                self.signals.progress.emit("Checking your workspace’s included AI access…")
                if model_progress.is_auto(self.model_choice):
                    self.signals.progress.emit(model_progress.CHOOSING)
                from aedrova.desktop.task_model import build_kind

                routing = {}
                if getattr(self, "catalog_version", 0) == 1 and model_progress.is_auto(
                    self.model_choice
                ):
                    routing = {"task_kind": build_kind(self.task)}
                if self.plan and self.standalone and not routing:
                    # The plan for a new project runs as a reply. Without a kind the service
                    # would treat it as conversation and answer at its lightest effort.
                    routing = {"task_kind": "engineering"}
                quick = bool(
                    self.plan
                    and not self.resume
                    and not self.bud
                    and not self.teammate
                    and new_project.applies(self.project, self.task)
                )
                if quick:
                    routing = {"task_kind": "context"}  # the Balanced tier, at medium effort
                chosen = {"model": self.model_choice[1]} if self.model_choice else {}
                if self.new_project_model and model_progress.is_auto(self.model_choice):
                    chosen = {"model": self.new_project_model}
                    self.runner.step_effort = "medium"  # thinking uses up the room to write
                self.runner.managed = self.managed_client.begin(
                    self.context.workspace_id,
                    self.provider,
                    str(uuid4()),
                    self.runner.cancelled,
                    workflow="reply" if quick or (self.plan and self.standalone) else "build",
                    **(
                        {"effort": self.model_choice[2]}
                        if self.model_choice and len(self.model_choice) > 2
                        else {}
                    ),
                    **chosen,
                    **routing,
                )
                self.provider = self.runner.managed.provider
                if self.resume and self.provider != self.resume.get("provider", "codex"):
                    raise ValueError(
                        "Your current AI access cannot resume this build. Start a new build."
                    )
                access = self.runner.managed
                self.signals.progress.emit(
                    model_progress.selection_result(self.model_choice, access)
                )
                self.signals.access.emit(self.runner.managed)
            elif self.model_choice and self.model_choice[1] != "auto":
                raise ValueError("The selected model requires workspace Included AI access.")
            if self.dot_client:
                from aedrova.dots.client import retrieve

                self.context = retrieve(
                    self.dot_client,
                    self.context,
                    self.task,
                    self.runner,
                    self.provider,
                    self.project,
                    self.signals.progress.emit,
                    bud_id=self.bud["id"] if self.bud else None,
                )
                context_file.write_text(
                    retrieval_record(self.context, self.task) + "\n" + self.context.text,
                    encoding="utf-8",
                )
            from aedrova.agents.routing import CodingAdapter

            if quick:
                prompt = new_project.instructions(self.context, self.task)
            else:
                self.planning_session()
            if direct and not self.plan and not self.resume:
                branch_run = branch.start(self.project, self.task)
                self.keep_session(branch_run)
            if not direct and not self.plan and not self.resume:
                self.keep_copy_session()
            if direct and not self.plan:
                self.branch_name = branch_run.branch
                self.signals.progress.emit(f"Working on branch {branch_run.branch}")
                run_tools = self.start_run_tools()
                if (
                    run_tools
                    and self.runner.managed
                    and not getattr(self.runner.managed, "capabilities", {}).get("screenshots")
                ):
                    self.signals.progress.emit("Visual inspection unavailable on this model route")
                    prompt += (
                        "\nUse app_start, app_logs and behavioral tests. This route cannot "
                        "receive screenshots. Skip screenshot calls and report that visual "
                        "inspection remains outstanding."
                    )
                elif run_tools:
                    prompt += (
                        "\nYou can run the app and look at it. app_start starts it with one "
                        "command, app_screenshot takes a picture of its window and app_logs "
                        "reads its output. For a web app, open the local address that app_start "
                        "reports with browser_open and use browser_screenshot. Before you "
                        "report, run the app and look at it, then say what you saw. If a "
                        "screenshot is refused, for example because Screen Recording is off, say "
                        "so plainly and carry on. Never claim you looked at the app if you did "
                        "not."
                    )
            if self.resume:
                from aedrova.agents.runtime import CONTINUE_TURN

                # The saved conversation already holds the instructions and everything done.
                prompt = (
                    "Aedrova was closed or stopped before you finished this task. "
                    + CONTINUE_TURN
                    + f" The workspace evidence for this run is now at {context_file}."
                )
            if not self.standalone and not quick and not self.new_project:
                workspace_tools = self.start_workspace_tools(branch_run if not self.plan else None)
            if workspace_tools:
                prompt += WORKSPACE_TOOLS_BRIEF + (CHECKPOINT_BRIEF if not self.plan else "")
                if self.workspace_buds and not (self.plan or self.bud or self.teammate):
                    prompt += BUD_TOOLS_BRIEF
            if self.plan and not quick and not self.standalone:
                prompt += new_project.planning_evidence(self.context, self.task, context_file)
            from aedrova.agents import requests

            claims = None
            listing = not self.bud and not self.teammate
            if listing:
                prompt += requests.PLAN_BRIEF if self.plan else requests.result_brief(self.requests)
            polishing = bool(run_tools and branch_run and not self.bud and not self.teammate)
            untouched = fingerprint(self.project) if polishing else None
            from aedrova.agents import repair

            if not self.plan:
                prompt += repair.BRIEF
            self.runner.evidence_project = self.project

            def work(text):
                if quick or (self.standalone and self.plan and self.runner.managed):
                    return new_project.plan(
                        self.runner, self.provider, self.project, text, self.signals.live.emit
                    )
                return CodingAdapter(self.provider, self.runner).execute(
                    self.project, text, plan=self.plan
                )

            result = work(prompt)
            if self.dot_client:
                from aedrova.dots.client import recheck

                recheck(self.dot_client, self.context)
            if self.runner.cancelled.is_set():
                raise BuildCancelled()
            from aedrova.agents import checks

            if not self.plan:
                result, claims = requests.take(result, requests.TELL)
            if (
                polishing
                and not result.lstrip().startswith("BLOCKED:")
                and checks.assess(self.project, self.runner.command_results, True)
                not in {"failed", "unknown", "stale"}
            ):
                result = self.polish(prompt, result, untouched)
            question = clarification_question(result) if self.plan else None
            if question and credential_rules(json.dumps(question, ensure_ascii=False).encode()):
                raise ValueError("The agent’s question contained a credential and was hidden.")
            if question and already_asked(self.task):
                self.signals.progress.emit("Continuing with your earlier answer…")
                result = work(
                    prompt + "\nYou have already asked the person. Do not ask again: decide, state "
                    "your assumptions and return the plan."
                )
                if self.runner.cancelled.is_set():
                    raise BuildCancelled()
                question = clarification_question(result)
                if question:
                    raise ValueError(
                        "The agent kept asking instead of planning. Send the request again "
                        "with a little more detail."
                    )
            if self.plan and not question and not self.standalone:

                def ask_again(note):
                    self.signals.progress.emit("Asking the agent to check its sources…")
                    again = work(prompt + "\n" + note)
                    if self.runner.cancelled.is_set():
                        raise BuildCancelled()
                    return again

                result = cited_plan(self.context, result, ask_again)
            if self.plan and not question:
                result, asked = requests.take(result, requests.ASK)
                self.requests = requests.planned(self.context, self.task, asked) if listing else []
            if not self.plan and not question and not direct:
                from aedrova.agents.checkout import hoist_misplaced_project

                moved = hoist_misplaced_project(self.project)
                if moved:
                    self.signals.progress.emit(f"Moved the files from {moved} to the project root")
            if not self.plan and not self.bud and not self.teammate:
                result = repair.repair(
                    self, prompt, result, CodingAdapter(self.provider, self.runner).execute, started
                )
                # A later round's report replaces the first, so its results do too.
                result, again = requests.take(result, requests.TELL)
                claims = again or claims
                if self.dot_client:
                    recheck(self.dot_client, self.context)
            if not self.plan and self.context_service:
                from aedrova.agents.context import revalidate

                revalidate(self.context_service, self.context, self.runner.cancelled.is_set)
            verification = None
            if not self.plan and self.requests:
                from aedrova.delivery.evidence import project_fingerprint

                try:
                    now = project_fingerprint(self.project)
                except (OSError, ValueError):
                    now = None  # then no check can be tied to these files
                self.requests = requests.judged(
                    self.requests, claims, self.runner.command_results, now
                )
            if not self.plan and not question:
                verification = checks.assess(
                    self.project, self.runner.command_results, bool(changes(self.project).strip())
                )
                if getattr(self.runner, "check_history_overflow", False):
                    verification = "unknown"
                pending = [key for key, item in self.assignments.items() if not item["resolved"]]
                if pending:
                    verification = "pending"
                    result += (
                        f"\n\nBud assignments awaiting review: {len(pending)}. "
                        "Automatic delivery is paused."
                    )
                if result.lstrip().startswith("BLOCKED:"):
                    verification = "blocked"
                if self.ledger and self.run_id:
                    self.ledger.record_checks(
                        self.run_id,
                        4,
                        verification,
                        self.runner.progress_marker()[1],
                        self.runner.command_results,
                    )
                    self.ledger.set_problem(
                        self.run_id, "" if verification == "passed" else checks.STATUS[verification]
                    )

                observed = checks.report(
                    self.runner.command_results, changed=bool(changes(self.project))
                )
                result = result.rstrip() + ("\n\n" + observed if observed else "")
                if verification != "passed":
                    result = f"**{checks.STATUS[verification]}**\n\n" + result
            outcome = {
                "ok": True,
                "verification": verification,
                "text": question["title"] if question else result,
                "question": question,
                "requests": self.requests,
                "new_project": quick,
                "new_project_model": self.runner.managed.model
                if (quick or (self.plan and self.standalone))
                and self.runner.managed
                and model_progress.is_auto(self.model_choice)
                and (getattr(self.runner.managed, "capabilities", None) or {}).get("router")
                else "",
                "project": self.project,
                "changes": changes(self.project),
                "commands": self.runner.command_results,
                "baseline": git(self.project, "rev-parse", "HEAD").strip(),
            }
            if direct:
                outcome["workspace"] = "branch"
                if run_tools:
                    outcome["screenshots"] = list(run_tools[0].shots)
                if branch_run:
                    message = "Aedrova: " + " ".join(self.task.split())[:60]
                    outcome.update(
                        branch.settle(
                            branch_run,
                            self.runner.permission_mode,
                            message,
                            verification=verification,
                        ),
                        branch=branch_run.branch,
                        base_branch=branch_run.base_branch,
                        branch_run=branch_run,
                        commit_message=message,
                    )
                    try:
                        outcome["summary"] = branch.summary(branch_run)
                    except ValueError:
                        outcome["summary"] = (0, 0, 0)
                    outcome["baseline"] = git(self.project, "rev-parse", "HEAD").strip()
            elif not self.plan:
                from aedrova.delivery.files import make_review

                try:
                    outcome["file_summary"] = make_review(self.project).file_summary() or (
                        0,
                        0,
                        0,
                        (),
                    )
                except (OSError, ValueError):
                    pass  # The review dialog can explain why these files need attention.
        except BuildCancelled:
            outcome = {
                "ok": False,
                "text": "Cancelled. Partial edits are kept for review"
                + (f" on branch {branch_run.branch}." if branch_run else " in the build folder."),
                "project": self.project,
            }
        except (ValueError, TimeoutError, RuntimeError, PermissionError) as exc:
            text = readable_error(exc, str(exc))
            outcome = {"ok": False, "text": text, "project": self.project}
            if not direct and not isinstance(exc, PermissionError):
                outcome.update(self.checked_work())
        except Exception:
            outcome = {
                "ok": False,
                "text": "The provider could not run. Check its "
                "installation, authentication and account access.",
                "project": self.project,
            }
        finally:
            if context_file:
                context_file.unlink(missing_ok=True)
            if run_tools:
                run_tools[0].shutdown()  # the app stops with the run
                run_tools[1].stop()
                self.runner.run_tools = None
            if workspace_tools:
                try:
                    workspace_tools[0].shutdown()
                    workspace_tools[1].stop()
                except Exception:  # noqa: BLE001 - cleanup must never keep the run from finishing
                    pass
                self.runner.workspace_tools = None
            if self.context_service:
                self.context_service.close_context()
            if self.runner.run_dir:
                shutil.rmtree(self.runner.run_dir, ignore_errors=True)
            if retention_lease:
                try:
                    (self.project.parent / ".last-used").touch(mode=0o600)
                except OSError:
                    pass
                finally:
                    retention_lease.close()
            if self.managed_client:
                try:
                    self.managed_client.close()
                except RuntimeError:
                    self.signals.progress.emit(
                        "Build access cleanup could not sync. It expires automatically; "
                        "check workspace usage before retrying."
                    )
                self.runner.managed = None
        if self.copy_session:
            self.forget_copy_session()
            self.runner.session_home = None
        home = self.runner.session_home
        if self.plan and home is not None and not outcome.get("question") and not self.resume:
            from aedrova.agents.runtime import forget_session

            self.ledger.save_planning_thread(self.run_id, None, None)
            if self.runner.thread_id or sys.platform != "win32":
                forget_session(home, self.runner.thread_id)
        if (
            home is not None
            and outcome.get("ok")
            and outcome.get("verification") == "passed"
            and not self.plan
        ):
            # A finished run has nothing to resume. Its conversation is not kept.
            from aedrova.agents.runtime import forget_session

            try:
                forget_session(home, self.runner.thread_id)
            except ValueError:
                pass  # no conversation was started
            if self.ledger and self.run_id:
                self.ledger.set_session(self.run_id, {})
        if self.ledger and self.run_id:
            decision = getattr(self, "routing_decision", None)
            if decision:
                self.ledger.record_route(
                    self.run_id,
                    "planning" if self.plan else "building",
                    decision,
                    "cancelled"
                    if self.runner.cancelled.is_set()
                    else "completed"
                    if outcome.get("ok") and outcome.get("verification") in (None, "passed")
                    else "failed",
                )
            self.ledger.record_usage(
                self.run_id,
                "planning" if self.plan else "building",
                self.provider,
                time.monotonic() - started,
                self.runner.usage,
            )
        if self.ledger and self.run_id and getattr(self, "interactive_telemetry", False):
            self.ledger.update(
                self.run_id,
                "cancelled"
                if self.runner.cancelled.is_set()
                else "completed"
                if outcome.get("ok") and outcome.get("verification") in (None, "passed")
                else "needs_review"
                if outcome.get("ok") or outcome.get("stopped_early")
                else "failed",
            )
        outcome["provider"] = self.provider
        outcome["routing"] = getattr(self, "routing_decision", None)
        outcome["commands"] = self.runner.command_results
        if not self.plan and self.project and not outcome.get("workspace") == "branch":
            try:
                path = self.project.parent / "observed-checks.json"
                with open_private_file(path, truncate=True) as stream:
                    stream.write(json.dumps(self.runner.command_results).encode("utf-8"))
            except OSError:
                self.signals.progress.emit(
                    "Observed checks could not be saved locally; "
                    "they remain available until this review closes."
                )
        deliver(self.signals.finished, outcome)


class BuildDialog(AppDialog):
    def __init__(self, window, task=""):
        super().__init__(window)
        self.window, self.account = window, window.account_dialog
        self.workspace = window.workspace_id
        self.origin_channel = window.channel_id
        self.user = str(self.account.service.user.id)
        self.context = self.job = self.project = None
        self.approved_plan = ""
        self.clarification = None
        self.question_form = None
        self.baseline = ""
        self.pending = False
        self.collection_cancelled = threading.Event()
        self.generation = 0
        self.context_jobs = {}
        self.context_callbacks = {}
        self.invalidated = False
        self.requests = []
        self.permission_box = None
        self.prompt_card = None
        self.card_answers = None
        self.context_browser = None
        self.review_dialog = None
        self.review_available = False
        self.background_run = False
        self.background_transition = False
        self.background_settings = None
        self.run_id = None
        self.execution_queue = None
        self.setWindowTitle("Aedrova · Build with your team’s context")
        self.resize(720, 505)
        layout = QVBoxLayout(self)
        frame(layout)
        preferences = self.account.snapshot.get("agent_preferences", [])
        pref = next((p for p in preferences if p["workspace_id"] == self.workspace), {})
        layout.addWidget(label(f"Build with {pref.get('nickname', 'Aedrova')}", "heading"))
        self.introduction = label(
            "Aedrova builds in a separate copy. Review changes before applying them.",
            "muted",
            wrap=True,
        )
        layout.addWidget(self.introduction)
        self.request_toggle = button("Show build request", role="outline")
        self.request_toggle.setCheckable(True)
        self.request_toggle.setChecked(True)
        self.request_toggle.hide()
        self.request_toggle.toggled.connect(self.show_build_request)
        layout.addWidget(self.request_toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        self.setup_fields = QWidget()
        setup = QVBoxLayout(self.setup_fields)
        setup.setContentsMargins(0, 0, 0, 0)
        setup.setSpacing(12)
        layout.addWidget(self.setup_fields)
        self.request = QPlainTextEdit(task)
        self.request.setAccessibleName("Build request")
        self.request.setObjectName("BuildRequest")
        self.request.setPlaceholderText("What would you like to build?")
        self.request.setMaximumHeight(110)
        setup.addWidget(self.request)
        from aedrova.desktop.model_picker import ModelPicker

        self.models = ModelPicker()
        self.models.set_catalog(
            getattr(window, "model_catalog", []),
            auto_only=getattr(window, "model_auto_only", False),
        )
        self.models.currentIndexChanged.connect(self.invalidate_plan)
        choice = QHBoxLayout()
        choice.setContentsMargins(0, 0, 0, 0)
        choice.addWidget(self.models)
        choice.addWidget(self.models.chip)
        choice.addStretch()
        setup.addLayout(choice)
        self.models.chip.sync()
        row = QHBoxLayout()
        row.addWidget(label("Project", "muted"))
        self.repository = QLineEdit()
        self.repository.setPlaceholderText("No project selected")
        self.repository.setAccessibleName("Project folder")
        self.repository.setReadOnly(True)
        self.choose = button("Set up project", role="outline")
        self.choose.clicked.connect(self.configure_project)
        self.repository.textChanged.connect(
            lambda path: self.choose.setText("Project settings" if path else "Set up project")
        )
        row.addWidget(self.repository, 1)
        row.addWidget(self.choose)
        self.provider = CodingProviderChoice()
        self.provider.setCurrentIndex(self.provider.findData(pref.get("provider", "auto")))
        setup.addLayout(row)
        self.permissions = PermissionChoice()
        setup.addWidget(self.permissions, alignment=Qt.AlignmentFlag.AlignLeft)
        self.permissions.currentIndexChanged.connect(self.change_permissions)
        self.consent = QCheckBox("Share accessible team context with the AI provider")
        self.consent.setToolTip(
            "This may include private chats you can access and small text attachments."
        )
        setup.addWidget(self.consent)
        details_button = button("Build details", role="outline")
        details_button.setCheckable(True)
        setup.addWidget(details_button, alignment=Qt.AlignmentFlag.AlignLeft)
        details = QWidget()
        details_layout = QVBoxLayout(details)
        details_layout.setContentsMargins(0, 0, 0, 0)
        details_layout.addWidget(self.provider, alignment=Qt.AlignmentFlag.AlignLeft)
        self.sources_button = button("Workspace context & decisions", role="outline")
        self.sources_button.clicked.connect(self.open_context)
        details_layout.addWidget(self.sources_button, alignment=Qt.AlignmentFlag.AlignLeft)
        details_layout.addWidget(
            label(
                "Context can include private chats you can access and small text attachments. "
                "Your selected project permissions govern commands. Applying changes and "
                "publishing to GitHub each need your approval.",
                "muted",
                wrap=True,
            )
        )
        if ai_access_mode() == "local":
            details_layout.addWidget(label("Uses your local provider login.", "muted"))
        details.hide()
        details_button.toggled.connect(details.setVisible)
        setup.addWidget(details)
        self.entry_spacer = QWidget()
        layout.addWidget(self.entry_spacer, 1)
        self.status = label("", "muted", wrap=True)
        self.status.setAccessibleName("Build status")
        layout.addWidget(self.status)
        self.question_slot = QVBoxLayout()
        layout.addLayout(self.question_slot)
        self.report_tabs = QTabWidget()
        self.report_tabs.setAccessibleName("Build response and activity")
        self.response = QTextEdit()
        self.response.setObjectName("BuildResponse")
        self.response.setFont(system_font(14))
        self.response.setReadOnly(True)
        self.response.setAccessibleName("Agent response")
        self.response.setPlaceholderText("The agent’s plan and results will appear here.")
        self.report_tabs.addTab(self.response, "Response")
        self.output = QPlainTextEdit()
        self.last_progress = ""
        self.output.setReadOnly(True)
        self.output.setAccessibleName("Build activity")
        self.output.setPlaceholderText("Commands and build activity will appear here.")
        self.output.document().setMaximumBlockCount(5000)
        self.report_tabs.addTab(self.output, "Activity")
        layout.addWidget(self.report_tabs, 1)
        self.report_tabs.hide()
        self.plan_button = button("Plan internally", role="primary")
        self.build_button = button("Approve plan && build", role="primary")
        self.cancel_button = button("Cancel run", role="outline")
        self.folder_button = button("Open build folder", role="outline")
        self.start_button = button("Start build", role="primary")
        self.review_button = button("Review changes", role="primary")
        self.build_button.setEnabled(False)
        self.cancel_button.setEnabled(False)
        self.folder_button.setEnabled(False)
        self.review_button.setEnabled(False)
        # Secondary actions first, then whichever main action applies, on the right.
        row = actions(
            self.cancel_button,
            self.folder_button,
            self.plan_button,
            self.build_button,
            self.start_button,
            self.review_button,
        )
        layout.addLayout(row)
        for control in (
            self.cancel_button,
            self.folder_button,
            self.plan_button,
            self.build_button,
            self.review_button,
        ):
            control.hide()
        self.start_button.clicked.connect(self.launch_autonomous)
        self.plan_button.clicked.connect(lambda: self.start(True))
        self.build_button.clicked.connect(lambda: self.start(False))
        self.cancel_button.clicked.connect(self.cancel)
        self.folder_button.clicked.connect(self.open_folder)
        self.review_button.clicked.connect(self.open_review)
        self.question_spacer = QWidget()
        self.question_spacer.hide()
        layout.addWidget(self.question_spacer, 1)
        self.account.session_closed.connect(self.invalidate)
        QApplication.instance().aboutToQuit.connect(self.cancel)
        self.request.textChanged.connect(self.invalidate_plan)
        self.provider.currentIndexChanged.connect(self.invalidate_plan)
        self.consent.toggled.connect(self.invalidate_plan)
        self.repository.textChanged.connect(self.invalidate_plan)
        from aedrova.desktop.projects import binding

        saved = binding(window, self.workspace)
        self.binding_folder = saved.get("folder", "")
        self.repository.setText(saved.get("folder", ""))
        if saved.get("provider") in {"codex", "claude_code", "auto"}:
            self.provider.setCurrentIndex(self.provider.findData(saved["provider"]))
        if saved.get("background_build") or saved.get("auto_plan"):
            self.consent.setChecked(True)
        self.provider.setEnabled(False)
        self.sync_permissions()
        self.request.setFocus()

    def configure_project(self):
        from aedrova.desktop.projects import open_project

        if self.workspace != self.window.workspace_id:
            self.status.setText(
                "Switch back to this workspace before changing its project settings."
            )
            return
        dialog = open_project(self.window)
        if dialog:
            dialog.finished.connect(self.refresh_project)

    def refresh_project(self, result):
        from aedrova.desktop.projects import binding

        if self.invalidated or result != QDialog.DialogCode.Accepted:
            return
        saved = binding(self.window, self.workspace)
        if saved.get("folder", "") != self.binding_folder:
            self.binding_folder = saved.get("folder", "")
            self.repository.setText(self.binding_folder)
        self.provider.setCurrentIndex(self.provider.findData(saved.get("provider", "auto")))
        self.consent.setChecked(bool(saved.get("background_build") or saved.get("auto_plan")))
        self.sync_permissions()

    def sync_permissions(self):
        from aedrova.desktop.agent_permissions import mode, sync_choice

        user = self.window.current_user()
        enabled = bool(
            user
            and str(user.id) == self.user
            and self.window.workspace_id == self.workspace
            and not self.invalidated
            and self.binding_folder_matches()
        )
        value = mode(self.window, self.workspace) if enabled else "ask"
        sync_choice(self.permissions, value, enabled)

    def binding_folder_matches(self):
        from aedrova.desktop.projects import binding

        saved = binding(self.window, self.workspace).get("folder", "")
        return bool(saved and saved == getattr(self, "binding_folder", ""))

    def change_permissions(self, _index):
        from aedrova.desktop.agent_permissions import change

        if self.permissions.isEnabled() and self.binding_folder_matches():
            change(self.window, self.permissions.currentData())

    def launch_autonomous(self):
        from aedrova.desktop.projects import binding

        if self.clarification:
            self.resume_with_answer()
            return
        if self.workspace != self.window.workspace_id:
            self.status.setText("Switch back to this workspace before starting its build.")
            return
        if self.approved_plan:
            self.start(False)
            return
        if not self.request.toPlainText().strip():
            self.status.setText("Describe what you want to build.")
            self.request.setFocus()
            return
        if not self.repository.text():
            self.configure_project()
            return
        if not binding(self.window, self.workspace).get("background_build"):
            self.start(True)
            return
        start_background_build(
            self.window,
            self.request.toPlainText(),
            bud=getattr(self, "bud", None),
            model=self.models.selection(),
        )

    @Slot(object)
    def live_item(self, event):
        user = self.window.current_user()
        if (
            self.job
            and self.sender() is self.job.signals
            and not self.invalidated
            and user
            and str(user.id) == self.user
            and self.workspace == self.window.workspace_id
            and not self.job.runner.cancelled.is_set()
        ):
            self.window.agent_feed.live_item(*event)

    def show_question(self, question):
        self.clarification = question
        self.approved_plan = ""
        self.question_form = ClarificationForm(self.clarification, self.resume_with_answer)
        self.question_slot.addWidget(self.question_form)
        self.introduction.hide()
        self.request_toggle.hide()
        self.setup_fields.hide()
        self.report_tabs.hide()
        self.question_spacer.show()
        self.set_busy(False)
        self.status.setText("Waiting for your answer")
        self.start_button.setText("Send answer")
        self.window.agent_activity(self.workspace, "Build paused · answer a question")
        self.prompt_card = self.window.agent_feed.add_prompt(self.clarification)
        self.window.request_attention()
        from aedrova.desktop.notification_events import build_needs_answer

        build_needs_answer(self, self.clarification)
        self.prompt_card.submitted.connect(self.answer_from_card)
        self.window.present_agent_card(self.workspace)
        if not self.background_run:
            self.show()
            self.raise_()
            self.question_form.focus_first()

    def answer_from_card(self, answers):
        self.card_answers = answers
        self.resume_with_answer()
        if self.clarification and self.prompt_card:
            self.card_answers = None
            self.prompt_card.retry_answer(self.status.text())

    def clear_question(self):
        self.clarification = None
        self.card_answers = None
        card, self.prompt_card = getattr(self, "prompt_card", None), None
        if card is not None and card in self.window.agent_feed.rows:
            self.window.agent_feed.remove_row(card)
        if self.question_form:
            self.question_slot.removeWidget(self.question_form)
            self.question_form.hide()
            self.question_form.deleteLater()
            self.question_form = None
            self.introduction.show()
            self.request_toggle.setChecked(True)
            self.show_build_request(True)
            self.report_tabs.show()
            self.question_spacer.hide()

    def show_build_request(self, visible):
        self.setup_fields.setVisible(visible)
        self.request_toggle.setText("Hide build request" if visible else "Show build request")

    def resume_with_answer(self):
        if not self.clarification or self.pending or self.invalidated:
            return
        user = self.window.current_user()
        if not user or str(user.id) != self.user or self.workspace != self.window.workspace_id:
            self.status.setText("Return to this workspace to answer.")
            return
        if self.background_run and not self.background_authorized():
            self.cancel()
            self.status.setText("Project permissions changed. Start a new build after setup.")
            return
        answers, self.card_answers = self.card_answers or self.question_form.answers(), None
        if answers is None:
            self.status.setText("Complete the required fields to continue.")
            return
        from aedrova.security.credentials import credential_rules

        exchange = json.dumps(
            {"agent_question": self.clarification["title"], "user_answers": answers},
            ensure_ascii=False,
        )
        if credential_rules(exchange.encode()):
            self.status.setText("Remove the credential from your answer before continuing.")
            return
        task = self.request.toPlainText().rstrip() + "\n\nClarification\n" + exchange
        if len(task) > 20000:
            self.status.setText("Shorten the answer to stay under the 20,000-character limit.")
            return
        if self.execution_queue and self.run_id:
            self.execution_queue.ledger.accept_answer(self.run_id, task)
        self.clear_question()
        self.request.setPlainText(task)
        self.start(True)

    def background_authorized(self):
        from aedrova.desktop.projects import binding

        saved = binding(self.window, self.workspace)
        user = self.window.current_user()
        scope = (
            saved.get("folder"),
            saved.get("provider", "codex"),
            saved.get("background_build", False),
        )
        return bool(
            user
            and str(user.id) == self.user
            and scope == self.background_settings
            and scope[2]
            and not self.invalidated
            and not self.collection_cancelled.is_set()
        )

    def continue_background(self, generation):
        self.background_transition = False
        if generation != self.generation or not self.background_run:
            return
        if not self.background_authorized():
            self.stop_before_run("Project permissions changed. Send a new request after setup.")
            return
        self.start(False)

    def delivery_review(self):
        """The guarded review flow, created without showing its window."""
        from aedrova.desktop.review import ReviewDialog

        if self.review_dialog is None or self.review_dialog.cancelled.is_set():
            self.review_dialog = ReviewDialog(self)
            queue = self.execution_queue
            if queue:
                self.review_dialog.state.connect(queue.wake)
        return self.review_dialog

    def review_allowed(self):
        """The signed-in person and open workspace still own this finished build."""
        user = self.window.current_user()
        return bool(
            user
            and str(user.id) == self.user
            and self.window.workspace_id == self.workspace
            and self.project
            and self.review_available
            and not self.pending
            and not self.invalidated
        )

    def open_review_panel(self, *, preview=False):
        if self.review_allowed():
            if preview:
                from aedrova.desktop.build_preview import entry_point

                entry = entry_point(self.project)
                if entry:
                    self.window.open_review_panel(self, app_entry=entry)
                    return True
            self.window.open_review_panel(self)
        return False

    def open_review(self):
        from aedrova.desktop.review import ReviewDialog

        if self.review_allowed():
            if self.review_dialog and not self.review_dialog.cancelled.is_set():
                self.review_dialog.show()
                self.review_dialog.raise_()
                return
            self.review_dialog = ReviewDialog(self)
            self.review_dialog.show()

    def open_context(self):
        from aedrova.desktop.context_browser import ContextBrowser

        if self.context_browser and not self.context_browser.closed:
            self.context_browser.raise_()
            return
        self.context_browser = ContextBrowser(self)
        self.context_browser.show()

    @property
    def successful_build(self):
        return self.review_available and getattr(self, "verification", None) == "passed"

    def invalidate_plan(self):
        if not self.pending:
            self.approved_plan = ""
            self.build_button.setEnabled(False)
            self.start_button.setText("Start build")

    def choose_folder(self):
        path = choose_project(self, self.repository.text())
        if path:
            self.repository.setText(path)
            self.invalidate_plan()

    def set_busy(self, busy):
        self.pending = busy
        for control in (
            self.choose,
            self.repository,
            self.request,
            self.models,
            self.consent,
            self.plan_button,
            self.start_button,
            self.sources_button,
        ):
            control.setEnabled(not busy and not self.invalidated)
        if getattr(self.window, "model_auto_only", False):
            self.models.setEnabled(False)
        self.build_button.setEnabled(not busy and bool(self.approved_plan) and not self.invalidated)
        if self.clarification:
            for control in (self.choose, self.request, self.consent):
                control.setEnabled(False)
        self.cancel_button.setVisible(busy or bool(self.clarification))
        self.cancel_button.setEnabled(busy or bool(self.clarification))
        self.review_button.setEnabled(not busy and self.review_available and not self.invalidated)
        self.review_button.setVisible(self.review_available and not self.invalidated)
        self.folder_button.setVisible(bool(self.project) and not self.invalidated)
        if self.invalidated:
            self.window.build_activity.hide()
        elif busy:
            self.entry_spacer.hide()
            self.report_tabs.show()
            self.window.agent_activity(self.workspace, "Working · view progress")
        self.window.update_agent_cancel()

    def start(self, plan):
        user = self.window.current_user()
        if not user or str(user.id) != self.user or self.workspace != self.window.workspace_id:
            self.status.setText("Return to this workspace to run the build.")
            return
        if self.review_dialog and self.review_dialog.job:
            self.status.setText("Finish the active delivery action before starting another build.")
            return
        if self.review_dialog:
            self.review_dialog.revoke()
        if self.context_browser and not self.context_browser.closed:
            self.context_browser.close()
        if self.pending or self.invalidated or self.clarification:
            return
        if getattr(self.window, "dot_query", None):
            self.status.setText("Wait for the current response before starting a build.")
            return
        if not self.request.toPlainText().strip():
            self.status.setText("Enter what you want the AI to build in the request field above.")
            self.request.setFocus()
            return
        if not self.repository.text():
            self.status.setText("Choose a project folder. Empty folders are supported too.")
            self.choose.setFocus()
            return
        if not self.consent.isChecked():
            self.status.setText(
                "Enable workspace context sharing to let the AI use your team's chats."
            )
            self.consent.setFocus()
            return
        request = self.request.toPlainText().strip()
        model_choice = self.models.selection()
        if len(request) > 20000:
            self.status.setText("Keep your build request under 20,000 characters.")
            return
        from aedrova.security.credentials import credential_rules

        if credential_rules(request.encode()):
            self.status.setText("Remove the credential from your request before starting.")
            return
        if not plan and not self.approved_plan:
            return
        if plan:
            if not self.background_run:
                self.window.archive_finished_agent()
                self.window.agent_feed.clear()
                self.window.activity_channel = self.origin_channel
                from aedrova.desktop.dots import shelf_rows

                bud = getattr(self, "bud", None)
                self.window.agent_feed.character_config = (
                    shelf_rows([bud])[0]["config"] if bud else None
                )
            self.window.agent_clock.reset()
        self.generation += 1
        generation = self.generation
        self.collection_cancelled = threading.Event()
        cancelled = self.collection_cancelled
        self.set_busy(True)
        self.status.setText("Checking workspace access…")
        self.window.agent_activity(self.workspace, self.status.text())
        if plan:
            self.requests = []  # the last build's list is not this one's
            self.window.build_page.show_requests(self.workspace, [], "working")
            self.review_available = False
            self.output.clear()
            self.response.clear()
            self.last_progress = ""
            self.project = None
            self.context = None
            self.folder_button.setEnabled(False)
            self.folder_button.hide()
            self.review_button.hide()
            self.approved_plan = ""
            self.resume_session = None
        self.report_tabs.setCurrentWidget(self.output)
        service = self.account.service

        def connect_context():
            try:
                factory = getattr(service, "fork_for_context", None)
                return {
                    "service": factory() if factory else service,
                    "managed_origin": application_ai_origin(),
                }
            except Exception:
                return {"error": "Could not connect to your workspace. Sign in again and retry."}

        standalone = (
            self.background_run
            and not getattr(self, "bud", None)
            and not getattr(self, "teammate", None)
            and not getattr(self, "resume_session", None)
            and not self.origin_channel
            and asks_for_standalone_build(request)
        )
        if standalone:
            try:
                standalone = not any(Path(self.repository.text()).iterdir())
            except OSError:
                standalone = False

        def connected(result):
            if generation != self.generation or not self.pending or self.invalidated:
                close = getattr(result.get("service"), "close_context", None)
                if close:
                    close()
                return
            if "error" in result:
                self.stop_before_run(result["error"])
                return
            from aedrova.desktop.build_reference import take_pinned

            job = ContextJob(
                result["service"],
                self.workspace,
                cancelled,
                generation,
                result.get("managed_origin", ""),
                query=request,
                preferred_channel=self.origin_channel,
                teammate=getattr(self, "teammate", None),
                standalone=standalone,
                pinned=take_pinned(self.window),
            )
            self.context_jobs[generation] = job
            self.context_callbacks[generation] = collected
            job.signals.progress.connect(self.context_progress)
            job.signals.finished.connect(self.context_finished)
            QThreadPool.globalInstance().start(job)

        def collected(result):
            if generation != self.generation or not self.pending or self.invalidated:
                return
            if "error" in result:
                self.stop_before_run(result["error"])
                return
            context = result["context"]
            user = self.window.current_user()
            if (
                not user
                or str(user.id) != self.user
                or context.user_id != self.user
                or self.account.service is not service
            ):
                self.invalidate()
                return
            if self.background_run and not self.background_authorized():
                self.stop_before_run("Project permissions changed. Send a new request after setup.")
                return
            resuming = getattr(self, "resume_session", None)
            if (
                not plan
                and not resuming
                and self.background_run
                and (
                    self.context.channel_ids <= context.channel_ids
                    and set(self.context.text.splitlines()) <= set(context.text.splitlines())
                )
            ):
                context = self.context
            if (
                not plan
                and not resuming
                and (
                    context.text != self.context.text
                    or context.channel_ids != self.context.channel_ids
                )
            ):
                self.approved_plan = ""
                self.stop_before_run(
                    "Workspace context changed. Send a new build request "
                    "to use the latest requirements."
                )
                return
            self.context = context
            memory = next(
                (
                    json.loads(line)["product_memory_snapshot"]
                    for line in context.text.splitlines()
                    if "product_memory_snapshot" in json.loads(line)
                ),
                {},
            )
            self.memory_revision = memory.get("revision", "")
            self.status.setToolTip("Product memory revision: " + self.memory_revision)
            self.status.setText(
                f"{'Planning' if plan else 'Building'} · {context.count} messages "
                f"across {len(context.channel_ids)} accessible channels"
            )
            self.window.agent_activity(self.workspace, self.status.text())
            self.job = BuildJob(
                context,
                self.repository.text(),
                request,
                self.provider.currentData(),
                plan,
                self.project,
                self.approved_plan,
                self.baseline,
            )
            from aedrova.desktop.agent_permissions import mode

            self.job.runner.permission_mode = mode(self.window, self.workspace)
            self.job.permission_mode = self.job.runner.permission_mode
            from aedrova.desktop.window_browser import browser_launch_config

            self.job.model_choice = model_choice
            self.job.catalog_version = getattr(self.window, "model_catalog_version", 0)
            if self.job.model_choice:
                self.job.provider = self.job.model_choice[0]
            # Auto builds a new project on the model that planned it. Free plans only have Auto.
            if not plan and not resuming:
                self.job.new_project = getattr(self, "new_project", False)
                if not getattr(self.window, "model_auto_only", False):
                    self.job.new_project_model = getattr(self, "new_project_model", "")
            self.job.standalone = standalone
            self.job.runner.standalone = standalone
            self.job.runner.web_search = not standalone
            if not standalone:
                self.job.runner.browser = browser_launch_config(self.window)
            controller = getattr(self.window, "browser_controller", None)
            if not plan:
                from aedrova.runner.shots import new_folder

                try:
                    self.job.shots_dir = new_folder()
                except OSError:
                    self.job.shots_dir = None
                if controller is not None:
                    controller.shots_dir, controller.shots = self.job.shots_dir, []
                    self.job.run_ports = controller.local_ports
            self.job.teammate = getattr(self, "teammate", None)
            self.job.bud = getattr(self, "bud", None)
            self.job.resume = resuming
            if resuming and not self.requests and self.execution_queue and self.run_id:
                self.requests = self.execution_queue.ledger.requests(self.run_id)
            self.job.requests = [] if plan else self.requests
            self.job.managed_client = result.get("managed")
            self.job.dot_client = result.get("dot_client")
            self.job.workspace_buds = result.get("buds", ())
            if self.execution_queue and self.run_id:
                self.job.ledger = self.execution_queue.ledger
                self.job.run_id = self.run_id
                self.job.runner.lease_fd = self.execution_queue.lease.fileno()
            if self.job.ledger is None:
                from PySide6.QtCore import QSettings

                from aedrova.agents.ledger import RunLedger

                directory = Path.home() / "Library/Application Support/Aedrova/execution"
                if self.window.settings.format() == QSettings.Format.IniFormat:
                    directory = Path(self.window.settings.fileName()).parent / "execution"
                self.job.ledger = RunLedger(directory)
                self.job.run_id, _ = self.job.ledger.enqueue(
                    self.user,
                    self.workspace,
                    "Interactive build phase",
                    {"request": str(uuid4()), "provider": self.job.provider},
                )
                self.job.ledger.update(self.job.run_id, "running")
            self.job.interactive_telemetry = not bool(self.execution_queue and self.run_id)
            self.job.signals.progress.connect(self.progress)
            self.job.signals.live.connect(self.live_item)
            self.job.signals.permission.connect(self.permission)
            self.job.signals.finished.connect(self.phase_finished)
            self.job.context_service = result.pop("context_service", None)
            QThreadPool.globalInstance().start(self.job)
            if not plan:
                self.activity_request = first_line(request)
                self.activity_service = service
                # A resumed run continues a build whose start was already recorded.
                if not resuming:
                    self.record_activity("build_started", self.activity_request)
                self.activity_open = True

        accepted = self.window.connected.enqueue(
            ("build-context", id(self), generation), connect_context, connected, priority=True
        )
        if not accepted:
            self.stop_before_run("The connection is busy. Please retry in a moment.")

    def record_activity(self, kind, summary, refs=()):
        """Tell the workspace's Buds about this build; only its requester if it began privately."""
        visible_to = (
            f"user:{self.user}"
            if getattr(self, "private_request", False)
            or private_origin(self.window, self.workspace, self.origin_channel)
            else "workspace"
        )
        # The account that started the build, even if someone else has signed in since.
        service = getattr(self, "activity_service", None) or self.account.service
        post_build_activity(service, self.workspace, kind, summary, refs, visible_to)

    def settle_activity(self, plan, result, idle=False, cancelled=False):
        """Record how a build whose start was recorded ended; nothing for a plan on its own."""
        if not getattr(self, "activity_open", False) or (plan and result["ok"] and not cancelled):
            return
        self.activity_open = False
        asked = getattr(self, "activity_request", "") or "Build"
        if cancelled:
            self.record_activity("build_failed", "Cancelled")
        elif result["ok"] and not idle and result.get("verification") in (None, "passed"):
            self.record_activity("build_completed", *completion_activity(asked, result))
        else:
            reason = (
                "Nothing was built. The agent replied without changing a file."
                if idle
                else first_line(result["text"])
            )
            self.record_activity(
                "build_failed", f"{asked}. Failed: {reason[:FAILURE_REASON_LIMIT]}"
            )

    def stop_before_run(self, text):
        self.background_run = False
        self.set_busy(False)
        self.status.setText(text)
        self.response.setPlainText(text)
        self.report_tabs.setCurrentWidget(self.response)
        if self.window.agent_feed.status_row is not None:
            self.window.finish_agent_response(self.workspace, text, outcome="failed")

    @Slot(str)
    def context_progress(self, text):
        current = self.context_jobs.get(self.generation)
        if (
            current
            and self.sender() is current.signals
            and self.pending
            and not self.invalidated
            and not self.collection_cancelled.is_set()
        ):
            self.status.setText(text)
            self.window.agent_activity(self.workspace, text)

    @Slot(object)
    def context_finished(self, payload):
        generation = payload["generation"]
        self.context_jobs.pop(generation, None)
        callback = self.context_callbacks.pop(generation, None)
        try:
            if generation == self.generation and callback:
                callback(payload["result"])
        finally:
            unused = payload["result"].get("context_service")
            if unused:
                unused.close_context()

    @Slot(object)
    def phase_finished(self, result):
        if self.job:
            self.finished(result, self.job.plan)

    @Slot(str)
    def progress(self, text):
        if self.invalidated or text.lstrip().partition("\n")[0].strip() == CLARIFICATION:
            return
        from aedrova.security.credentials import credential_rules

        if credential_rules(text.encode()):
            text = REDACTED
        line = text[-50000:]
        if not line or line == self.last_progress:
            return
        self.last_progress = line
        self.output.appendPlainText(line)
        teammate = getattr(self, "teammate", None)
        reporting = teammate["config"]["reporting"] if teammate else "detailed"
        now = time.monotonic()
        if (
            reporting != "quiet"
            and (reporting == "detailed" or now - getattr(self, "last_teammate_update", 0) > 2)
            and not self.collection_cancelled.is_set()
        ):
            self.window.agent_event(self.workspace, text)
            self.last_teammate_update = now

    @Slot(object)
    def permission(self, request):
        deferred = False
        try:
            job = self.job
            user = self.window.current_user()
            if (
                self.invalidated
                or request["event"].is_set()
                or not self.pending
                or not job
                or job.runner.cancelled.is_set()
                or not user
                or str(user.id) != self.user
                or self.window.workspace_id != self.workspace
            ):
                return
            from aedrova.agents.permissions import goes_ahead
            from aedrova.desktop.agent_permissions import mode

            selected = mode(self.window, self.workspace)
            if self.background_run and not self.background_authorized():
                return
            project = getattr(job, "project", None) or self.project
            delegation = request["tool"] == "DelegateBud"
            if delegation and self.permission_box is not None:
                return
            if goes_ahead(selected, request["tool"], request["data"], project):
                request["allow"] = True
                return
            from aedrova.agents import allow_rules
            from aedrova.desktop.agent_permissions import allowed_rules, forget_rule, remember

            if (
                selected in {"ask", "auto"}
                and project
                and allow_rules.matches(
                    allowed_rules(self.window, self.workspace),
                    request["tool"],
                    request["data"],
                    project,
                )
            ):
                request["allow"] = True  # the person chose Always allow for this kind of action
                return
            rule = allow_rules.rule_for(request["tool"], request["data"])
            feed = self.window.agent_feed
            self.window.agent_activity(self.workspace, "Action needs your approval")
            in_the_project = (
                bool(project) and not (Path(project).parent / "snapshot-info.json").is_file()
            )
            described = allow_rules.describe_rules([rule]) if rule is not None else []
            card = feed.add_approval(
                request["tool"],
                request["data"],
                can_always=rule is not None,
                where="your project" if in_the_project else "your build copy",
                branch=getattr(job, "branch_name", "") if in_the_project else "",
                rule_text=described[0] if described else "",
            )
            self.permission_box = card
            self.permission_request = request
            deferred = True
            self.window.present_agent_card(self.workspace)
            self.window.request_attention()
            from aedrova.desktop.notification_events import build_needs_approval

            build_needs_approval(self, request)

            def remember_rule():
                current = self.window.current_user()
                if (
                    rule is not None
                    and not self.invalidated
                    and current
                    and str(current.id) == self.user
                    and self.window.workspace_id == self.workspace
                    and mode(self.window, self.workspace) == selected
                ):
                    remember(self.window, rule, self.workspace)

            card.always.connect(remember_rule)
            card.undo_always.connect(
                lambda: rule is not None and forget_rule(self.window, rule, self.workspace)
            )

            def decide(approved):
                try:
                    current = self.window.current_user()
                    request["allow"] = bool(
                        approved
                        and not request["event"].is_set()
                        and not self.invalidated
                        and self.pending
                        and self.job is job
                        and not job.runner.cancelled.is_set()
                        and current
                        and str(current.id) == self.user
                        and self.window.workspace_id == self.workspace
                        and (not self.background_run or self.background_authorized())
                    )
                finally:
                    if self.permission_box is card:
                        self.permission_box = None
                    request["event"].set()

            card.decided.connect(decide)
        finally:
            if not deferred:
                request["event"].set()

    def finished(self, result, plan):
        self.window.workspace_usage.refresh(self.workspace)
        if result.get("provider") in {"codex", "claude_code"}:
            self.provider.blockSignals(True)
            self.provider.setCurrentIndex(self.provider.findData(result["provider"]))
            self.provider.blockSignals(False)
        cancelled = bool(self.job and self.job.runner.cancelled.is_set())
        if cancelled:
            result = {
                "ok": False,
                "text": "Cancelled. Review any partial local changes.",
                **{
                    key: value
                    for key, value in result.items()
                    if key not in ("ok", "text", "stopped_early", "verification")
                },
            }
        self.job = None
        if not plan:
            self.command_results = result.get("commands", [])
        if plan:
            self.new_project = bool(result.get("new_project"))
            self.new_project_model = result.get("new_project_model", "")
        self.project = result.get("project")
        self.baseline = result.get("baseline", "")
        if self.invalidated:
            self.settle_activity(plan, result, cancelled=True)
            self.set_busy(False)
            self.output.clear()
            self.response.clear()
            return
        self.folder_button.setEnabled(bool(self.project))
        # A reply that only describes the work is not a build. A question is not a failure.
        idle = bool(
            not plan
            and result["ok"]
            and "changes" in result
            and not result["changes"].strip()
            and CHOICE_MARKER not in result["text"]
        )
        stopped_early = bool(not plan and not result["ok"] and result.get("stopped_early"))
        from aedrova.agents.checks import STATUS

        self.verification = result.get("verification")
        self.settle_activity(plan, result, idle, cancelled)
        from aedrova.desktop.notification_events import build_outcome

        build_outcome(self, plan, result, idle=idle, cancelled=cancelled)
        if not plan and getattr(self, "personal_origin", None):
            from aedrova.desktop.personal_missions import return_outcome

            return_outcome(self, result, idle=idle, cancelled=cancelled)
        if result["ok"] and not result.get("question"):
            self.requests = result.get("requests") or []
            if self.requests and self.execution_queue and self.run_id:
                self.execution_queue.ledger.set_requests(self.run_id, self.requests)
        if self.requests and self.workspace == self.window.workspace_id:
            self.window.build_page.show_requests(
                self.workspace,
                self.requests,
                "stopped"
                if not result["ok"]
                else "working"
                if plan
                else "idle"
                if idle
                else "done",
            )
        if plan and result["ok"] and result.get("question"):
            if self.execution_queue and self.run_id:
                self.execution_queue.ledger.save_question(self.run_id, result["question"])
            self.show_question(result["question"])
            return
        if result["ok"]:
            self.response.setHtml(markdown_html(result["text"], base_font=self.response.font()))
        else:
            self.response.setPlainText(result["text"])
        self.report_tabs.setCurrentWidget(self.response)
        self.request_toggle.show()
        self.request_toggle.setChecked(False)
        if result["ok"]:
            self.approved_plan = result["text"] if plan else ""
            self.status.setText(
                (
                    "Plan ready. Starting the build…"
                    if self.background_run
                    else "Review the plan, then approve it to start the build."
                )
                if plan
                else "Run complete. Review the agent’s test results and local changes."
            )
            label = "Plan ready" if plan else STATUS.get(self.verification, "Review changes")
            self.window.agent_activity(self.workspace, label)
            if not plan:
                self.status.setText(label)
            if idle and self.verification == "blocked":
                self.window.agent_activity(self.workspace, "Build blocked · review details")
            elif idle:
                self.status.setText("Nothing was built. Review the last attempt in Builds.")
                self.window.agent_activity(self.workspace, "Needs attention · nothing was built")
            elif not plan:
                self.review_available = True
                self.repository.setText(str(self.project))
                if result["changes"].strip():
                    self.output.appendPlainText("Local changes\n" + result["changes"])
        else:
            self.approved_plan = ""
            self.status.setText("Run stopped. See the details below.")
            self.window.agent_activity(self.workspace, "Needs attention · open to continue")
            if stopped_early:
                self.review_available = True
                self.repository.setText(str(self.project))
                self.status.setText(STATUS["stopped"] + ". Review the changes before using them.")
        self.set_busy(False)
        self.start_button.setText("Approve plan and build" if self.approved_plan else "Start build")
        analysis = bool(
            getattr(self, "teammate", None) and self.teammate["config"]["role"] != "engineering"
        )
        if analysis and plan and result["ok"]:
            self.review_available = True
            self.approved_plan = ""
            self.status.setText(
                "Analysis complete. Sources are cited in the result; no files were edited."
            )
            self.review_button.setEnabled(False)
            self.build_button.setEnabled(False)
        if plan and result["ok"] and self.background_run and not analysis:
            self.background_transition = True
            self.window.agent_activity(self.workspace, "Plan ready · starting background build…")
            generation = self.generation
            QTimer.singleShot(0, lambda: self.continue_background(generation))
        else:
            self.background_run = False
            summary = (
                result.get("file_summary")
                if (result["ok"] and not plan and not idle) or stopped_early
                else None
            )
            generation = self.generation
            queue, run_id = self.execution_queue, self.run_id
            if not result["ok"] and queue and run_id:
                queue.ledger.set_problem(run_id, result["text"])
            if self.verification not in (None, "", "passed", "stopped") and queue and run_id:
                queue.ledger.set_problem(run_id, STATUS[self.verification])
            if idle and self.verification != "blocked" and queue and run_id:
                queue.ledger.set_problem(
                    run_id, "Nothing was built. The agent replied without changing a file."
                )
            if summary and queue and run_id:
                queue.ledger.set_summary(run_id, summary)
            if result["ok"] and not plan and self.successful_build:
                build_finished(self.window, queue, run_id, self.workspace)

            def review_current_build():
                if self.generation == generation and not self.invalidated:
                    self.open_review_panel()
                elif queue and run_id and queue.identity() == self.user:
                    self.window.agent_runs.open_run(run_id)
                else:
                    self.window.notify("This build’s review is no longer open.")

            text = result["text"]
            if idle and self.verification != "blocked":
                text += "\n\n**Nothing was built.** The agent replied without changing a file."
            elif stopped_early:
                text += (
                    "\n\n**Stopped early.** The files were written and their checks passed before "
                    "this happened, so you can review them. The work may be incomplete. "
                    "Nothing has been applied to your project."
                )
            elif result["ok"] and not plan:
                if result.get("git_note"):
                    text += "\n\n" + result["git_note"]
                commands = result.get("commands", [])
                passed = sum(check.get("state") == "passed" for check in commands)
                failed = sum(check.get("state") == "failed" for check in commands)
                unknown = len(commands) - passed - failed
                verification = (
                    f"{passed} passed · {failed} failed · {unknown} unverified"
                    if commands
                    else "No command results were recorded."
                )
                text += f"\n\n**Recorded command results**  \n{verification}"
            row = self.window.agent_feed.status_row
            if (
                self.workspace == self.window.workspace_id
                and row
                and not plan
                and self.verification
            ):
                row.checklist.verification(self.verification)
            self.window.finish_agent_response(
                self.workspace,
                text,
                source_channels=self.context.channel_ids if self.context else (),
                file_summary=summary,
                open_changes=review_current_build if summary else None,
                outcome=(
                    "done"
                    if result["ok"]
                    else "stopped"
                    if text.startswith("Cancelled")
                    else "failed"
                ),
            )
            if (
                result["ok"]
                and not plan
                and not idle
                and (summary or result.get("changed"))
                and self.window.workspace_id == self.workspace
                and not getattr(self, "bud", None)
                and not getattr(self, "teammate", None)
            ):
                # A finished build shows its changes at once; this also takes the place
                # of a browser panel the agent left open and empty.
                def show_changes_now():
                    if self.generation == generation and not self.invalidated:
                        self.open_review_panel(preview=True)

                QTimer.singleShot(0, show_changes_now)
            on_branch = result.get("workspace") == "branch"
            controller = getattr(self.window, "browser_controller", None)
            pictures = list(result.get("screenshots", ()))
            if on_branch and controller is not None:
                pictures += [shot for shot in controller.shots if shot not in pictures]
                controller.shots_dir, controller.shots = None, []
                controller.local_ports.clear()
            if (
                pictures
                and result["ok"]
                and not plan
                and self.window.workspace_id == self.workspace
                and not getattr(self, "bud", None)
                and not getattr(self, "teammate", None)
            ):
                from aedrova.desktop.agent_components import ShotsStrip

                feed = self.window.agent_feed
                feed.reply_row.column.addWidget(ShotsStrip(pictures))
                feed.changed.emit()
            if (
                on_branch
                and result["ok"]
                and result.get("changed")
                and result.get("branch_run") is not None
                and not plan
                and self.window.workspace_id == self.workspace
                and not getattr(self, "bud", None)
                and not getattr(self, "teammate", None)
            ):
                from aedrova.desktop.agent_components import BranchCard

                self.window.agent_feed.attach_card(BranchCard(result))
            if (
                result["ok"]
                and self.review_available
                and not plan
                and not on_branch
                and self.window.workspace_id == self.workspace
                and self.project
                and not getattr(self, "bud", None)
                and not getattr(self, "teammate", None)
            ):
                from aedrova.desktop.agent_components import DeliveryCard

                self.window.agent_feed.attach_card(DeliveryCard(self.delivery_review()))
            elif (
                result["ok"]
                and self.review_available
                and not plan
                and not summary
                and not on_branch
                and self.window.workspace_id == self.workspace
            ):
                feed = self.window.agent_feed
                review = button("Review changes", role="outline")
                review.clicked.connect(review_current_build)
                feed.reply_row.column.addWidget(review, alignment=Qt.AlignmentFlag.AlignLeft)
                feed.changed.emit()
        self.window.build_activity.configure(
            self.window.theme, self.window.reduced_motion, self.background_transition
        )
        self.window.update_agent_cancel()
        queue = getattr(self, "execution_queue", None)
        if queue and not (self.pending or self.background_transition or self.clarification):
            queue.wake()

    def verify_memory(self, force=False):
        if self.invalidated or not self.context or getattr(self, "memory_check_pending", False):
            return
        records = [
            json.loads(line) for line in getattr(self.context, "text", "").splitlines() if line
        ]
        pinned = next((r for r in records if "product_memory_snapshot" in r), None)
        if pinned is None or not hasattr(self.account.service, "memory_list"):
            return
        if not force and time.monotonic() - getattr(self, "memory_check_at", 0) < 15:
            return
        self.memory_check_pending = True
        self.memory_check_at = time.monotonic()
        original_context = self.context

        def checked(payload):
            self.memory_check_pending = False
            if self.invalidated or self.context is not original_context:
                return
            from aedrova.memory.model import snapshot_record

            try:
                if "error" in payload:
                    raise ValueError("Memory verification unavailable")
                current = snapshot_record(payload, self.workspace, self.context.channel_ids)
                changed = current != pinned
            except (PermissionError, ValueError, KeyError):
                changed = True
            if changed:
                self.invalidated = True
                self.cancel()
                self.approved_plan = ""
                self.review_available = False
                if self.review_dialog:
                    self.review_dialog.revoke()
                self.status.setText(
                    "Product memory changed or could not be verified. "
                    "Start a fresh build before applying changes."
                )
                self.window.agent_activity(self.workspace, self.status.text())

        def operation():
            try:
                return getattr(
                    self.account.service, "memory_context", self.account.service.memory_list
                )(self.workspace)
            except Exception:
                return {"error": "Memory verification unavailable"}

        if not self.window.connected.enqueue(
            ("build-memory", id(self)),
            operation,
            checked,
        ):
            self.memory_check_pending = False

    def access_changed(self, value):
        """The person changed the agent's access mid-build: carry on under the new access.

        Later requests are answered from it straight away, and a request waiting on a card is
        let through when the new access would have allowed it without asking.
        """
        job = self.job
        if job is None:
            return
        job.permission_mode = value
        job.runner.permission_mode = value
        card, request = self.permission_box, getattr(self, "permission_request", None)
        if card is None or card.resolved or request is None:
            return
        from aedrova.agents.permissions import goes_ahead

        project = getattr(job, "project", None) or self.project
        if value != "ask" and goes_ahead(value, request["tool"], request["data"], project):
            card.resolve(True)

    def verify_access(self, snapshot):
        from aedrova.desktop.agent_permissions import mode

        if self.job and hasattr(self.job, "permission_mode"):
            if self.job.permission_mode != mode(self.window, self.workspace):
                self.cancel()
                return
        bud = getattr(self, "bud", None)
        if bud:
            live = next(
                (
                    r
                    for r in snapshot.get("dots", [])
                    if r["id"] == bud["id"] and r["workspace_id"] == self.workspace
                ),
                None,
            )
            if not live or live["version"] != bud["version"]:
                self.invalidate()
                return
        teammate = getattr(self, "teammate", None)
        if teammate:
            live = next(
                (
                    r
                    for r in snapshot.get("ai_teammates", [])
                    if r["id"] == teammate["id"] and r["workspace_id"] == self.workspace
                ),
                None,
            )
            if not live or live["paused"] or live["version"] != teammate["version"]:
                self.invalidate()
                return
        self.verify_memory()
        if self.background_run and not self.background_authorized():
            self.cancel()
        if self.invalidated:
            return
        try:
            if self.context_browser and not self.context_browser.closed:
                self.context_browser.check_access(snapshot)
            allowed = authorize(snapshot, self.workspace, self.user)
            if self.origin_channel not in allowed:
                self.invalidate()
                return
            if self.context and not self.context.channel_ids <= allowed:
                raise PermissionError()
        except PermissionError:
            self.invalidate()

    def invalidate(self):
        active = self.pending or self.background_transition or self.clarification
        self.invalidated = True
        if self.review_dialog:
            self.review_dialog.revoke()
        if self.context_browser:
            self.context_browser.revoke()
        self.cancel()
        if active and getattr(self.window, "build_dialog", None) is self:
            self.window.agent_feed.clear()
        self.context = None
        self.approved_plan = ""
        self.request.clear()
        self.output.clear()
        self.response.clear()
        self.folder_button.setEnabled(False)
        self.set_busy(bool(self.job))
        self.status.setText("Workspace access changed or you signed out. This build has stopped.")
        self.hide()

    def cancel(self):
        if not (self.pending or self.background_transition or self.clarification):
            return
        if self.clarification and self.execution_queue and self.run_id:
            self.execution_queue.ledger.discard_question(self.run_id, self.user, self.workspace)
        self.clear_question()
        self.start_button.setText("Start build")
        self.background_run = False
        self.background_transition = False
        self.collection_cancelled.set()
        self.generation += 1
        if self.job:
            self.job.runner.cancel()
        else:
            self.set_busy(False)
        if self.permission_box:
            self.permission_box.resolve(False)
        self.status.setText("Cancellation requested. Waiting for the provider to stop…")
        if not self.invalidated:
            self.window.agent_activity(self.workspace, "Stopping…" if self.job else "Cancelled")
            if not self.job:
                self.window.finish_agent_response(
                    self.workspace,
                    "Cancelled. No further work will start. "
                    "Any partial local changes remain available for review.",
                    outcome="stopped",
                )
        self.window.update_agent_cancel()

    def open_folder(self):
        if self.project and not self.invalidated:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project)))

    def reject(self):
        if self.background_run:
            self.hide()
        elif self.pending:
            self.cancel()
            self.hide()
        else:
            super().reject()

    def closeEvent(self, event):  # noqa: N802

        if self.pending and not self.background_run:
            self.cancel()
        self.hide()
        event.accept()


def open_build(window, task="", *, bud=None, model=None):
    from aedrova.desktop.projects import binding

    bud = None  # a Bud talks with you; only the agent builds

    if task and binding(window).get("background_build"):
        options = {"bud": bud} if bud else {}
        if model:
            options["model"] = model
        return start_background_build(window, task, **options)
    existing = getattr(window, "build_dialog", None)
    if existing and existing.clarification and existing.workspace == window.workspace_id:
        existing.show()
        existing.raise_()
        existing.question_form.focus_first()
        return not task
    if existing and existing.pending:
        existing.show()
        existing.raise_()
        window.notify(
            "Your agent is already working. Wait or stop it before starting another build."
        )
        return False
    if existing and not existing.invalidated:
        if (
            existing.workspace == window.workspace_id
            and not getattr(existing, "teammate", None)
            and getattr(existing, "bud", None) == bud
        ):
            if task and not existing.pending:
                existing.origin_channel = window.channel_id
                existing.request.setPlainText(task)
                existing.models.choose(model)
                existing.request_toggle.setChecked(True)
            existing.show()
            existing.raise_()
            existing.activateWindow()
            from aedrova.desktop.projects import binding

            saved = binding(window)
            if task and not existing.pending and saved.get("folder", "") != existing.binding_folder:
                existing.binding_folder = saved.get("folder", "")
                existing.repository.setText(existing.binding_folder)
            return True
    if existing:
        existing.invalidate()
        if not existing.job:
            existing.deleteLater()
    dialog = BuildDialog(window, task)
    dialog.models.choose(model)
    dialog.bud = bud
    from aedrova.desktop.dots import shelf_rows

    window.agent_feed.character_config = shelf_rows([bud])[0]["config"] if bud else None
    window.build_dialog = dialog
    dialog.show()
    return True


def start_background_build(window, task, *, bud=None, model=None):
    from aedrova.desktop.execution import execution_queue

    bud = None  # a Bud talks with you; only the agent builds
    options = {"bud": bud} if bud else {}
    if model:
        options["model"] = model
    return execution_queue(window).submit(task, **options)


def _start_background_build(
    window,
    task,
    *,
    teammate=None,
    bud=None,
    origin_channel=None,
    private=False,
    resume=None,
    model=None,
    question=None,
):
    bud = None  # also for a queued request saved before this rule
    """A chat mention never opens a dialog or starts a second overlapping run."""
    from aedrova.desktop.projects import binding

    saved = binding(window)
    existing = getattr(window, "build_dialog", None)
    if existing and (existing.pending or existing.background_transition):
        window.notify(
            "Your agent is already working. Stop it or wait before sending another build."
        )
        return False
    if not task.strip():
        window.notify("Tell your agent what to build after its name.")
        return False
    if not saved.get("folder") or not saved.get("background_build"):
        window.agent_setup_needed = True
        window.agent_activity(window.workspace_id, "Enable background builds in Project settings")
        return False
    if existing and existing.review_dialog and existing.review_dialog.job:
        window.notify("Finish the current delivery action before starting another build.")
        return False
    if existing and (existing.invalidated or existing.workspace != window.workspace_id):
        existing.invalidate()
        existing = None
    if existing and (
        getattr(existing, "teammate", None) != teammate or getattr(existing, "bud", None) != bud
    ):
        existing.invalidate()
        existing = None
    dialog = existing or BuildDialog(window, task)
    dialog.models.choose(model)
    dialog.teammate = teammate
    dialog.bud = bud
    window.build_dialog = dialog
    window.agent_setup_needed = False
    dialog.request.setPlainText(task)
    if saved["folder"] != dialog.binding_folder:
        dialog.binding_folder = saved["folder"]
        dialog.repository.setText(saved["folder"])
    keep_iteration = False
    if (
        dialog.review_available
        and dialog.project
        and dialog.repository.text() == str(dialog.project)
    ):
        try:
            snapshot = dialog.project.parent / "snapshot-info.json"
            info = json.loads(snapshot.read_text(encoding="utf-8"))
            keep_iteration = Path(info["source"]).resolve() == Path(saved["folder"]).resolve()
        except (OSError, ValueError, KeyError):
            pass
    if not keep_iteration:
        dialog.repository.setText(saved["folder"])
    dialog.provider.setCurrentIndex(dialog.provider.findData(saved.get("provider", "codex")))
    dialog.consent.setChecked(True)
    dialog.background_settings = (saved["folder"], saved.get("provider", "codex"), True)
    dialog.background_run = True
    window.agent_clock.reset()
    dialog.private_request = private
    dialog.origin_channel = origin_channel or window.channel_id
    window.activity_channel = dialog.origin_channel
    from aedrova.desktop.dots import shelf_rows

    window.agent_feed.character_config = (
        shelf_rows([bud])[0]["config"] if bud else teammate["config"] if teammate else None
    )
    window.archive_finished_agent()
    window.agent_feed.clear()
    window.agent_feed.hide()
    window.last_agent_event = ""
    dialog.introduction.setText(
        "Background build using your saved project permissions. "
        "Keep chatting; progress and Stop are available in chat. Results stay private."
    )
    dialog.hide()
    dialog.resume_session = resume
    if question:
        dialog.collection_cancelled = threading.Event()
        dialog.review_available = False
        dialog.project = None
        dialog.show_question(question)
        return True
    if resume:
        # A saved session carries on building: its plan is already in the conversation.
        dialog.approved_plan = "Resume the saved session."
        dialog.review_available = False
        dialog.project = None
        dialog.start(False)
    else:
        dialog.start(True)
    if not dialog.pending:
        dialog.background_run = False
        window.agent_activity(dialog.workspace, dialog.status.text())
        return False
    from aedrova.desktop.step_plans import request_steps

    # "Making changes" becomes the real work, named for this request, once it is written. The
    # steps use this build's own run: a second run would take the workspace's only slot.
    job = dialog.job
    if job is not None and hasattr(job, "signals"):
        job.signals.access.connect(
            lambda access: request_steps(
                window,
                task,
                "build",
                access,
                current=lambda: getattr(window, "build_dialog", None) is dialog and dialog.pending,
            )
        )
    return True
