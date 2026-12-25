"""Live, interactive pieces of an agent response.

Everything here shows work the app actually observed. Steps come from real phases and
commands, never from invented progress, and approvals and questions are real gates.
"""

import json
import math
import re

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPointF,
    QRectF,
    QRunnable,
    Qt,
    QThreadPool,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QAccessible,
    QAccessibleEvent,
    QColor,
    QFontDatabase,
    QIcon,
    QKeySequence,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from aedrova.agents import narration
from aedrova.desktop import motion
from aedrova.desktop.jobs import owns_signals
from aedrova.desktop.working_spot import WorkingSpot

COUNT_MS = 500  # a finished build is rare enough to take its time
STEP_GAP = 14  # room for the working spot to move between steps
SUMMARY_GAP = 5  # a finished list has no spot, so it stays compact
UPDATE_STYLE = "margin:0; line-height:150%;"
STORY_END = 16  # below an open story, before the answer it led to
STORY_GAP = 10  # between the agent's kept updates, so each reads as its own thought
ICON_GAP = 12
ACCENT = "#3D74FF"
SUCCESS = "#2E9E6B"
FAILURE = "#D6455D"


def reduced_motion():
    app = QApplication.instance()
    return bool(app and app.property("reduceMotion") is True)


def ease(t):
    return t * t * (3 - 2 * t)


def part_of_line(points, fraction):
    """The first `fraction` of a line through `points`, for drawing a tick."""
    segments = list(zip(points, points[1:], strict=False))
    lengths = [math.dist(a.toTuple(), b.toTuple()) for a, b in segments]
    left = max(0.0, min(1.0, fraction)) * sum(lengths)
    line = [points[0]]
    for (start, end), length in zip(segments, lengths, strict=True):
        if left <= 0:
            break
        share = min(1.0, left / length)
        line.append(start + (end - start) * share)
        left -= length
    return line


def settle(t):
    """Fast out, a hair of overshoot, then still: a light spring."""
    t = max(0.0, min(1.0, t))
    c = 1.35
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


class FourDots(QWidget):
    """Four dots that trade places in turn, the first leading and the rest following.

    Each dot starts a beat after the one before it, lifts on its own arc, grows a little
    in flight and settles with a slight overshoot. The accent dot carries a soft glow.
    The working pill can put the dots at rest while waiting for input.
    """

    PATTERNS = ((1, 0, 3, 2), (0, 2, 1, 3), (3, 1, 2, 0), (1, 0, 3, 2), (2, 3, 0, 1))
    STEP_MS = 900
    TICK_MS = 24
    LAG = 0.09  # share of the step between one dot leaving and the next
    SPAN = 0.55  # share of the step one dot spends in flight
    LIFT = (3.6, -4.6, 3.0, -4.0)

    def __init__(self, parent=None, *, spacing=9, radius=2.6):
        super().__init__(parent)
        self.spacing, self.radius = spacing, radius
        self.setFixedSize(round(spacing * 3 + radius * 2 + 4), 20)
        self.setAccessibleName("Agent is working")
        self.slots = [0, 1, 2, 3]  # slot of each dot at rest
        self.target = list(self.PATTERNS[0])
        self.elapsed = 0
        self.cycle = 1
        self.resting = False
        self.timer = QTimer(self)
        self.timer.setInterval(self.TICK_MS)
        self.timer.timeout.connect(self.advance)

    def progress(self, dot=0):
        """How far one dot has travelled, 0 to 1, after its own delay."""
        started = dot * self.LAG * self.STEP_MS
        return max(0.0, min(1.0, (self.elapsed - started) / (self.STEP_MS * self.SPAN)))

    def advance(self):
        self.elapsed += self.TICK_MS
        if self.elapsed >= self.STEP_MS:
            self.slots = list(self.target)
            pattern = self.PATTERNS[self.cycle % len(self.PATTERNS)]
            self.target = [pattern[slot] for slot in self.slots]
            self.cycle += 1
            self.elapsed = 0
        self.update()

    def set_resting(self, resting):
        self.resting = resting
        self.sync()
        self.update()

    def sync(self):
        if self.isVisible() and not self.resting and not reduced_motion():
            self.timer.start()
        else:
            self.timer.stop()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.sync()

    def hideEvent(self, event):  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        text = self.palette().color(QPalette.ColorRole.Text)
        accent = QColor(ACCENT)
        mid = self.height() / 2
        for dot, (start, end) in enumerate(zip(self.slots, self.target, strict=True)):
            moving = start != end and not self.resting
            raw = self.progress(dot) if moving else 0.0
            x = self.radius + 2 + (start + (end - start) * settle(raw)) * self.spacing
            flight = math.sin(math.pi * raw)  # 0 at both ends, 1 mid-flight
            y = mid + flight * self.LIFT[dot]
            size = self.radius * (1 + 0.28 * flight)
            color = QColor(accent if dot == 0 else text)
            color.setAlpha(255 if dot == 0 else round(95 + 85 * flight))
            if dot == 0 and not self.resting:
                glow = QColor(accent)
                glow.setAlpha(round(34 + 26 * flight))
                painter.setBrush(glow)
                painter.drawEllipse(QPointF(x, y), size * 1.8, size * 1.8)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(x, y), size, size)


class StepIcon(QWidget):
    """Pending ring, check or cross; running is a spinning arc, or in a task list a dot."""

    quiet = False  # set where the run is read as a plain log

    def __init__(self, state="pending", parent=None):
        super().__init__(parent)
        self.state, self.angle = state, 0
        # Task lists draw a dot; the current step is left empty for the living spot.
        self.dot = self.pulse = False
        self.drawn = 1.0  # how much of the tick is on screen
        self.tick = None
        self.setFixedSize(18, 18)

    def draw_tick(self):
        if self.tick is not None:
            self.tick.stop()
        self.drawn = 0.0
        self.tick = QVariantAnimation(self)
        self.tick.setDuration(200)
        self.tick.setStartValue(0.0)
        self.tick.setEndValue(1.0)
        self.tick.setEasingCurve(motion.ease_out())
        self.tick.valueChanged.connect(self.set_drawn)
        self.tick.start()

    def set_drawn(self, value):
        self.drawn = float(value)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        text = self.palette().color(QPalette.ColorRole.Text)
        rect = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        accent = text if self.quiet else QColor(ACCENT)
        if self.quiet and self.state == "done":
            # A plain tick: no filled badge.
            faint = QColor(text)
            faint.setAlpha(130)
            pen = QPen(faint, 1.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            x, y, w = rect.x(), rect.y(), rect.width()
            points = ((0.22, 0.52), (0.42, 0.72), (0.80, 0.30))
            painter.drawPolyline([QPointF(x + w * px, y + w * py) for px, py in points])
        elif self.state == "running" and self.dot:
            if self.quiet or not self.pulse:  # the spot is drawn above the list, not here
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(accent)
                size = rect.width() / 2 * (0.4 if self.quiet else 0.55)
                painter.drawEllipse(rect.center(), size, size)
        elif self.state == "running":
            track = QColor(text)
            track.setAlpha(40)
            painter.setPen(QPen(track, 2))
            painter.drawEllipse(rect)
            pen = QPen(accent, 1.5 if self.quiet else 2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawArc(rect, -self.angle * 16, 100 * 16)
        elif self.state == "done":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(SUCCESS))
            painter.drawEllipse(rect)
            pen = QPen(QColor("white"), 1.8)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            x, y, w = rect.x(), rect.y(), rect.width()
            painter.drawPolyline(
                part_of_line(
                    [
                        QPointF(x + w * 0.27, y + w * 0.53),
                        QPointF(x + w * 0.44, y + w * 0.70),
                        QPointF(x + w * 0.75, y + w * 0.32),
                    ],
                    self.drawn,
                )
            )
        elif self.state == "failed":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(FAILURE))
            painter.drawEllipse(rect)
            pen = QPen(QColor("white"), 1.8)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            x, y, w = rect.x(), rect.y(), rect.width()
            a, b = x + w * 0.34, x + w * 0.66
            c, d = y + w * 0.34, y + w * 0.66
            painter.drawLine(QPointF(a, c), QPointF(b, d))
            painter.drawLine(QPointF(b, c), QPointF(a, d))
        else:
            ring = QColor(text)
            ring.setAlpha(90)
            painter.setPen(QPen(ring, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(rect)


CONTEXT_PHASES = (
    "finding relevant context",
    "searching permitted",
    "reading #",
    "reading source-backed",
    "looking for shared",
    "consulting shared",
    "reading shared",
    "reading reviewed meeting",
    "choosing relevant buds",
    "rechecking connected",
    "analyzing:",
    "reading the connected",
    "reading the teammate",
)
CHAT_STEPS = (
    ("access", "Checking workspace access"),
    ("context", "Gathering context"),
    ("respond", "Putting the reply together"),
)
CHAT_PHASE = {"access": 0, "context": 1 / 3, "respond": 2 / 3}  # how far a reply has come
BUILD_STEPS = (
    ("copy", "Preparing a safe copy of your project"),
    ("plan", "Reading the project and planning"),
    ("build", "Making changes"),
    ("checks", "Running checks"),
)


class StepChecklist(QWidget):
    """A task list that fills in as the agent works."""

    quiet = False
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.steps = []  # {"key", "label", "state", "commands": [{"text", "state"}]}
        self.flow = None
        self.rows = []
        self.parts = {}
        self.phase = 0
        self.read_count = None  # how many messages were actually read, for the reply step
        self.spot = None  # made when the first step starts
        self.followed = None
        self.setAccessibleName("Agent task list")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 8, 0, 8)
        self.column.setSpacing(STEP_GAP)
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.spin)
        self.hide()

    # -- model -------------------------------------------------------------
    def inspect_output(self, key, title, body):
        """One disclosure per observed item, updated in place and folded with its step."""
        if not self.steps:
            return
        step = self.current() or self.steps[-1]
        records = step.setdefault("evidence", {})
        records[key] = (title, body[-16000:])
        if len(records) > 6:
            records.pop(next(iter(records)))
        self.sync_output()

    def sync_output(self):
        records = {}
        for step in self.steps:
            records.update(step.get("evidence", {}))
        if not records:
            return
        if not hasattr(self, "output_button"):
            self.output_button = QToolButton()
            self.output_button.setCheckable(True)
            self.output_button.setAutoRaise(True)
            self.output = QPlainTextEdit()
            self.output.setObjectName("AgentCommandOutput")
            self.output.setAccessibleName("Terminal and file changes")
            self.output.setReadOnly(True)
            self.output.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            self.output.setFixedHeight(154)
            self.output.hide()
            self.column.addWidget(self.output_button)
            self.column.addWidget(self.output)
            self.output_button.toggled.connect(self.output.setVisible)
            self.output_button.toggled.connect(lambda _: self.changed.emit())
            self.changed.emit()
        entries = list(records.values())[-8:]
        self.output_button.setText(f"Inspect output and changes · {len(entries)}")
        text = "\n\n".join(title + "\n" + body for title, body in entries)
        if self.output.toPlainText() != text:
            bar = self.output.verticalScrollBar()
            old = bar.value()
            follow = old == bar.maximum()
            self.output.setPlainText(text)
            bar.setValue(bar.maximum() if follow else old)

    def find(self, key):
        return next((s for s in self.steps if s["key"] == key), None)

    def seed(self, flow):
        if self.flow:
            return
        self.flow = flow
        for key, label in CHAT_STEPS if flow == "chat" else BUILD_STEPS:
            self.steps.append({"key": key, "label": label, "state": "pending", "commands": []})

    def current(self):
        return next((s for s in self.steps if s["state"] == "running"), None)

    # -- steps written for this request ------------------------------------
    @staticmethod
    def personal_index(key):
        return int(key[1:]) if key[:1] == "p" and key[1:].isdigit() else None

    def personal_keys(self):
        return [s["key"] for s in self.steps if self.personal_index(s["key"]) is not None]

    def personalize(self, labels, flow=None):
        """Name the real work: the request's own steps replace the generic ones.

        Chat replies swap the whole list; a build keeps its safety rows (the copy, planning
        and checks) and replaces only "Making changes". Progress still comes from what the
        agent actually reports, so a row is never ticked ahead of the work.
        """
        if not labels or self.personal_keys():
            return
        if not self.flow:
            self.seed(flow or "chat")
        made = [
            {"key": f"p{i}", "label": label, "state": "pending", "commands": []}
            for i, label in enumerate(labels)
        ]
        if self.flow == "chat":
            running = self.current()
            reached = CHAT_PHASE.get(running["key"], 0) if running else 0
            commands = running["commands"] if running else []
            extras = [s for s in self.steps if s["key"] not in dict(CHAT_STEPS)]
            self.steps = sorted(made + extras, key=lambda step: self.rank(step["key"]))
            self.phase_to(reached)
            if self.current() is not None:
                self.current()["commands"] = commands
        else:
            build = self.find("build")
            at = self.steps.index(build) if build else len(self.steps)
            started = build is not None and build["state"] != "pending"
            if build is not None:
                self.steps.remove(build)
            self.steps[at:at] = made
            if started:
                self.begin("p0")
        self.rebuild()

    def phase_to(self, fraction):
        keys = self.personal_keys()
        if keys:
            self.begin(keys[min(len(keys) - 1, int(fraction * len(keys)))])

    def advance_work(self):
        """The agent said it finished something: move to its next step, never past the last."""
        if self.flow != "build":
            return False
        step = self.current()
        keys = self.personal_keys()
        if step is None or step["key"] not in keys or step["key"] == keys[-1]:
            return False
        self.begin(keys[keys.index(step["key"]) + 1])
        self.rebuild()
        return True

    @staticmethod
    def rank(key):
        if key == "model":
            return 0.5  # after access or project setup, before context or planning
        if key[:1] == "p" and key[1:].isdigit():
            return 2 + int(key[1:]) / 1000  # after planning, before checks
        for order in (CHAT_STEPS, BUILD_STEPS):
            for position, (name, _) in enumerate(order):
                if name == key:
                    return position
        return 50  # extra steps (checking sources, ad hoc work) belong after the standard ones

    @staticmethod
    def default_label(key):
        for order in (CHAT_STEPS, BUILD_STEPS):
            for name, label in order:
                if name == key:
                    return label
        return {"sources": "Checking sources", "work": "Working"}.get(key, key.capitalize())

    def start(self, key, label=None):
        keys = self.personal_keys()
        if keys and self.flow == "chat" and key in CHAT_PHASE:
            self.phase_to(CHAT_PHASE[key])
            return
        if keys and self.flow == "build" and key == "build":
            if not any(s["state"] != "pending" for s in self.steps if s["key"] in keys):
                self.begin(keys[0])
            return
        self.begin(key, label)

    def begin(self, key, label=None):
        step = self.find(key)
        if step is None:
            text = label or self.default_label(key)
            step = {
                "key": key,
                "label": text[:1].upper() + text[1:],
                "state": "pending",
                "commands": [],
            }
            # Keep the standard order even when a step is reported late: access is checked
            # while context is already being gathered, and must not jump below it.
            at = next(
                (
                    i
                    for i, other in enumerate(self.steps)
                    if self.rank(other["key"]) > self.rank(key)
                ),
                len(self.steps),
            )
            self.steps.insert(at, step)
        if step["state"] == "running":
            return
        if any(
            other["state"] in {"running", "done"} and self.rank(other["key"]) > self.rank(key)
            for other in self.steps
        ):
            # A later step is already under way, so this one finished before the report
            # arrived (or is being repeated). Never reopen it or disturb the current step.
            if step["state"] == "pending":
                step["state"] = "done"
            return
        position = self.steps.index(step)
        for other in list(self.steps[:position]):
            if (
                other["state"] == "pending"
                and not other["commands"]
                and (self.flow == "build" or self.personal_index(other["key"]) is None)
            ):
                self.steps.remove(other)  # skipped: it never applied to this request
            elif other["state"] in {"running", "pending"}:
                self.close_commands(other)
                other["state"] = "done"
        for other in self.steps:
            if other is not step and other["state"] == "running":
                self.close_commands(other)
                other["state"] = "done"
        if step["state"] != "failed":
            step["state"] = "running"

    def name_step(self, key, label):
        """Say what this step really is when the project is edited in place."""
        step = self.find(key)
        if step is not None:
            step["label"] = label
        self.start(key, label)

    @staticmethod
    def close_commands(step):
        for command in step["commands"]:
            if command["state"] == "running":
                command["state"] = "unverified"

    def observe(self, text):
        """Update from one public progress line. Returns True when the list changed."""
        from aedrova.agents import checks
        from aedrova.desktop import model_progress

        before = json.dumps(self.steps, sort_keys=True)
        lowered = text.casefold().strip()
        if not self.flow:
            building = lowered.startswith(
                (
                    "preparing an independent",
                    "opening your project",
                    "plan ready",
                    "files changed",
                    "working",
                )
            )
            self.seed("build" if building else "chat")
        if text == model_progress.CHOOSING:
            if self.find("model") is None:
                self.start("model", text.removesuffix("…"))
        elif text.startswith(model_progress.SELECTED):
            if self.find("model") is None:
                self.start("model", text)
            step = self.find("model")
            step.update(label=text, state="done")
        elif lowered.startswith("running:"):
            command = text.split(":", 1)[1].strip()
            step = self.current()
            if step is None:
                step = self.find("plan" if self.flow == "build" else "context")
                self.start(step["key"] if step else "work", "Working")
                step = self.current()
            working = step["key"] == "build" or self.personal_index(step["key"]) is not None
            if self.flow == "build" and checks.kind(command) and working:
                self.start("checks")
                step = self.current()
            step["commands"] = (step["commands"] + [{"text": command, "state": "running"}])[-4:]
        elif lowered.startswith("$ "):
            lines = text.splitlines()
            command = lines[0][2:]
            ok = lines[-1].strip() == "Exit code: 0"
            for step in self.steps:
                for entry in step["commands"]:
                    if entry["text"] == command and entry["state"] in ("running", "unverified"):
                        entry["state"] = "done" if ok else "failed"
        elif lowered.startswith(("files changed:", "edited ")) and self.flow == "build":
            self.start("build")
        elif lowered.startswith("plan ready") and self.flow == "build":
            if self.find("plan"):
                self.find("plan")["state"] = "done"
            self.start("build")
        elif lowered.startswith(("build ready", "needs attention")):
            self.finish(ok=lowered.startswith("build ready"))
        elif lowered.startswith(("preparing an independent",)):
            self.start("copy")
        elif lowered.startswith("opening your project folder"):
            self.name_step("copy", "Opening your project")
        elif lowered.startswith("running the app"):
            self.start("run", "Running the app")
        elif lowered.startswith("screenshot saved"):
            self.name_step("run", "Checking it in a real window")
        elif lowered.startswith("working on branch "):
            self.name_step("build", "Making changes on " + text.split("branch ", 1)[1].strip())
        elif lowered.startswith(
            ("checking workspace access", "checking your workspace’s included ai")
        ):
            self.start("access")
        elif lowered.startswith("gathered "):
            step = self.find("context")
            if step is not None:  # the real amount read, e.g. "Read 142 messages"
                step["label"] = text.removesuffix(" for context").replace("Gathered", "Read", 1)
            found = re.search(r"(\d[\d,]*)\s+messages?", text)
            self.read_count = int(found.group(1).replace(",", "")) if found else None
        elif lowered.startswith(CONTEXT_PHASES):
            self.start("context", "Gathering context")
        elif lowered.startswith("writing a response"):
            # The status line above already says "Writing a response", so this row says what
            # the reply is built from instead of repeating it.
            respond = self.find("respond")
            on_web = " web" in lowered
            if respond is not None and (self.read_count or on_web):
                noun = "message" if self.read_count == 1 else "messages"
                parts = [f"{self.read_count:,} {noun} of context"] if self.read_count else []
                if on_web:
                    parts.append("the live web")
                respond["label"] = "Replying from " + " and ".join(parts)
            self.start("respond")
        elif lowered.startswith("checking reply sources"):
            self.start("sources", "Checking sources")
        elif lowered.startswith("preparing response") and self.flow == "build":
            self.start("plan")
        changed = json.dumps(self.steps, sort_keys=True) != before
        if changed:
            self.rebuild()
        return changed

    def verification(self, state):
        from aedrova.agents.checks import STATUS

        if state not in STATUS:
            return
        check = self.find("checks")
        if check is None:
            check = {"key": "checks", "commands": []}
            self.steps.append(check)
        check.update(
            label=STATUS[state],
            state="done" if state == "passed" else "failed" if state == "failed" else "unverified",
        )
        for step in self.steps:
            if step["state"] == "running" and self.personal_index(step["key"]) is not None:
                step["state"] = "unverified"
        self.finish(ok=state == "passed")

    def finish(self, *, ok=True):
        for step in list(self.steps):
            self.close_commands(step)
            if step["state"] == "running":
                step["state"] = "done" if ok else "failed"
            elif step["state"] == "pending":
                self.steps.remove(step)
        self.rebuild()

    def states(self):
        return [(s["key"], s["state"]) for s in self.steps]

    # -- view --------------------------------------------------------------
    def rebuild(self):
        """Bring the rows in line with the steps without recreating widgets.

        Tearing every row down and building it again on each progress line made the list
        flash and jump while the agent worked. Rows are now kept, updated in place, and
        only added or removed when a step appears or goes.
        """
        desired = []
        for step in self.steps:
            desired.append((("step", step["key"]), step))
            for index, command in enumerate(step["commands"]):
                desired.append((("command", step["key"], index), command))
        wanted = {key for key, _ in desired}
        self.setUpdatesEnabled(False)
        try:
            for key in [k for k in self.parts if k not in wanted]:
                self.remove_part(self.parts.pop(key))
            self.rows = []
            for position, (key, item) in enumerate(desired):
                part = self.parts.get(key)
                if part is None:
                    part = self.parts[key] = self.make_part(key)
                    self.column.insertLayout(position, part["layout"])
                elif self.column.indexOf(part["layout"]) != position:
                    self.column.removeItem(part["layout"])
                    self.column.insertLayout(position, part["layout"])
                self.update_part(key, part, item)
                self.rows.append(part["icon"])
        finally:
            self.setUpdatesEnabled(True)
        self.sync_output()
        self.setVisible(bool(self.steps))
        self.sync_timer()
        self.updateGeometry()
        self.changed.emit()

    def make_part(self, key):
        if key[0] == "step":
            row = QHBoxLayout()
            row.setSpacing(ICON_GAP)
            icon = StepIcon("pending")
            icon.dot = icon.pulse = True
            row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
            label = QLabel()
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            row.addWidget(label, 1)
        else:
            row = QHBoxLayout()
            row.setContentsMargins(18 + ICON_GAP, 0, 0, 0)
            row.setSpacing(7)
            icon = StepIcon("pending")
            icon.dot = True
            icon.setFixedSize(14, 14)
            row.addWidget(icon)
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            label.setProperty("role", "muted")
            row.addWidget(label, 1)
        return {"layout": row, "icon": icon, "label": label}

    def update_part(self, key, part, item):
        icon, label = part["icon"], part["label"]
        if icon.state != item["state"]:
            finished = icon.state == "running" and item["state"] == "done"
            if finished and self.isVisible() and not reduced_motion():
                icon.draw_tick()
            icon.state = item["state"]
            icon.update()
        if key[0] == "step":
            text, state = item["label"], item["state"]
            if label.text() != text:
                label.setText(text)
            role = "muted" if state == "pending" else ""
            if label.property("role") != role or part.get("state") != state:
                label.setProperty("role", role)
                label.setStyleSheet("font-weight: 600;" if state == "running" else "")
                label.style().unpolish(label)
                label.style().polish(label)
            label.setAccessibleName(text + " · " + state)
            part["state"] = state
        else:
            text = item["text"][:96]
            if label.text() != text:
                label.setText(text)
                label.setToolTip(item["text"][:600])

    def remove_part(self, part):
        layout = part["layout"]
        self.column.removeItem(layout)
        while layout.count():
            widget = layout.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        layout.deleteLater()

    def clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def current_icon(self):
        return next((i for i in self.rows if i.pulse and i.state == "running"), None)

    def sync_timer(self):
        icon = self.current_icon() if self.isVisible() else None
        if icon is not None and not reduced_motion():
            self.timer.start()
        else:
            self.timer.stop()
        self.follow(icon)

    def follow(self, icon):
        """Float the spot over the current step, in the parent so the list cannot clip it."""
        if self.followed is not icon:
            if self.followed is not None and isValid(self.followed):
                self.followed.removeEventFilter(self)
            self.followed = icon
            if icon is not None:
                icon.installEventFilter(self)
        if icon is None or self.quiet:
            if self.spot is not None and isValid(self.spot):
                self.spot.hide()
            return
        host = self.parentWidget() or self
        if self.spot is None or not isValid(self.spot):
            self.spot = WorkingSpot(host)
            self.destroyed.connect(self.spot.deleteLater)
        elif self.spot.parentWidget() is not host:
            self.spot.setParent(host)
        self.place_spot()
        self.spot.show()
        self.spot.raise_()
        QTimer.singleShot(0, self, self.place_spot)  # once the layout has settled

    def place_spot(self):
        icon, spot = self.followed, self.spot
        if icon is None or spot is None or not isValid(icon) or not isValid(spot):
            return
        centre = icon.mapTo(spot.parentWidget(), icon.rect().center())
        # Two points left of the icon, so the halo does not touch the step's first letter.
        spot.move(centre.x() - spot.width() // 2 - 2, centre.y() - spot.height() // 2)

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.followed and event.type() in (QEvent.Type.Move, QEvent.Type.Resize):
            self.place_spot()
        return False

    def moveEvent(self, event):  # noqa: N802
        super().moveEvent(event)
        self.place_spot()

    def spin(self):
        if self.spot is not None and isValid(self.spot):
            self.place_spot()
            self.spot.advance(self.timer.interval() / 1000)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.sync_timer()

    def hideEvent(self, event):  # noqa: N802
        self.timer.stop()
        if self.spot is not None and isValid(self.spot):
            self.spot.hide()
        super().hideEvent(event)


class Card(QFrame):
    """Base for in-stream cards so they flow through the stream's sizing like any row."""

    def showEvent(self, event):  # noqa: N802
        first = not getattr(self, "shown_once", False)
        self.shown_once = True
        super().showEvent(event)
        if first:
            motion.rise_in(self)
            if getattr(self, "resolved", True) is False:
                announce(self)  # a question or approval is waiting for the person

    def __init__(self, summary):
        super().__init__()
        self.summary = summary
        self.toggle = None
        self.pending = False
        self.setObjectName("AgentCard")
        self.setFrameShape(QFrame.Shape.NoFrame)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(74, 4, 20, 8)
        self.panel = QFrame()
        self.panel.setObjectName("AgentCardPanel")
        outer.addWidget(self.panel)
        self.body = QVBoxLayout(self.panel)
        self.body.setContentsMargins(14, 12, 14, 12)
        self.body.setSpacing(9)

    @staticmethod
    def action(text, *, primary=False):
        from aedrova.desktop.dialogs import button

        widget = button(text, role="primary" if primary else "outline")
        widget.setMinimumHeight(32)
        return widget


def describe(tool, data, where="your build copy"):
    """Plain-language title and detail for an action awaiting approval.

    `where` says honestly where it runs: a copy of the project, or the project itself on a branch.
    """
    if tool == "DelegateBud":
        return "Assign a private Bud task", f"{data['bud']}\n\n{data['request']}"
    if tool == "RunApp":
        return "Run your app on this computer", str(data.get("command", ""))[:600]
    if tool == "Bash":
        from aedrova.agents.allow_rules import unwrap
        from aedrova.agents.permissions import destructive

        why = destructive(tool, data, None)
        if why == "Delete files":
            why = f"Delete files in {where}"
        # Without the shell it is wrapped in, which is the same every time and says nothing.
        command = unwrap(data.get("command")) or str(data.get("command", ""))
        return why or f"Run a command in {where}", command.strip()
    paths = data.get("paths") or [data.get("file_path", "")]
    names = [str(p) for p in paths if p]
    return (
        f"Change files in {where}" if tool in {"Edit", "Write"} else f"Use {tool}",
        "\n".join(names[:8]) if names else json.dumps(data, indent=2)[:600],
    )


def announce_layout(widget, event):
    """Tell whoever holds a card that its size may have changed, once it has settled.

    A card grows and shrinks as its message and buttons change. Without this the stream keeps
    the height it measured first and cuts the card off, or lets it overlap the text above.
    """
    if event.type() == QEvent.Type.LayoutRequest:
        QTimer.singleShot(0, lambda: isValid(widget) and widget.changed.emit())


ALLOW_KEYS, DENY_KEYS = "Ctrl+Alt+Y", "Ctrl+Alt+N"  # Command+Option on a Mac


def native_keys(keys):
    return QKeySequence(keys).toString(QKeySequence.SequenceFormat.NativeText)


def announce(widget):
    """Tell a running screen reader that something new needs attention. Silent otherwise."""
    if QAccessible.isActive():
        QAccessible.updateAccessibility(QAccessibleEvent(widget, QAccessible.Event.Alert))


def one_line(detail, limit=90):
    first = " ".join(str(detail).split())
    return first if len(first) <= limit else first[: limit - 1] + "…"


class ApprovalCard(Card):
    """Allow once / Always allow / Deny. The agent waits until one is chosen.

    Once decided it shrinks to a single quiet line, so a run of approvals never pushes the
    agent's own progress out of view.
    """

    decided = Signal(bool)
    always = Signal()
    undo_always = Signal()

    def __init__(
        self, tool, data, *, can_always=False, where="your build copy", branch="", rule_text=""
    ):
        title, detail = describe(tool, data, where)
        self.rule_text = rule_text
        super().__init__(title)
        self.resolved = False
        self.approved = None
        self.detail = detail
        self.setAccessibleName("Approval needed: " + title)
        self.header = QLabel("Needs your approval" + (f" · on branch {branch}" if branch else ""))
        self.header.setProperty("role", "muted")
        self.body.addWidget(self.header)
        self.heading = QLabel(title)
        self.heading.setStyleSheet("font-weight: 600;")
        self.heading.setWordWrap(True)
        self.body.addWidget(self.heading)
        self.code = self.more = None
        if detail:
            # A long command is one short line until the person asks for all of it.
            self.brief = one_line(detail, 56) if tool == "Bash" else detail
            self.code = QLabel(self.brief)
            self.code.setTextFormat(Qt.TextFormat.PlainText)
            self.code.setWordWrap(True)
            self.code.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.code.setObjectName("AgentCardCode")
            self.body.addWidget(self.code)
            if self.brief != detail:
                self.more = self.action("Show all")
                self.more.setCheckable(True)
                self.more.setAccessibleName("Show the full command")
                self.more.toggled.connect(self.show_all)
        self.why = None
        reason = data.get("reason")
        if isinstance(reason, str) and reason.strip():
            self.why = QLabel(reason.strip()[:240])
            self.why.setWordWrap(True)
            self.why.setProperty("role", "muted")
            self.body.addWidget(self.why)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        self.allow = self.action("Allow once", primary=True)
        self.always_button = self.action("Always allow")
        self.deny = self.action("Deny")
        self.allow.setAccessibleName("Allow once")
        self.always_button.setAccessibleName("Always allow this kind of action in this project")
        self.always_button.setToolTip(
            "Remember this kind of action for this project. Anything different still asks. "
            "You can revoke it in project settings."
        )
        self.deny.setAccessibleName("Deny")
        self.allow.clicked.connect(lambda: self.resolve(True))
        self.always_button.clicked.connect(lambda: self.resolve(True, always=True))
        self.deny.clicked.connect(lambda: self.resolve(False))
        self.buttons.addWidget(self.allow)
        self.buttons.addWidget(self.always_button)
        self.buttons.addWidget(self.deny)
        if self.more is not None:
            self.buttons.addWidget(self.more)
        self.buttons.addStretch()
        self.always_button.setVisible(bool(can_always))
        self.body.addLayout(self.buttons)
        self.key_hint = QLabel(
            f"{native_keys(ALLOW_KEYS)} allow once · {native_keys(DENY_KEYS)} deny"
        )
        self.key_hint.setProperty("role", "muted")
        self.allow.setToolTip(f"Allow once ({native_keys(ALLOW_KEYS)})")
        self.deny.setToolTip(f"Deny ({native_keys(DENY_KEYS)})")
        self.body.addWidget(self.key_hint)
        self.scope_note = QLabel(
            f"Always allow remembers: {rule_text}, in this project. "
            "Revoke it any time in project settings."
        )
        self.scope_note.setProperty("role", "muted")
        self.scope_note.setWordWrap(True)
        self.scope_note.setVisible(bool(can_always and rule_text))
        self.body.addWidget(self.scope_note)
        outcome_row = QHBoxLayout()
        outcome_row.setSpacing(8)
        self.outcome = QLabel("")
        self.outcome.setProperty("role", "muted")
        self.outcome.setWordWrap(True)
        self.outcome.hide()
        self.undo_button = QPushButton("Undo")
        self.undo_button.setFlat(True)
        self.undo_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_button.setAccessibleName("Undo always allow")
        self.undo_button.hide()
        self.undo_button.clicked.connect(self.take_back)
        outcome_row.addWidget(self.outcome, 1)
        outcome_row.addWidget(self.undo_button)
        self.body.addLayout(outcome_row)

    def show_all(self, shown):
        self.code.setText(self.detail if shown else self.brief)
        self.more.setText("Show less" if shown else "Show all")
        self.updateGeometry()

    def resolve(self, approved, *, always=False):
        if self.resolved:
            return
        self.resolved = True
        self.approved = bool(approved)
        for widget in (self.header, self.heading, self.code, self.more, self.why):
            if widget is not None:
                widget.hide()
        for widget in (self.allow, self.always_button, self.deny):
            widget.hide()
        self.scope_note.hide()
        self.key_hint.hide()
        verdict = (
            f"Always allowed: {self.rule_text}"
            if approved and always and self.rule_text
            else "Always allowed"
            if approved and always
            else "Allowed once"
            if approved
            else "Denied"
        )
        self.outcome.setText(verdict + (" · " + one_line(self.detail) if self.detail else ""))
        self.outcome.show()
        motion.fade_in(self.outcome, 140)  # the card settles into its one line instead of snapping
        self.undo_button.setVisible(bool(approved and always))
        self.body.setContentsMargins(14, 6, 14, 6)
        self.updateGeometry()
        if always:
            self.always.emit()
        self.decided.emit(approved)

    def take_back(self):
        self.undo_button.hide()
        self.outcome.setText(f"No longer always allowed: {self.rule_text or 'that action'}.")
        self.undo_always.emit()

    def entry(self):
        """What the folded summary keeps of this decision."""
        return bool(self.approved), one_line(self.detail)


class UpdateRow(QWidget):
    """One short running update from the agent, set in comfortable lines with room around it.

    The first one is set apart from the task list above; each later one follows with air
    between. When a newer one arrives the older steps back, so the latest is what you read.
    """

    is_update = True
    GAP = 10  # above and below each update, so two together have a clear 20 point gap
    LEAD = 22  # above the first update, to set it apart from the checklist

    def __init__(self, text, *, first=False):
        super().__init__()
        self.setObjectName("AgentUpdate")
        self.plain = text
        self.summary = text
        self.pending = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(74, self.LEAD if first else self.GAP, 20, self.GAP)
        self.label = QLabel(
            '<p style="margin:0; line-height:150%">' + narration.rich(text) + "</p>"
        )
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.label.setAccessibleName("Update from the agent")
        self.label.setAccessibleDescription(text)  # what a screen reader reads out
        layout.addWidget(self.label)
        self.toggle = None

    def showEvent(self, event):  # noqa: N802
        first = not getattr(self, "shown_once", False)
        self.shown_once = True
        super().showEvent(event)
        if first:
            motion.rise_in(self, 160)  # arrives like a card: a small rise as it fades in
            announce(self.label)

    def text(self):
        return self.plain

    live = False  # being typed, or typed and not yet confirmed as an update

    def type_out(self, text):
        """The agent's words as they arrive. They stay here, so nothing jumps when they end."""
        from aedrova.desktop.conversation import markdown_html
        from aedrova.desktop.materials import system_font

        self.live = self.shown_once = True
        self.plain = self.summary = text
        shown = narration.typed(text)
        for mark in ("**", "`"):  # a mark still waiting for its other half
            if shown.count(mark) % 2:
                before, _, after = shown.rpartition(mark)
                shown = before + after
        self.label.setText(markdown_html(shown, base_font=system_font(14), agent=True))
        self.label.setAccessibleDescription(shown)

    def set_older(self):
        self.label.setProperty("update", "older")
        self.label.style().unpolish(self.label)
        self.label.style().polish(self.label)


class ApprovalLog(Card):
    """Every earlier approval in one quiet row, opened with Show."""

    def __init__(self):
        super().__init__("Earlier approvals")
        self.entries = []
        self.setAccessibleName("Earlier approvals")
        top = QHBoxLayout()
        self.label = QLabel("")
        self.label.setProperty("role", "muted")
        self.toggle_button = QPushButton("Show")
        self.toggle_button.setFlat(True)
        self.toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_button.setAccessibleName("Show earlier approvals")
        self.toggle_button.clicked.connect(self.flip)
        top.addWidget(self.label)
        top.addStretch()
        top.addWidget(self.toggle_button)
        self.body.addLayout(top)
        self.lines_label = QLabel("")
        self.lines_label.setTextFormat(Qt.TextFormat.PlainText)
        self.lines_label.setWordWrap(True)
        self.lines_label.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.lines_label.hide()
        self.body.addWidget(self.lines_label)
        self.body.setContentsMargins(14, 6, 14, 6)

    def absorb(self, card):
        self.entries.append(card.entry())
        self.refresh()

    def summary_text(self):
        allowed = sum(1 for ok, _ in self.entries if ok)
        denied = len(self.entries) - allowed
        parts = [f"Allowed {allowed}"] if allowed else []
        if denied:
            parts.append(f"Denied {denied}")
        return " · ".join(parts)

    def refresh(self):
        self.label.setText(self.summary_text())
        self.lines_label.setText(
            "\n".join(("✓ " if ok else "✗ ") + line for ok, line in self.entries)
        )

    def flip(self):
        opened = not self.lines_label.isVisibleTo(self)
        self.lines_label.setVisible(opened)
        self.toggle_button.setText("Hide" if opened else "Show")
        self.updateGeometry()


class PromptCard(Card):
    """Questions from the agent as buttons and text boxes."""

    submitted = Signal(object)
    changed = Signal()

    def event(self, event):
        announce_layout(self, event)
        return super().event(event)

    def __init__(self, question):
        super().__init__(question["title"])
        self.question = question
        self.resolved = False
        self.inputs = []
        self.setAccessibleName("Question from the agent: " + question["title"])
        header = QLabel("Aedrova has a question")
        header.setProperty("role", "muted")
        self.body.addWidget(header)
        title = QLabel(question["title"])
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        title.setStyleSheet("font-weight: 600;")
        self.body.addWidget(title)
        self.pages = []
        self.header = header
        for field in question["fields"]:
            page = QWidget()
            self.pages.append(page)
            self.body.addWidget(page)
            layout = QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            caption = field["label"] + ("" if field["required"] else " (optional)")
            label = QLabel(caption)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setProperty("role", "muted")
            layout.addWidget(label)
            kind = field["type"]
            if kind == "text":
                control = QLineEdit()
                control.setMaxLength(4000)
                control.setPlaceholderText("Type your answer")
                control.setMinimumHeight(32)
                control.returnPressed.connect(self.advance)
                layout.addWidget(control)
                chips = None
            else:
                control = None
                chips = []
                vertical = len(field["options"]) > 2 or sum(map(len, field["options"])) > 42
                wrap = QVBoxLayout() if vertical else QHBoxLayout()
                wrap.setSpacing(6)
                for index, option in enumerate(field["options"]):
                    chip = self.action(option)
                    if field.get("descriptions"):
                        description = field["descriptions"][index]
                        chip.setToolTip(description)
                        chip.setAccessibleDescription(description)
                    chip.setCheckable(True)
                    chip.setProperty("chip", True)
                    chip.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
                    chip.setAccessibleName(option)
                    if kind == "single":
                        chip.clicked.connect(lambda _c, c=chip, group=chips: self.choose(c, group))
                        if len(question["fields"]) == 1 and field["required"]:
                            chip.clicked.connect(lambda _c: self.send())  # one tap answers it
                    chips.append(chip)
                    wrap.addWidget(chip)
                wrap.addStretch()
                layout.addLayout(wrap)
                control = QLineEdit()  # their own answer, whatever the options are
                control.setMaxLength(4000)
                control.setPlaceholderText("Or type your own")
                control.setAccessibleName("Your own answer for " + field["label"])
                control.setMinimumHeight(32)
                control.returnPressed.connect(self.advance)
                layout.addWidget(control)
            self.inputs.append((field, control, chips))
        actions = QHBoxLayout()
        self.previous = self.action("Previous")
        self.previous.clicked.connect(lambda: self.show_page(self.index - 1))
        self.next_button = self.action("Next", primary=True)
        self.next_button.clicked.connect(self.advance)
        self.skip = self.action("Skip")
        self.skip.clicked.connect(self.skip_field)
        for button in (self.previous, self.skip, self.next_button):
            actions.addWidget(button)
        self.send_button = self.action("Send answer", primary=True)
        self.send_button.clicked.connect(self.send)
        actions.addWidget(self.send_button)
        actions.addStretch()
        self.body.addLayout(actions)
        self.note = QLabel("")
        self.note.setProperty("role", "muted")
        self.note.setWordWrap(True)
        self.note.hide()
        self.body.addWidget(self.note)

        self.show_page(0)

    def show_page(self, index):
        self.index = index
        self.note.hide()
        last = index == len(self.pages) - 1
        for i, page in enumerate(self.pages):
            page.setVisible(i == index)
        if len(self.pages) > 1:
            self.header.setText(f"Question {index + 1} of {len(self.pages)}")
        self.previous.setVisible(index > 0)
        self.skip.setVisible(not last and not self.inputs[index][0]["required"])
        self.next_button.setVisible(not last)
        self.send_button.setVisible(last)
        if self.isVisible():
            self.inputs[index][1].setFocus()
        self.changed.emit()

    def retry_answer(self, reason):
        self.resolved = False
        for _, control, chips in self.inputs:
            for widget in [control, *(chips or [])]:
                widget.setEnabled(True)
        self.show_page(self.index)
        self.note.setText(reason)
        self.note.show()

    def skip_field(self):
        _, control, chips = self.inputs[self.index]
        control.clear()
        for chip in chips or []:
            chip.setChecked(False)
        self.advance()

    def advance(self):
        if self.resolved:
            return
        if self.index == len(self.pages) - 1:
            self.send()
            return
        field, control, chips = self.inputs[self.index]
        if (
            field["required"]
            and not control.text().strip()
            and not any(chip.isChecked() for chip in chips or [])
        ):
            self.note.setText("Choose or type an answer to continue.")
            self.note.show()
            return
        self.show_page(self.index + 1)

    @staticmethod
    def choose(chip, group):
        for other in group:
            other.setChecked(other is chip and chip.isChecked())

    def answers(self):
        result = []
        for field, control, chips in self.inputs:
            typed = control.text().strip()
            if field["type"] == "text":
                value = typed
            elif field["type"] == "single":  # what they typed replaces the picked option
                value = typed or next((c.text() for c in chips if c.isChecked()), None)
            else:
                value = [c.text() for c in chips if c.isChecked()] + ([typed] if typed else [])
            if not value and field["required"]:
                return None
            result.append({"label": field["label"], "answer": value})
        return result

    def send(self):
        if self.resolved:
            return
        answers = self.answers()
        if answers is None:
            self.note.setText("Choose or type an answer for each required question.")
            self.note.show()
            return
        self.resolved = True
        for _, control, chips in self.inputs:
            for widget in [control, *(chips or [])]:
                widget.setEnabled(False)
        for button in (self.previous, self.skip, self.next_button):
            button.hide()
        self.send_button.hide()
        self.note.setText("Answer sent. Continuing…")
        self.note.show()
        self.submitted.emit(answers)

    def focus_first(self):
        for _, control, chips in self.inputs:
            target = control or (chips[0] if chips else None)
            if target:
                target.setFocus()
                return


class StepSummary(QWidget):
    """What the agent did, kept with its answer. Collapsed until asked for."""

    changed = Signal()

    def __init__(self, steps, parent=None, updates=()):
        super().__init__(parent)
        done = [s for s in steps if s["state"] in {"done", "failed", "unverified"}]
        incomplete = any(s["state"] == "unverified" for s in done)
        failed = any(s["state"] == "failed" for s in done)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        count = len(done)
        self.toggle = QToolButton()
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.toggle.setCheckable(True)
        self.toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle.setStyleSheet("border: none; background: transparent; padding: 2px 0;")
        plural = "s" if count != 1 else ""
        outcome = "with an issue" if failed else "recorded" if incomplete else "completed"
        self.title = f"{count} step{plural} {outcome}" if count else "What the agent said"
        self.toggle.setAccessibleName("Agent steps · " + self.title)
        self.list = StepChecklist()
        self.list.steps = [dict(s, commands=[dict(c) for c in s["commands"]]) for s in done]
        self.list.flow = "summary"
        self.list.column.setContentsMargins(0, 2, 0, 2)
        self.list.column.setSpacing(SUMMARY_GAP)
        self.list.rebuild()
        self.list.changed.connect(self.changed)
        self.list.setVisible(False)
        self.toggle.toggled.connect(self.expand)
        column.addWidget(self.toggle)
        column.addWidget(self.list)
        told = narration.story(updates)  # what the agent told the person as it went, once each
        self.said = QLabel(
            "".join(
                f'<p style="{UPDATE_STYLE} margin-bottom:{STORY_GAP}px">{narration.rich(line)}</p>'
                for line in told
            )
        )
        self.said.setWordWrap(True)
        self.said.setTextFormat(Qt.TextFormat.RichText)
        self.said.setProperty("role", "muted")
        self.said.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.said.setAccessibleName("What the agent said while it worked")
        self.has_story = bool(told)
        self.said.setVisible(False)
        column.addWidget(self.said)
        self.expand(False)

    def expand(self, expanded):
        from aedrova.desktop.icons import icon

        color = self.palette().color(QPalette.ColorRole.Text).name()
        self.toggle.setIcon(icon("chevron" if expanded else "chevron_right", color))
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setText(self.title)
        self.list.setVisible(expanded)
        self.said.setVisible(expanded and self.has_story)
        # Open, the story ends with room before the answer; folded, it stays one quiet line.
        self.layout().setContentsMargins(0, 0, 0, STORY_END if expanded else 0)
        self.changed.emit()


def changed_line(count, added, removed):
    return f"{count} file{'s' if count != 1 else ''} changed  +{added} −{removed}"


class DeliveryCard(QFrame):
    """Ship a finished build from the conversation: review, apply, open a pull request.

    It drives the same guarded review flow as the Review dialog. Each step shows its exact
    scope here and needs its own click, and applying and publishing stay separate.
    """

    changed = Signal()

    def event(self, event):
        result = super().event(event)
        announce_layout(self, event)
        return result

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "buttons"):
            direction = self.buttons.Direction
            self.buttons.setDirection(
                direction.TopToBottom if self.width() < 540 else direction.LeftToRight
            )

    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.mode = "loading"
        self.setObjectName("AgentCardPanel")
        self.setAccessibleName("Deliver this build")
        column = QVBoxLayout(self)
        column.setContentsMargins(14, 12, 14, 12)
        column.setSpacing(9)
        self.headline = QLabel("Reading the changes…")
        self.headline.setStyleSheet("font-weight: 600;")
        self.headline.setWordWrap(True)
        column.addWidget(self.headline)
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setProperty("role", "muted")
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail.hide()
        column.addWidget(self.detail)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        self.review_button = Card.action("Review changes")
        self.apply_button = Card.action("Apply to project", primary=True)
        self.pr_button = Card.action("Open pull request")
        self.confirm_button = Card.action("", primary=True)
        self.cancel_button = Card.action("Cancel")
        self.link_button = Card.action("Open on GitHub", primary=True)
        for control in (
            self.review_button,
            self.apply_button,
            self.pr_button,
            self.confirm_button,
            self.cancel_button,
            self.link_button,
        ):
            self.buttons.addWidget(control)
        self.buttons.addStretch()
        column.addLayout(self.buttons)
        self.review_button.clicked.connect(self.open_review)
        self.apply_button.clicked.connect(self.ask_apply)
        self.pr_button.clicked.connect(self.ask_pull_request)
        self.confirm_button.clicked.connect(self.confirm)
        self.cancel_button.clicked.connect(self.reset)
        self.link_button.clicked.connect(self.open_link)
        self.url = ""
        self.applied = False
        self.counting = None
        self.show_buttons()
        dialog.state.connect(self.on_state)
        if dialog.review is not None:
            self.on_state("loaded", dialog.review)

    # -- helpers -------------------------------------------------------------
    def show_buttons(self, *names):
        controls = {
            "review": self.review_button,
            "apply": self.apply_button,
            "pr": self.pr_button,
            "confirm": self.confirm_button,
            "cancel": self.cancel_button,
            "link": self.link_button,
        }
        for name, control in controls.items():
            control.setVisible(name in names)

    def say(self, headline, detail=""):
        if self.counting is not None:
            self.counting.stop()  # a newer message wins over the count
        self.headline.setAccessibleName(headline)
        self.headline.setText(headline)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))

    def idle_buttons(self):
        names = ["review"]
        if not self.applied:
            names.append("apply")
        if not self.url:
            names.append("pr")
        self.show_buttons(*names)

    def reset(self):
        self.mode = "ready"
        review = self.dialog.review
        if review is not None:
            self.on_state("loaded", review, keep=True)

    def arrive(self, count, added, removed):
        """The build is ready: the card settles in and its numbers count up, once."""
        self.counting = QVariantAnimation(self)
        if reduced_motion():
            motion.fade_in(self)
            return
        self.counting.setDuration(COUNT_MS)
        self.counting.setStartValue(0.0)
        self.counting.setEndValue(1.0)
        self.counting.setEasingCurve(motion.ease_out())
        self.counting.valueChanged.connect(
            lambda t: self.headline.setText(
                changed_line(max(1, round(count * t)), round(added * t), round(removed * t))
            )
        )
        motion.rise_in(self, COUNT_MS)
        self.headline.setText(changed_line(1, 0, 0))
        self.counting.start()

    # -- dialog events -------------------------------------------------------
    def on_state(self, kind, payload, *, keep=False):
        if kind == "loaded":
            review = payload
            count = len(review.changes)
            if not count:
                self.say("This build made no changes to your project.")
                self.show_buttons()
                return
            added = sum(c.line_counts()[0] or 0 for c in review.changes)
            removed = sum(c.line_counts()[1] or 0 for c in review.changes)
            self.mode = "ready"
            self.say(
                changed_line(count, added, removed),
                "Ready for your review. Nothing has touched your project yet.",
            )
            self.idle_buttons()
            if not keep and self.counting is None:
                self.arrive(count, added, removed)
        elif kind == "applied":
            self.applied = True
            self.mode = "ready"
            self.say("Applied to your project.", "A recovery copy was kept. Nothing was pushed.")
            self.idle_buttons()
        elif kind == "needs_repository":
            self.mode = "ready"
            self.say("Connect a GitHub repository first.", "Then open the pull request again.")
            self.confirm_button.setText("Connect a repository…")
            self.mode = "connect"
            self.show_buttons("confirm", "cancel")
        elif kind == "prepared":
            self.mode = "publish"
            self.say("Create this draft pull request?", self.dialog.scope.text())
            self.confirm_button.setText("Create draft pull request")
            self.show_buttons("confirm", "cancel")
        elif kind == "published":
            self.mode = "done"
            self.url = payload.get("url", "")
            self.say(payload.get("message", "Published."), self.url)
            self.show_buttons("review", "link")
        elif kind == "error":
            self.mode = "ready"
            self.say("That did not complete.", str(payload))
            self.idle_buttons()

    # -- actions -------------------------------------------------------------
    def open_review(self):
        self.dialog.studio.open_review_panel()

    def ask_apply(self):
        review = self.dialog.review
        if not review or not review.changes:
            return
        self.mode = "apply"
        self.say(
            f"Apply {len(review.changes)} file change{'s' if len(review.changes) != 1 else ''} "
            "to your project?",
            f"{review.source}\nExisting edits to these files block applying. A recovery copy "
            "is kept. This does not stage, commit or push anything.",
        )
        self.confirm_button.setText("Apply changes")
        self.show_buttons("confirm", "cancel")

    def ask_pull_request(self):
        self.mode = "preparing"
        self.say("Checking the repository…", "")
        self.show_buttons()
        self.dialog.prepare()

    def confirm(self):
        mode = self.mode
        if mode == "apply":
            self.say("Applying…")
            self.show_buttons()
            self.dialog.apply(confirmed=True)
        elif mode == "publish":
            self.say("Creating the draft pull request…")
            self.show_buttons()
            self.dialog.publish(confirmed=True)
        elif mode == "connect":
            self.dialog.open_project_connection()

    def open_link(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        if self.url.startswith("https://"):
            QDesktopServices.openUrl(QUrl(self.url))


class ShotsStrip(QFrame):
    """Pictures the agent took of the running app. Click one to open it full size."""

    THUMB = 168

    def __init__(self, paths):
        super().__init__()
        self.paths = [str(p) for p in paths][:8]
        self.setObjectName("AgentShots")
        self.setAccessibleName("Screenshots of the running app")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(8)
        for index, path in enumerate(self.paths, 1):
            thumb = QToolButton()
            thumb.setAutoRaise(True)
            thumb.setCursor(Qt.CursorShape.PointingHandCursor)
            thumb.setToolTip("Open this screenshot")
            thumb.setAccessibleName(f"Screenshot {index} of {len(self.paths)}. Open full size.")
            pixmap = QPixmap(path)
            if pixmap.isNull():
                thumb.setText("Screenshot")
            else:
                scaled = pixmap.scaledToWidth(
                    self.THUMB, Qt.TransformationMode.SmoothTransformation
                )
                thumb.setIcon(QIcon(scaled))
                thumb.setIconSize(scaled.size())
            thumb.clicked.connect(lambda _c=False, target=path: self.open(target))
            row.addWidget(thumb)
        row.addStretch()

    def open(self, path):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def showEvent(self, event):  # noqa: N802
        first = not getattr(self, "shown_once", False)
        self.shown_once = True
        super().showEvent(event)
        if first:
            motion.fade_in(self) if reduced_motion() else motion.rise_in(self)


@owns_signals()
class GitAction(QRunnable):
    """One approved git step, run off the interface thread."""

    class Signals(QObject):
        done = Signal(str, object)
        failed = Signal(str, str)

    def __init__(self, run, action, message):
        super().__init__()
        self.git_run, self.action, self.message = run, action, message
        self.signals = GitAction.Signals()

    def run(self):
        from aedrova.agents import branch

        try:
            result = branch.act(self.git_run, self.action, self.message)
        except ValueError as exc:
            self.signals.failed.emit(self.action, str(exc))
        except Exception:
            self.signals.failed.emit(self.action, "Git could not finish that step.")
        else:
            self.signals.done.emit(self.action, result)


class BranchCard(QFrame):
    """What the agent left on its branch, and the next steps the person can approve.

    Aedrova already did whatever the agent allowance permits. Every step shown here is
    something still waiting for a click. Undo deletes only the agent's branch.
    """

    changed = Signal()

    def event(self, event):
        result = super().event(event)
        announce_layout(self, event)
        return result

    def __init__(self, outcome):
        super().__init__()
        self.git_run = outcome["branch_run"]
        self.message = outcome.get("commit_message", "Aedrova changes")
        self.committed = bool(outcome.get("commit"))
        self.pushed = bool(outcome.get("pushed"))
        self.url = outcome.get("pull_request_url") or ""
        self.wants = set(outcome.get("needs_approval", ()))
        self.stats = outcome.get("summary", (0, 0, 0))
        self.mode = "ready"
        self.problem = "; ".join(outcome.get("problems", ()))
        self.undone = False
        self.setObjectName("AgentCardPanel")
        self.setAccessibleName("Agent branch")
        column = QVBoxLayout(self)
        column.setContentsMargins(14, 12, 14, 12)
        column.setSpacing(9)
        self.headline = QLabel("")
        self.headline.setStyleSheet("font-weight: 600;")
        self.headline.setWordWrap(True)
        self.headline.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addWidget(self.headline)
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setProperty("role", "muted")
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addWidget(self.detail)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        self.commit_button = Card.action("Commit", primary=True)
        self.push_button = Card.action("Push branch")
        self.pr_button = Card.action("Push and open pull request", primary=True)
        self.link_button = Card.action("Open on GitHub", primary=True)
        self.undo_button = Card.action("Undo")
        self.confirm_button = Card.action("Delete branch", primary=True)
        self.keep_button = Card.action("Keep it")
        self.controls = {
            "commit": self.commit_button,
            "push": self.push_button,
            "pull_request": self.pr_button,
            "link": self.link_button,
            "undo": self.undo_button,
            "confirm": self.confirm_button,
            "keep": self.keep_button,
        }
        for control in self.controls.values():
            self.buttons.addWidget(control)
        self.buttons.addStretch()
        column.addLayout(self.buttons)
        self.commit_button.clicked.connect(lambda: self.run_action("commit"))
        self.push_button.clicked.connect(lambda: self.run_action("push"))
        self.pr_button.clicked.connect(lambda: self.run_action("pull_request"))
        self.link_button.clicked.connect(self.open_link)
        self.undo_button.clicked.connect(self.ask_undo)
        self.confirm_button.clicked.connect(self.undo)
        self.keep_button.clicked.connect(self.refresh)
        self.refresh()

    # -- state ---------------------------------------------------------------
    def counts(self):
        files, added, removed = self.stats
        base = f"based on {self.git_run.base_branch}"
        return f"{changed_line(files, added, removed)} · {base}" if files else base

    def show_buttons(self, *names):
        for name, control in self.controls.items():
            control.setVisible(name in names)

    def available(self):
        """The buttons that make sense now, in the order a person would take the steps."""
        if self.undone:
            return []
        names = []
        if not self.committed:
            names.append("commit")
        elif not self.pushed:
            names.append("push")
            names.append("pull_request")
        elif not self.url and "pull_request" in self.wants:
            names.append("pull_request")
        if self.url:
            names.append("link")
        if not self.pushed:
            names.append("undo")
        return names

    def refresh(self):
        self.mode = "ready"
        branch = self.git_run.branch
        if self.undone:
            self.headline.setText(f"Deleted {branch}")
            self.detail.setText(f"You are back on {self.git_run.base_branch}.")
        elif self.url:
            self.headline.setText("Pull request opened")
            self.detail.setText(f"{self.url}\n{branch}")
        elif self.pushed:
            self.headline.setText(f"Pushed {branch}")
            self.detail.setText(self.counts())
        elif self.committed:
            self.headline.setText(f"Committed on {branch}")
            self.detail.setText(self.counts())
        else:
            self.headline.setText(f"Changes are on {branch}")
            self.detail.setText(self.counts() + "\nNothing is committed yet.")
        if self.problem:
            self.detail.setText(self.detail.text() + "\n" + self.problem)
        self.headline.setAccessibleName(self.headline.text())
        self.show_buttons(*self.available())

    def busy(self, text):
        self.mode = "busy"
        self.headline.setText(text)
        self.problem = ""
        self.show_buttons()

    # -- actions ---------------------------------------------------------------
    def run_action(self, action):
        if self.mode != "ready":
            return
        self.busy(
            {
                "commit": "Committing…",
                "push": "Pushing…",
                "pull_request": "Pushing and opening the pull request…",
            }[action]
        )
        job = GitAction(self.git_run, action, self.message)
        job.signals.done.connect(self.finished)
        job.signals.failed.connect(self.failed)
        self.job = job  # the signals live as long as the card
        QThreadPool.globalInstance().start(job)

    def finished(self, action, result):
        if action == "commit":
            self.committed = True
        if result.get("pushed"):
            self.pushed = True
        if result.get("pull_request_url"):
            self.url = result["pull_request_url"]
        from aedrova.agents import branch

        try:
            self.stats = branch.summary(self.git_run)
        except ValueError:
            pass
        self.refresh()

    def failed(self, action, reason):
        self.problem = reason
        self.refresh()

    def ask_undo(self):
        self.mode = "confirm"
        self.headline.setText(f"Delete {self.git_run.branch}?")
        self.detail.setText(
            f"This removes the agent's changes. Your files on {self.git_run.base_branch} stay "
            "as they were."
        )
        self.show_buttons("confirm", "keep")

    def undo(self):
        from aedrova.agents import branch

        try:
            branch.undo(self.git_run)
        except ValueError as exc:
            self.problem = str(exc)
            self.refresh()
            return
        self.undone = True
        self.refresh()

    def open_link(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        if self.url.startswith("https://"):
            QDesktopServices.openUrl(QUrl(self.url))

    def showEvent(self, event):  # noqa: N802
        first = not getattr(self, "shown_once", False)
        self.shown_once = True
        super().showEvent(event)
        if first:
            motion.fade_in(self) if reduced_motion() else motion.rise_in(self)


def wrapped(text, width):
    """A button label broken into lines that fit: Qt buttons never wrap their own text."""
    from PySide6.QtGui import QFontMetrics

    from aedrova.desktop.materials import system_font

    metrics, lines = QFontMetrics(system_font(14)), [""]
    for word in text.split():
        joined = (lines[-1] + " " + word).strip()
        if lines[-1] and metrics.horizontalAdvance(joined) > width:
            lines.append(word)
        else:
            lines[-1] = joined
    return "\n".join(lines).replace("&", "&&")


class ChoiceCard(QFrame):
    """Suggested next steps as buttons, with a text box for anything else."""

    chosen = Signal(str, bool)  # text, free-form
    MAX_WIDTH = 560  # answers read as a column beside the reply, not a bar across the window

    def __init__(self, options):
        super().__init__()
        self.setObjectName("AgentChoices")
        self.setAccessibleName("Choose how to continue")
        self.done = False
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 6, 0, 2)
        column.setSpacing(7)
        self.buttons = []
        for option in options:
            button = Card.action(wrapped(option, self.MAX_WIDTH - 40))
            button.setProperty("choice", True)
            button.setToolTip(option)
            button.setAccessibleName(option)
            button.setMinimumHeight(38)
            button.setStyleSheet("text-align: left; padding: 8px 14px;")
            button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            button.setMaximumWidth(self.MAX_WIDTH)
            button.clicked.connect(lambda _c=False, text=option: self.pick(text, False))
            column.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
            self.buttons.append(button)
        own = QWidget()
        own.setMaximumWidth(self.MAX_WIDTH)
        row = QHBoxLayout(own)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Or tell Aedrova what you’d like instead…")
        self.input.setMaxLength(2000)
        self.input.setMinimumHeight(36)
        self.input.setAccessibleName("Your own answer")
        self.input.returnPressed.connect(self.send)
        self.send_button = Card.action("Send", primary=True)
        self.send_button.setMinimumHeight(36)
        self.send_button.clicked.connect(self.send)
        row.addWidget(self.input, 1)
        row.addWidget(self.send_button)
        column.addWidget(own)

    def send(self):
        text = self.input.text().strip()
        if text:
            self.pick(text, True)

    def pick(self, text, free):
        if self.done:
            return
        self.done = True
        for control in (*self.buttons, self.input, self.send_button):
            control.setEnabled(False)
        self.input.clear()
        self.chosen.emit(text, free)
