"""A Bud's contextual right rail: Activity, Files and Customize beside the conversation.

Everything shown is read from `source`, a small object the chat supplies. The rail never
invents work: an empty list says so, a failed load says so with a retry, and a control
appears only when the source supports it.

source.activity()        -> list of task dicts (see `activity_item`)
source.detail(item_id)   -> {"task": ..., "steps": [...]} or None when unsupported
source.profile()         -> {"text", "style", "can_edit"} or None when unsupported
source.save_profile(text)-> the saved profile, raises on failure
source.connections       -> the Bud's connection rows (name, provider, status)
"""

from datetime import UTC, datetime
from types import SimpleNamespace

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop.bud_task_view import Call, state_text
from aedrova.dots.tasks import TERMINAL

WIDTH = 340
INSTRUCTION_LIMIT = 600  # the service's own limit on responsibilities
EXAMPLES = (
    "Keep the release on track and review every pull request.",
    "Draft a short weekly update from what the team shipped.",
    "Watch competitor pricing and tell me when it changes.",
)
TABS = ("Activity", "Files", "Customize")


def one_line(text):
    return " ".join(str(text or "").split())


def shortened(text, limit):
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def moment(value):
    """Epoch seconds or ISO text as a local datetime, else None."""
    try:
        if isinstance(value, bool) or value in (None, ""):
            return None
        if isinstance(value, int | float):
            stamp = datetime.fromtimestamp(value, tz=UTC)
        else:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=UTC)
        return stamp.astimezone()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def clock(stamp):
    return stamp.strftime("%I:%M %p").lstrip("0")


def day_heading(stamp, now=None):
    now = now or datetime.now().astimezone()
    days = (now.date() - stamp.date()).days
    if days == 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    return stamp.strftime("%b %d").replace(" 0", " ")


def kind_of(state):
    """The one word that picks an icon and colour for a task state."""
    if state == "completed":
        return "done"
    if state == "failed":
        return "failed"
    if state == "cancelled":
        return "stopped"
    if state in ("awaiting_approval", "blocked", "waiting_for_app", "waiting_for_children"):
        return "waiting"
    return "working"


def activity_item(task):
    """One Activity row from a task: title, status line, summary, when. Nothing is invented."""
    title = one_line(task.get("title") or task.get("request")) or "Untitled task"
    state = task.get("state")
    status = state_text(state, task.get("error")) or "Working on it"
    summary = one_line(task.get("summary") or task.get("handoff_note") or "")
    return {
        "id": task.get("id"),
        "title": shortened(title, 90),
        "kind": kind_of(state),
        "status": status,
        "summary": shortened(summary, 140),
        "when": moment(task.get("updated") or task.get("created")),
        "task": task,
    }


def grouped(items, now=None):
    """Items newest first, under one heading per day."""
    dated = sorted(items, key=lambda i: i["when"] or datetime.min.replace(tzinfo=UTC), reverse=True)
    groups, last = [], None
    for item in dated:
        heading = day_heading(item["when"], now) if item["when"] else "Earlier"
        if heading != last:
            groups.append((heading, []))
            last = heading
        groups[-1][1].append(item)
    return groups


def timeline(detail):
    """The task's own timestamped steps, oldest first, ending with its real current state."""
    task = detail.get("task") or {}
    rows = []
    created = moment(task.get("created"))
    if created:
        rows.append((created, "Task started", "done"))
    for step in detail.get("steps") or []:
        if not isinstance(step, dict):
            continue
        text = one_line(step.get("summary") or step.get("tool"))
        if not text:
            continue
        state = {"done": "done", "failed": "failed"}.get(step.get("state"), "working")
        rows.append(
            (
                moment(step.get("finished") or step.get("updated") or step.get("created")),
                shortened(text, 160),
                state,
            )
        )
    state = task.get("state")
    final = state_text(state, task.get("error"))
    if final:
        rows.append(
            (moment(task.get("updated")) if state in TERMINAL else None, final, kind_of(state))
        )
    return rows


class Skeleton(QFrame):
    """Quiet placeholder rows while a section loads."""

    def __init__(self, rows=3):
        super().__init__()
        self.setObjectName("RailSkeleton")
        self.setAccessibleName("Loading")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 8, 0, 8)
        column.setSpacing(14)
        for _ in range(rows):
            for width in (190, 120):
                bar = QFrame()
                bar.setObjectName("RailBar")
                bar.setFixedSize(width, 10)
                column.addWidget(bar)


class BudRail(QFrame):
    closed = Signal()
    configure_requested = Signal()

    def __init__(self, chat, source):
        super().__init__(chat)
        self.chat, self.source = chat, source
        self.bud = chat.bud
        self.dead, self.jobs = False, []
        self.setObjectName("BudRail")
        self.setFixedWidth(WIDTH)
        self.setAccessibleName(self.bud["name"] + " profile")
        self.reduced = bool(getattr(chat.host, "reduced_motion", False))
        self.restyle()
        column = QVBoxLayout(self)
        column.setContentsMargins(18, 14, 14, 14)
        column.setSpacing(12)

        top = QHBoxLayout()
        self.back = self.tool("‹", "Back to activity")
        self.back.hide()
        self.back.clicked.connect(self.show_list)
        self.heading = QLabel(self.bud["name"])
        self.heading.setObjectName("RailTitle")
        self.heading.setTextFormat(Qt.PlainText)
        close = self.tool("×", "Close " + self.bud["name"] + " profile")
        close.clicked.connect(self.close_rail)
        top.addWidget(self.back)
        self.portrait = self.avatar(48)
        top.addWidget(self.portrait)
        top.addWidget(self.heading, 1)
        top.addWidget(close)
        column.addLayout(top)

        tabs = QHBoxLayout()
        tabs.setSpacing(4)
        self.group = QButtonGroup(self)
        self.tabs = {}
        for index, name in enumerate(TABS):
            tab = QPushButton(name)
            tab.setObjectName("RailTab")
            tab.setCheckable(True)
            tab.setAutoDefault(False)
            tab.setCursor(Qt.PointingHandCursor)
            tab.setAccessibleName(name + " tab")
            self.group.addButton(tab, index)
            tabs.addWidget(tab)
            self.tabs[name] = tab
        tabs.addStretch()
        column.addLayout(tabs)
        self.group.idClicked.connect(self.choose)

        self.pages = QStackedWidget()
        column.addWidget(self.pages, 1)
        self.pages.addWidget(self.build_activity())
        self.pages.addWidget(self.build_files())
        self.pages.addWidget(self.build_customize())
        self.tabs["Activity"].setChecked(True)
        self.loaded = {"activity": False, "customize": False}
        self.choose(0)

    # Pieces ----------------------------------------------------------------

    def tool(self, text, name):
        button = QPushButton(text)
        button.setObjectName("RailTool")
        button.setFixedSize(28, 28)
        button.setAutoDefault(False)
        button.setCursor(Qt.PointingHandCursor)
        button.setAccessibleName(name)
        button.setToolTip(name)
        return button

    def avatar(self, size):
        if self.bud.get("portrait"):
            from aedrova.desktop.bud_conversation import icon

            return icon(self.bud, size)
        from PySide6.QtGui import QIcon

        from aedrova.desktop.bud_art import appearance, sprite

        label = QLabel()
        label.setPixmap(
            QIcon(sprite(appearance(self.bud), str(self.bud.get("color", "")))).pixmap(size, size)
        )
        label.setFixedSize(size, size)
        label.setAccessibleName(self.bud["name"])
        return label

    def note(self, text, name=""):
        label = QLabel(text)
        label.setObjectName("RailNote")
        label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        label.setTextFormat(Qt.PlainText)
        if name:
            label.setAccessibleName(name)
        return label

    def scroller(self):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("RailBody")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignTop)
        area.setWidget(body)
        return area, layout

    def clear(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self.clear(item.layout())

    def build_activity(self):
        self.activity_pages = QStackedWidget()
        area, self.activity_rows = self.scroller()
        self.activity_pages.addWidget(area)
        area, self.detail_rows = self.scroller()
        self.activity_pages.addWidget(area)
        return self.activity_pages

    def build_files(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignTop)
        layout.setContentsMargins(0, 24, 0, 0)
        title = QLabel("No files yet")
        title.setObjectName("RailEmptyTitle")
        title.setAlignment(Qt.AlignHCenter)
        layout.addWidget(title)
        text = self.note(
            "Files " + self.bud["name"] + " creates will appear here. Nothing has been made yet."
        )
        text.setAlignment(Qt.AlignHCenter)
        layout.addWidget(text)
        return page

    def build_customize(self):
        self.custom_pages = QStackedWidget()
        area, self.custom_rows = self.scroller()
        self.custom_pages.addWidget(area)
        self.custom_pages.addWidget(self.build_instructions())
        self.editor_area = None
        return self.custom_pages

    def build_instructions(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        title = QLabel("Instructions")
        title.setObjectName("RailSection")
        layout.addWidget(title)
        layout.addWidget(
            self.note(
                "Tell " + self.bud["name"] + " what it is responsible for. It reads this "
                "before every task. Sending, publishing, deleting and money always ask."
            )
        )
        self.editor = QPlainTextEdit()
        self.editor.setObjectName("RailEditor")
        self.editor.setAccessibleName("Instructions for " + self.bud["name"])
        self.editor.setPlaceholderText("For example: " + EXAMPLES[0].rstrip(".").lower())
        self.editor.setTabChangesFocus(True)
        self.editor.setMinimumHeight(120)
        self.editor.textChanged.connect(self.counted)
        layout.addWidget(self.editor, 1)
        self.count = QLabel("")
        self.count.setObjectName("RailCount")
        layout.addWidget(self.count)
        for text in EXAMPLES:
            chip = QPushButton(shortened(text, 44))
            chip.setObjectName("RailChip")
            chip.setAutoDefault(False)
            chip.setToolTip("Use this example: " + text)
            chip.setAccessibleName("Example: " + text)
            chip.clicked.connect(lambda _=False, t=text: self.editor.setPlainText(t))
            layout.addWidget(chip)
        self.instruction_status = self.note("")
        layout.addWidget(self.instruction_status)
        row = QHBoxLayout()
        self.cancel = QPushButton("Cancel")
        self.cancel.setObjectName("RailGhost")
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.show_customize)
        self.save = QPushButton("Save")
        self.save.setObjectName("RailPrimary")
        self.save.setAutoDefault(False)
        self.save.clicked.connect(self.save_instructions)
        row.addStretch()
        row.addWidget(self.cancel)
        row.addWidget(self.save)
        layout.addLayout(row)
        return page

    # Navigation ------------------------------------------------------------

    def choose(self, index):
        self.pages.setCurrentIndex(index)
        self.back.setVisible(False)
        self.heading.setText(self.bud["name"])
        if index == 0:
            self.show_list()
            if not self.loaded["activity"]:
                self.load_activity()
        elif index == 2:
            self.show_customize()
            if not self.loaded["customize"]:
                self.load_customize()

    def open_tab(self, name):
        self.tabs[name].setChecked(True)
        self.choose(TABS.index(name))

    def show_list(self):
        self.activity_pages.setCurrentIndex(0)
        self.back.hide()
        self.heading.setText(self.bud["name"])

    def show_customize(self):
        self.custom_pages.setCurrentIndex(0)
        self.back.hide()
        self.heading.setText(self.bud["name"])

    def close_rail(self):
        self.closed.emit()

    # Background work -------------------------------------------------------

    def run(self, operation, done):
        call = Call(operation)
        self.jobs.append(call)

        def finished(result):
            if call in self.jobs:
                self.jobs.remove(call)
            if not self.dead:
                done(result)

        call.signals.result.connect(finished)
        QThreadPool.globalInstance().start(call)

    def shutdown(self):
        self.dead = True

    # Activity --------------------------------------------------------------

    def load_activity(self):
        self.clear(self.activity_rows)
        self.activity_rows.addWidget(Skeleton())
        self.activity_state = "loading"

        def done(result):
            self.loaded["activity"] = "error" not in result
            if "error" in result:
                self.activity_state = "error"
                self.show_failure(self.activity_rows, "Couldn’t load activity.", self.load_activity)
                return
            items = [activity_item(t) for t in result["value"] if isinstance(t, dict)]
            self.show_activity(items)

        self.run(self.source.activity, done)

    def show_failure(self, layout, text, retry):
        self.clear(layout)
        layout.addWidget(self.note(text))
        button = QPushButton("Try again")
        button.setObjectName("RailGhost")
        button.setAutoDefault(False)
        button.clicked.connect(retry)
        layout.addWidget(button, 0, Qt.AlignLeft)

    def show_activity(self, items):
        self.items = items
        self.activity_state = "ready" if items else "empty"
        self.clear(self.activity_rows)
        if not items:
            title = QLabel("No activity yet")
            title.setObjectName("RailEmptyTitle")
            title.setAlignment(Qt.AlignHCenter)
            self.activity_rows.addSpacing(24)
            self.activity_rows.addWidget(title)
            text = self.note(
                "Work " + self.bud["name"] + " starts will show up here, with what it did "
                "and whether it needs you."
            )
            text.setAlignment(Qt.AlignHCenter)
            self.activity_rows.addWidget(text)
            return
        for heading, group in grouped(items):
            label = QLabel(heading)
            label.setObjectName("RailSection")
            self.activity_rows.addWidget(label)
            for item in group:
                self.activity_rows.addWidget(self.row(item))

    def row(self, item):
        row = QPushButton()
        row.setObjectName("RailRow")
        row.setAutoDefault(False)
        row.setCursor(Qt.PointingHandCursor)
        row.setProperty("kind", item["kind"])
        when = clock(item["when"]) if item["when"] else ""
        row.setAccessibleName(f"{item['title']}, {item['status']}")
        row.setAccessibleDescription(item["summary"])
        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(10)
        mark = QLabel(
            {"done": "✓", "failed": "!", "stopped": "■", "waiting": "…"}.get(item["kind"], "●")
        )
        mark.setObjectName("RailMark")
        mark.setProperty("kind", item["kind"])
        mark.setFixedSize(24, 24)
        mark.setAlignment(Qt.AlignCenter)
        mark.setAttribute(Qt.WA_TransparentForMouseEvents)
        text = QVBoxLayout()
        text.setSpacing(1)
        title = QLabel(item["title"])
        title.setObjectName("RailRowTitle")
        title.setTextFormat(Qt.PlainText)
        status = QLabel(item["status"] + ("  ·  " + when if when else ""))
        status.setObjectName("RailRowStatus")
        status.setProperty("kind", item["kind"])
        status.setTextFormat(Qt.PlainText)
        text.addWidget(title)
        text.addWidget(status)
        if item["summary"]:
            summary = QLabel(item["summary"])
            summary.setObjectName("RailRowSummary")
            summary.setWordWrap(True)
            summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
            summary.setTextFormat(Qt.PlainText)
            text.addWidget(summary)
        for child in (title, status):
            child.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout.addWidget(mark, 0, Qt.AlignTop)
        layout.addLayout(text, 1)
        row.clicked.connect(lambda _=False, i=item: self.open_item(i))
        return row

    def open_item(self, item):
        self.activity_pages.setCurrentIndex(1)
        self.back.show()
        self.heading.setText("Task")
        self.clear(self.detail_rows)
        self.detail_rows.addWidget(Skeleton(2))
        self.current_item = item
        if not item.get("id"):
            self.show_detail(item, {"task": item["task"], "steps": []})
            return

        def done(result):
            if getattr(self, "current_item", None) is not item:
                return
            if "error" in result or not isinstance(result.get("value"), dict):
                # The list still holds the task's real state; show that and say details failed.
                self.show_detail(item, {"task": item["task"], "steps": []}, failed=True)
                return
            self.show_detail(item, result["value"])

        self.run(lambda: self.source.detail(item["id"]), done)

    def show_detail(self, item, detail, failed=False):
        task = detail.get("task") or item["task"]
        item = dict(item, **{k: v for k, v in activity_item(task).items() if k != "task"})
        self.clear(self.detail_rows)
        title = QLabel(item["title"])
        title.setObjectName("RailDetailTitle")
        title.setWordWrap(True)
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        title.setTextFormat(Qt.PlainText)
        title.setAccessibleName("Task title")
        self.detail_rows.addWidget(title)
        status = QLabel(item["status"])
        status.setObjectName("RailRowStatus")
        status.setProperty("kind", item["kind"])
        status.setAccessibleName("Task status")
        self.detail_rows.addWidget(status)
        description = one_line(task.get("request") or task.get("description"))
        if description and description != item["title"]:
            self.detail_rows.addWidget(self.note(shortened(description, 600), "Task description"))
        heading = QLabel("Progress")
        heading.setObjectName("RailSection")
        self.detail_rows.addWidget(heading)
        if failed:
            self.detail_rows.addWidget(self.note("Couldn’t load the step-by-step progress."))
        for stamp, text, kind in timeline(detail):
            self.detail_rows.addWidget(self.step(stamp, text, kind))

    def step(self, stamp, text, kind):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        rail = QVBoxLayout()
        dot = QLabel()
        dot.setObjectName("RailDot")
        dot.setProperty("kind", kind)
        dot.setFixedSize(10, 10)
        line = QFrame()
        line.setObjectName("RailLine")
        line.setFixedWidth(2)
        line.setMinimumHeight(14)
        rail.addWidget(dot, 0, Qt.AlignHCenter)
        rail.addWidget(line, 1, Qt.AlignHCenter)
        text_column = QVBoxLayout()
        text_column.setSpacing(1)
        body = QLabel(text)
        body.setWordWrap(True)
        body.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        body.setTextFormat(Qt.PlainText)
        body.setObjectName("RailRowTitle")
        text_column.addWidget(body)
        if stamp:
            when = QLabel(day_heading(stamp) + " " + clock(stamp))
            when.setObjectName("RailRowSummary")
            text_column.addWidget(when)
        layout.addLayout(rail)
        layout.addLayout(text_column, 1)
        row.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        return row

    # Customize -------------------------------------------------------------

    def load_customize(self):
        self.profile_data = None
        self.render_customize()
        self.run(self.source.profile, self.profile_loaded)

    def profile_loaded(self, result):
        self.loaded["customize"] = True
        value = result.get("value")
        if "error" in result:
            self.profile_failed = True
        elif isinstance(value, dict):
            self.profile_data, self.profile_failed = value, False
        else:
            self.profile_data, self.profile_failed = None, False
        self.render_customize()

    def render_customize(self):
        self.clear(self.custom_rows)
        rows = self.custom_rows
        name = self.bud["name"]
        # Identity: who this Bud is. Changing it uses the existing Configure screen.
        heading = QLabel("Character")
        heading.setObjectName("RailSection")
        rows.addWidget(heading)
        identity = QHBoxLayout()
        identity.addStretch()
        avatar = self.avatar(64)
        identity.addWidget(avatar)
        identity.addStretch()
        rows.addLayout(identity)
        label = QLabel(name)
        label.setObjectName("RailDetailTitle")
        label.setAlignment(Qt.AlignHCenter)
        label.setTextFormat(Qt.PlainText)
        rows.addWidget(label)
        personal = bool(self.bud.get("personal"))
        change = QPushButton("Change name, character or skills" if personal else "Edit character")
        change.setObjectName("RailGhost")
        change.setAutoDefault(False)
        change.setAccessibleName(
            ("Change name, character or skills for " if personal else "Edit character for ") + name
        )
        change.clicked.connect(self.configure_requested.emit if personal else self.edit_character)
        rows.addWidget(change)

        # Behaviour: instructions.
        rows.addSpacing(10)
        heading = QLabel("Instructions")
        heading.setObjectName("RailSection")
        rows.addWidget(heading)
        data = self.profile_data
        if getattr(self, "profile_failed", False):
            rows.addWidget(self.note("Couldn’t load instructions."))
            retry = QPushButton("Try again")
            retry.setObjectName("RailGhost")
            retry.setAutoDefault(False)
            retry.clicked.connect(self.load_customize)
            rows.addWidget(retry, 0, Qt.AlignLeft)
        elif not self.loaded["customize"]:
            rows.addWidget(Skeleton(1))
        elif data is None:
            rows.addWidget(self.note("Instructions aren’t available for this Bud yet."))
        else:
            text = str(data.get("text") or "").strip()
            rows.addWidget(
                self.note(
                    shortened(text, 220) if text else "No instructions yet.", "Current instructions"
                )
            )
            if data.get("can_edit"):
                edit = QPushButton("Edit instructions")
                edit.setObjectName("RailGhost")
                edit.setAutoDefault(False)
                edit.clicked.connect(self.edit_instructions)
                rows.addWidget(edit, 0, Qt.AlignLeft)
            else:
                rows.addWidget(self.note("Only workspace owners and admins can change this."))

        # Connections: status only, separate from identity and behaviour.
        rows.addSpacing(10)
        heading = QLabel("Connections")
        heading.setObjectName("RailSection")
        rows.addWidget(heading)
        connections = list(self.source.connections or ())
        if not connections:
            rows.addWidget(self.note(name + " has no apps connected. Connections are optional."))
        for connection in connections:
            rows.addWidget(self.connection_row(connection))
        manage = QPushButton("Add or manage apps")
        manage.setObjectName("RailGhost")
        manage.setAutoDefault(False)
        manage.clicked.connect(self.explain_access)
        rows.addWidget(manage, 0, Qt.AlignLeft)

    def connection_row(self, connection):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 2, 0, 2)
        name = QLabel(connection["name"])
        name.setObjectName("RailRowTitle")
        name.setTextFormat(Qt.PlainText)
        state = connection["state"]
        status = QLabel(state)
        status.setObjectName("RailRowStatus")
        status.setProperty("kind", "done" if state == "Connected" else "waiting")
        row.setAccessibleName(f"{connection['name']}, {state}")
        layout.addWidget(name, 1)
        layout.addWidget(status)
        return row

    def explain_access(self):
        """What connecting means, before anything is connected. Continue opens Configure."""
        sheet = AccessSheet(self.chat, self.bud["name"])
        sheet.accepted.connect(self.configure_requested.emit)
        self.access_sheet = sheet
        sheet.open()

    def edit_character(self):
        from aedrova.desktop.bud_character import CharacterEditor

        if self.editor_area is not None:
            self.custom_pages.removeWidget(self.editor_area)
            self.editor_area.deleteLater()
        self.character = CharacterEditor(self.chat)
        self.character.saved.connect(self.character_saved)
        self.character.cancelled.connect(self.leave_editor)
        area, layout = self.scroller()
        layout.addWidget(self.character)
        self.editor_area = area
        self.custom_pages.addWidget(area)
        self.custom_pages.setCurrentWidget(area)
        self.back.show()
        self.back.clicked.disconnect()
        self.back.clicked.connect(self.leave_editor)
        self.heading.setText("Character")

    def character_saved(self, values):
        self.chat.apply_character(values)
        updated = self.avatar(48)
        self.portrait.setPixmap(updated.pixmap())
        updated.deleteLater()
        self.heading.setText(self.chat.bud["name"])
        self.leave_editor()
        self.render_customize()

    def edit_instructions(self):
        self.custom_pages.setCurrentIndex(1)
        self.back.show()
        self.back.clicked.disconnect()
        self.back.clicked.connect(self.leave_editor)
        self.heading.setText("Instructions")
        self.editor.setPlainText(str((self.profile_data or {}).get("text") or ""))
        self.instruction_status.setText("")
        self.editor.setFocus()
        self.counted()

    def leave_editor(self):
        self.heading.setText(self.bud["name"])
        self.back.clicked.disconnect()
        self.back.clicked.connect(self.show_list)
        self.show_customize()

    def counted(self):
        size = len(self.editor.toPlainText().strip())
        over = size > INSTRUCTION_LIMIT
        self.count.setText(f"{size} / {INSTRUCTION_LIMIT}")
        self.count.setProperty("over", over)
        self.count.style().unpolish(self.count)
        self.count.style().polish(self.count)
        self.save.setEnabled(not over and not getattr(self, "saving", False))

    def save_instructions(self):
        text = self.editor.toPlainText().strip()
        if len(text) > INSTRUCTION_LIMIT or getattr(self, "saving", False):
            return
        self.saving = True
        self.save.setEnabled(False)
        self.instruction_status.setText("Saving…")

        def done(result):
            self.saving = False
            if "error" in result:
                # The draft stays in the editor so nothing typed is lost.
                self.instruction_status.setText("Couldn’t save. Your text is kept. Try again.")
                self.counted()
                return
            value = result.get("value")
            if isinstance(value, dict):
                self.profile_data = value
            else:
                self.profile_data = dict(self.profile_data or {}, text=text)
            self.leave_editor()
            self.render_customize()

        self.run(lambda: self.source.save_profile(text), done)

    # Look ------------------------------------------------------------------

    def restyle(self):
        theme = getattr(self.chat.host, "theme", None)
        if theme is None:
            from aedrova.desktop.theme import LIGHT

            theme = LIGHT
        from aedrova.desktop.bud_shell import EMERALD, tokens

        t = tokens(theme.name == "dark")
        # Monochrome drawer; emerald only marks a finished step.
        accent = EMERALD
        ink, muted, line = t["text"], t["muted"], t["line"]
        theme = SimpleNamespace(bg=t["side"], hover=t["hover"], surface=t["canvas"])
        self.setStyleSheet(f"""
          QFrame#BudRail {{background:{theme.surface};border:1px solid {line};border-radius:16px;}}
          QFrame#BudRail QLabel {{background:transparent;color:{ink};font-size:13px;}}
          QWidget#RailBody {{background:transparent;}}
          QLabel#RailTitle {{font-size:15px;font-weight:650;}}
          QLabel#RailDetailTitle {{font-size:16px;font-weight:650;}}
          QLabel#RailEmptyTitle {{font-size:15px;font-weight:600;}}
          QLabel#RailSection {{color:{muted};font-size:11px;font-weight:600;padding-top:6px;}}
          QLabel#RailNote, QLabel#RailRowSummary, QLabel#RailCount {{color:{muted};font-size:12px;}}
          QLabel#RailCount[over="true"] {{color:#C2412D;}}
          QLabel#RailRowTitle {{font-size:13px;font-weight:550;}}
          QLabel#RailRowStatus {{color:{muted};font-size:12px;}}
          QLabel#RailRowStatus[kind="failed"] {{color:#C2412D;}}
          QLabel#RailRowStatus[kind="done"] {{color:{accent};}}
          QLabel#RailMark {{border-radius:12px;background:{theme.hover};font-size:12px;}}
          QLabel#RailMark[kind="done"] {{background:{accent};color:#101116;}}
          QLabel#RailMark[kind="failed"] {{background:#C2412D;color:#fff;}}
          QLabel#RailDot {{border-radius:4px;background:{line};}}
          QLabel#RailDot[kind="done"] {{background:{accent};}}
          QLabel#RailDot[kind="failed"] {{background:#C2412D;}}
          QFrame#RailLine {{background:{line};border:none;}}
          QFrame#RailBar {{background:{theme.hover};border-radius:4px;}}
          QPushButton#RailTab {{background:transparent;color:{muted};border:none;
            border-radius:12px;padding:5px 12px;font-size:13px;font-weight:550;}}
          QPushButton#RailTab:checked {{background:{theme.hover};color:{ink};}}
          QPushButton#RailTab:focus, QPushButton#RailRow:focus, QPushButton#RailTool:focus,
          QPushButton#RailGhost:focus, QPushButton#RailChip:focus {{border:1px solid {muted};}}
          QPushButton#RailTool {{background:transparent;color:{ink};border:1px solid transparent;
            border-radius:12px;font-size:16px;padding:0;min-width:0;}}
          QPushButton#RailTool:hover {{background:{theme.hover};}}
          QPushButton#RailRow {{background:transparent;border:1px solid transparent;
            border-radius:12px;text-align:left;min-height:46px;}}
          QPushButton#RailRow:hover {{background:{theme.hover};}}
          QPushButton#RailGhost, QPushButton#RailChip {{background:transparent;color:{ink};
            border:1px solid {line};border-radius:12px;padding:6px 12px;font-size:13px;}}
          QPushButton#RailGhost:hover, QPushButton#RailChip:hover {{background:{theme.hover};}}
          QPushButton#RailPrimary {{background:{ink};color:{theme.surface};border:none;
            border-radius:12px;padding:7px 16px;font-size:13px;font-weight:600;}}
          QPushButton#RailPrimary:disabled {{background:{theme.hover};color:{muted};}}
          QPushButton#RailTile {{background:transparent;color:{ink};border:2px solid transparent;
            border-radius:12px;font-size:12px;padding:6px;}}
          QPushButton#RailTile:hover, QPushButton#RailTile:focus {{background:{theme.hover};}}
          QPushButton#RailTile:checked {{border:2px solid {ink};}}
          QPushButton#RailTile:disabled {{color:{muted};}}
          QPushButton#RailSwatch {{border:2px solid transparent;border-radius:12px;
            font-size:14px;color:{ink};background:transparent;padding:0;min-width:0;}}
          QPushButton#RailSwatch:checked {{border:2px solid {ink};}}
          QLineEdit#RailField {{background:{theme.surface};color:{ink};border:1px solid {line};
            border-radius:12px;padding:7px;font-size:15px;font-weight:600;}}
          QPlainTextEdit#RailEditor {{background:{theme.surface};color:{ink};
            border:1px solid {line};border-radius:12px;padding:8px;font-size:13px;}}
        """)


def connection_rows(connections):
    """The Bud's connections as {"name", "state"}; only states the app really holds."""
    from aedrova.desktop import bud_monitor_dialog as daily

    rows = []
    for connection in connections or ():
        if not isinstance(connection, dict) or not connection.get("provider"):
            continue
        status = connection.get("status")
        if status not in ("Connected", "Error"):
            continue
        name = daily.source_name(str(connection["provider"]), one_line(connection.get("resource")))
        needs = status == "Error" or connection.get("actions") == "reconnect"
        rows.append({"name": name, "state": "Needs reconnecting" if needs else "Connected"})
    return rows


class ServerSource:
    """A workspace Bud whose work runs as server tasks."""

    def __init__(self, tasks, profiles, workspace, bud):
        self.tasks, self.profiles, self.workspace, self.bud = tasks, profiles, workspace, bud
        self.connections = connection_rows(bud.get("connections"))

    def activity(self):
        return self.tasks.listing(self.workspace, self.bud["id"])

    def detail(self, item_id):
        return self.tasks.get(item_id)

    def profile(self):
        answer = self.profiles.get(self.workspace, self.bud["id"])
        profile = (answer or {}).get("profile") or {}
        return {
            "text": str(profile.get("responsibilities") or ""),
            "style": profile.get("style"),
            "can_edit": (answer or {}).get("can_edit") is True,
        }

    def save_profile(self, text):
        current = self.profiles.get(self.workspace, self.bud["id"])
        style = ((current or {}).get("profile") or {}).get("style") or "ask_consequential"
        saved = self.profiles.save(self.workspace, self.bud["id"], text, style)
        profile = (saved or {}).get("profile") or {}
        return {
            "text": str(profile.get("responsibilities") or text),
            "style": profile.get("style") or style,
            "can_edit": (saved or {}).get("can_edit", True) is True,
        }


class PersonalSource:
    """A personal Bud: its shared findings come from its own saved activity feed."""

    def __init__(self, chat):
        self.chat = chat
        self.connections = []

    def activity(self):
        chat = self.chat
        data = chat.service.rpc(
            "personal_work",
            dict(p_workspace=chat.workspace, p_bud=chat.bud["id"], p_action="activity", p_data={}),
        )
        rows = []
        for event in (data or {}).get("events", []):
            lines = str(event.get("body") or "").splitlines()
            rows.append(
                {
                    "id": None,
                    "title": lines[0] if lines else "Update",
                    "request": str(event.get("body") or ""),
                    "summary": " ".join(lines[1:])[:140],
                    "state": "completed",
                    "created": event.get("created_at"),
                }
            )
        return rows

    def detail(self, item_id):
        return None

    def profile(self):
        return None

    def save_profile(self, text):
        raise RuntimeError("Not supported")


class AccessSheet(QDialog):
    """Plain words about access, shown before the sign-in flow for any app."""

    def __init__(self, chat, name):
        super().__init__(chat)
        self.setWindowTitle("Connect apps")
        self.setModal(True)
        self.setMinimumWidth(400)
        column = QVBoxLayout(self)
        column.setContentsMargins(24, 20, 24, 20)
        column.setSpacing(10)
        title = QLabel("What connecting means")
        font = title.font()
        font.setBold(True)
        font.setPointSize(font.pointSize() + 2)
        title.setFont(font)
        column.addWidget(title)
        for line in (
            "Each app signs in on its own page, in your browser. " + name + " never sees "
            "your password.",
            name + " only gets what you approve there. You can see each app’s access in Configure.",
            "Nothing is connected until you finish signing in, and you can disconnect any time.",
            "Anything that sends, publishes, deletes or spends money asks you first.",
        ):
            note = QLabel(line)
            note.setWordWrap(True)
            note.setTextFormat(Qt.PlainText)
            column.addWidget(note)
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton("Not now")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        go = QPushButton("Continue to Configure")
        go.setDefault(True)
        go.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(go)
        column.addLayout(row)
