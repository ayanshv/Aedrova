"""What an agent run has done so far, as one ordered list of steps.

The runtime already reports progress as plain lines ("Tool: github|search", "Running: npm test",
"$ npm test ... Exit code: 0", "Files changed: [...]"). This model reads those same lines and
keeps them as steps with a state and a clock, so the Run panel can show the whole run at once.
It invents nothing: a step exists only because the runtime said it happened.
"""

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from aedrova.agents import tool_calls

MAX_STEPS = 400
DETAIL_LIMIT = 20000
TITLE_LIMIT = 240


@dataclass
class Step:
    id: int
    kind: str  # tool, command, edit, approval, question, status
    title: str
    detail: str = ""
    state: str = "running"  # running, done, failed, waiting, stopped
    started: float = 0.0
    ended: float | None = None
    key: str = ""
    files: list = field(default_factory=list)

    def seconds(self, now):
        return max(0.0, (self.ended if self.ended is not None else now) - self.started)


def count_lines(diff):
    added = removed = 0
    for line in str(diff).splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return added, removed


def exit_code(text):
    last = text.splitlines()[-1] if text.splitlines() else ""
    if last.startswith("Exit code:"):
        try:
            return int(last.split(":", 1)[1].strip())
        except ValueError:
            return None
    return None


class RunTimeline(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.reset(notify=False)

    def reset(self, notify=True):
        self.steps = []
        self.changes = {}  # path -> {"added": int, "removed": int, "diff": str}
        self.state = "idle"  # idle, running, done, failed, stopped
        self.started = None
        self.ended = None
        self.sequence = 0
        if notify:
            self.changed.emit()

    # -- reading ---------------------------------------------------------------------
    def elapsed(self, now=None):
        if self.started is None:
            return 0.0
        now = time.monotonic() if now is None else now
        return max(0.0, (self.ended if self.ended is not None else now) - self.started)

    def waiting(self):
        return next((s for s in reversed(self.steps) if s.state == "waiting"), None)

    # -- writing ---------------------------------------------------------------------
    def begin(self):
        if self.started is None:
            self.started = time.monotonic()
        if self.state in ("idle", "done", "failed", "stopped"):
            self.state = "running"
            self.ended = None

    def settle_tools(self, now):
        """A tool call has no end line, so the next step is what ends it."""
        for step in self.steps:
            if step.kind == "tool" and step.state == "running":
                step.state, step.ended = "done", now

    def add(self, kind, title, detail="", *, state="running", key=""):
        now = time.monotonic()
        self.begin()
        self.settle_tools(now)
        self.sequence += 1
        step = Step(
            self.sequence,
            kind,
            " ".join(str(title).split())[:TITLE_LIMIT],
            str(detail)[:DETAIL_LIMIT],
            state,
            now,
            now if state in ("done", "failed") else None,
            key,
        )
        self.steps.append(step)
        if len(self.steps) > MAX_STEPS:
            del self.steps[0]
        return step

    def event(self, text):
        """One runtime progress line."""
        if not isinstance(text, str) or not text.strip():
            return
        parsed = tool_calls.parse(text)
        if parsed:
            self.add("tool", tool_calls.sentence(parsed), parsed[2], key=text)
        elif text.startswith("Running:"):
            command = text.removeprefix("Running:").strip()
            self.add("command", command, key=command)
        elif text.startswith("$ "):
            self.command_result(text)
        elif text.startswith("Files changed:"):
            self.files_changed(text)
        else:
            self.status(text)
        self.changed.emit()

    def command_result(self, text):
        lines = text.splitlines()
        command = lines[0][2:]
        code = exit_code(text)
        state = "failed" if code not in (0, None) else "done"
        now = time.monotonic()
        step = next(
            (s for s in reversed(self.steps) if s.kind == "command" and s.key == command),
            None,
        )
        if step is not None and step.state == "running":
            self.settle_tools(now)
            step.state, step.ended, step.detail = state, now, text[:DETAIL_LIMIT]
        else:
            self.add("command", command, text, state=state, key=command)

    def files_changed(self, text):
        try:
            changes = json.loads(text.partition(":")[2])
        except (ValueError, TypeError):
            changes = []
        paths = []
        for change in changes if isinstance(changes, list) else []:
            if not isinstance(change, dict) or not change.get("path"):
                continue
            path = str(change["path"])
            diff = str(change.get("diff") or "")
            added, removed = count_lines(diff)
            self.changes[path] = {"added": added, "removed": removed, "diff": diff}
            paths.append(path)
        names = ", ".join(Path(p).name for p in paths[:6]) or "project files"
        step = self.add("edit", "Edited " + names, "\n".join(paths), state="done")
        step.files = paths

    def status(self, text):
        line = " ".join(str(text).split())
        if not line:
            return
        last = self.steps[-1] if self.steps else None
        if last is not None and last.kind == "status" and last.title == line[:TITLE_LIMIT]:
            return
        self.add("status", line, state="done")
        self.changed.emit()

    def live(self, kind, key, text):
        """Streaming terminal output attaches to the command that is running."""
        if kind != "terminal":
            return
        step = next(
            (s for s in reversed(self.steps) if s.kind == "command" and s.state == "running"), None
        )
        if step is not None:
            step.detail = str(text)[-DETAIL_LIMIT:]
            self.changed.emit()

    def needs_you(self, kind, title, detail=""):
        step = self.add(kind, title, detail, state="waiting")
        self.changed.emit()
        return step

    def answered(self, step, allowed=True):
        if step is not None and step.state == "waiting":
            step.state = "done" if allowed else "failed"
            step.ended = time.monotonic()
            self.changed.emit()

    def finish(self, state):
        if self.started is None:
            return
        now = time.monotonic()
        for step in self.steps:
            if step.state == "running":
                step.state, step.ended = ("stopped" if state == "stopped" else "done"), now
        self.state, self.ended = state, now
        self.changed.emit()
