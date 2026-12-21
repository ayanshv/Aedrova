"""Creating a Bud: meet, pick, connect, name. Four calm screens inside the Bud dialog.

The screens drive the dialog's existing fields and save path, so every rule a Bud
already follows (names, plan limits, owner and admin access, honest connection state)
still applies. Only the presentation is new.
"""

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop import motion
from aedrova.desktop.bud_art import BASE_COLORS, LOOKS
from aedrova.desktop.bud_connect_row import ConnectRow
from aedrova.desktop.bud_intro_copy import SPECIALTIES, intro_tools
from aedrova.desktop.bud_oauth import BudOAuth
from aedrova.desktop.bud_stage import BudStage
from aedrova.desktop.dialogs import button, label

# The name comes before the tools: connecting creates the Bud, and any later save would
# move its settings version on and leave the tools it just connected needing sign-in again.
NAME, CONNECT, WORK = 2, 3, 4
SCENES = ("meet", "pick", "name", "connect", "name")
TASKS_WAIT = 3.0  # seconds "Add" waits to learn whether the server runs Bud tasks


def find_tasks(service):
    """The server's Bud task client when Bud tasks are on, otherwise None (network call)."""
    from aedrova.desktop.bud_chat import task_client

    return task_client(service)


def profile_client(tasks):
    from aedrova.desktop.bud_chat import profile_client as make

    return make(tasks)


def monitor_client(tasks):
    from aedrova.desktop.bud_chat import monitor_client as make

    return make(tasks)


COLUMN = 460


def wraps(widget):
    """A wrapped label that grows to fit its words instead of being clipped."""
    from PySide6.QtWidgets import QSizePolicy

    widget.setWordWrap(True)
    widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    return widget


SAFE_NOTE = "Buds only see what you connect, and they ask before changing anything."
NOT_ADMIN = "Only workspace owners or admins can configure Buds."
TOOLS_LATER = "Tools can be added later from your Bud's settings."
TOOLS_LOADING = "Loading tools…"
TOOLS_FAILED = "Tools could not load. You can add them later from your Bud's settings."


class Pages(QWidget):
    """One page shown at a time, sized to that page (a stack sizes to its tallest page)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.pages, self.index = [], 0
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)

    def addWidget(self, page):  # noqa: N802
        self.pages.append(page)
        self.box.addWidget(page)
        page.setVisible(len(self.pages) == 1)

    def setCurrentIndex(self, index):  # noqa: N802
        self.index = index
        for position, page in enumerate(self.pages):
            page.setVisible(position == index)

    def currentIndex(self):  # noqa: N802
        return self.index

    def count(self):
        return len(self.pages)

    def widget(self, index):
        return self.pages[index]


class Canvas(QWidget):
    """Where the words sit. Clicks that land between them reach the Buds painted behind."""

    def __init__(self, intro):
        super().__init__(intro)
        self.intro = intro
        self.setMouseTracking(True)

    def stage_point(self, event):
        stage = self.intro.stage
        return QPointF(stage.mapFromGlobal(event.globalPosition().toPoint()))

    def mousePressEvent(self, event):  # noqa: N802
        stage = self.intro.stage
        key = stage.bud_at(self.stage_point(event)) if stage.scene == "pick" else None
        if key:
            stage.picked.emit(key)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        stage = self.intro.stage
        over = stage.scene == "pick" and stage.bud_at(self.stage_point(event)) is not None
        self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.intro.sync_stage()

    def moveEvent(self, event):  # noqa: N802
        super().moveEvent(event)
        self.intro.sync_stage()


class BudIntro(QWidget):
    completed = Signal(dict)

    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        self.setObjectName("BudIntro")
        self.step, self.chosen = -1, "builder"
        self.rows, self.sessions, self.connected = {}, {}, set()
        self.connectors = []  # the tools a Bud can connect, from the connector service
        self.saving = None  # the row waiting for the draft to save
        self.finishing = False  # "Add" was clicked and the Bud is being added
        # The Work screen (what the Bud takes care of, its daily update) needs Bud tasks.
        self.tasks, self.tasks_known, self.tasks_call = None, False, None
        self.work, self.added_row, self.added_by = None, None, 0.0
        # The screens move on at once; a save runs behind them. What needs the saved Bud
        # (a tool's sign-in, adding it) waits in `after_bud` until the save lands.
        self.bud_saving, self.save_return, self.after_bud = False, 0, []
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(4, 0, 4, 0)
        self.back = button("Back")
        self.back.setObjectName("BudBack")
        self.back.clicked.connect(self.go_back)
        from aedrova.desktop.zen_onboarding import StepDots

        self.marks = StepDots(4)
        self.later = button("Finish later")
        self.later.setObjectName("BudBack")
        self.later.clicked.connect(self.finish_later)
        top.addWidget(self.back)
        top.addStretch()
        top.addWidget(self.marks)
        top.addStretch()
        top.addWidget(self.later)
        root.addLayout(top)
        # The stage paints behind the whole dialog so the glows can reach its edges.
        # Its scene is laid out inside the canvas, where the words and buttons sit.
        self.stage = BudStage(getattr(dialog, "surface", None) or self)
        self.stage.picked.connect(self.pick)
        self.stage.relaid.connect(self.place_words)
        self.stage.hide()
        self.canvas = Canvas(self)
        # A short window scrolls the words (and the Buds painted behind them) instead of
        # cutting off the buttons at the bottom.
        self.scroller = QScrollArea(self)
        self.scroller.setObjectName("BudIntroScroll")
        self.scroller.setWidgetResizable(True)
        self.scroller.setFrameShape(QFrame.Shape.NoFrame)
        self.scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroller.viewport().setAutoFillBackground(False)
        self.scroller.setStyleSheet(
            "QScrollArea#BudIntroScroll, QScrollArea#BudIntroScroll > QWidget > QWidget "
            "{ background: transparent; }"
        )
        self.scroller.setWidget(self.canvas)
        root.addWidget(self.scroller, 1)
        body = QVBoxLayout(self.canvas)
        body.setContentsMargins(0, 0, 0, 12)
        body.setSpacing(0)
        self.spacer = QWidget(self.canvas)
        self.spacer.setFixedHeight(260)
        body.addWidget(self.spacer)
        column = QWidget(self.canvas)
        column.setObjectName("BudIntroColumn")
        column.setFixedWidth(COLUMN)
        body.addWidget(column, 0, Qt.AlignmentFlag.AlignHCenter)
        body.addStretch(1)
        words = QVBoxLayout(column)
        words.setContentsMargins(0, 0, 0, 0)
        # Never shrink the column below what its words need; overlap reads as broken.
        words.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)
        words.setSpacing(8)
        self.heading = label("", "heading")
        self.heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lede = wraps(label("", "muted", wrap=True))
        self.lede.setAlignment(Qt.AlignmentFlag.AlignCenter)
        words.addWidget(self.heading)
        words.addWidget(self.lede)
        words.addSpacing(10)
        self.extras = Pages(column)
        words.addWidget(self.extras)
        self.primary = button("Continue", role="primary")
        self.primary.setObjectName("BudContinue")
        self.primary.setMinimumHeight(40)
        self.primary.setDefault(True)
        self.primary.clicked.connect(self.go_next)
        words.addSpacing(6)
        words.addWidget(self.primary)
        self.skip = button("Skip for now")
        self.skip.setObjectName("BudBack")
        self.skip.clicked.connect(self.skip_work)
        words.addWidget(self.skip, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.quiet = wraps(label("", "muted", wrap=True))
        self.quiet.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # A known width gives the wrapped note its true height, so the layout never squeezes
        # it up under the button; the extra space keeps it clearly apart from Continue.
        self.quiet.setFixedWidth(COLUMN)
        words.addSpacing(12)
        words.addWidget(self.quiet)
        self.capacity = label("", "muted")
        self.capacity.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.capacity.setAccessibleName("Workspace Bud capacity")
        words.addWidget(self.capacity)
        self.status = wraps(label("", "muted", wrap=True))
        self.status.setObjectName("BudSetupStatus")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        words.addWidget(self.status)
        self.column = column
        self.build_extras()
        from aedrova.desktop.bud_picker import BudPicker

        self.picker = BudPicker(self)
        self.picker.setMinimumHeight(420)
        words.insertWidget(0, self.picker)
        self.picker.hide()
        self.primary_index = words.indexOf(self.primary)
        self.heading.setStyleSheet("font-size:28px;font-weight:650")
        self.greeting = QTimer(self)
        self.greeting.setSingleShot(True)
        self.greeting.timeout.connect(self.greet)
        self.hide()

    # ---- pieces -----------------------------------------------------------------------

    def build_extras(self):
        self.extras.addWidget(QWidget(self.extras))
        card = QWidget(self.extras)
        card.setObjectName("BudRoleCard")
        lines = QVBoxLayout(card)
        lines.setContentsMargins(16, 14, 16, 14)
        lines.setSpacing(4)
        self.card_name = label("")
        self.card_name.setObjectName("BudConnectName")
        self.card_what = wraps(label("", "muted", wrap=True))
        self.card_tools = wraps(label("", "muted", wrap=True))
        for widget in (self.card_name, self.card_what, self.card_tools):
            # A known width lets wrapped words report their true height inside the card.
            widget.setFixedWidth(COLUMN - 32)
            lines.addWidget(widget)
        self.extras.addWidget(card)
        tools = QWidget(self.extras)
        self.tool_list = QVBoxLayout(tools)
        self.tool_list.setContentsMargins(0, 0, 0, 0)
        self.tool_list.setSpacing(4)
        self.empty_tools = wraps(label(TOOLS_LATER, "muted", wrap=True))
        self.empty_tools.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tool_list.addWidget(self.empty_tools)
        self.lock = wraps(label("", "muted", wrap=True))
        self.lock.setFixedWidth(COLUMN)
        self.empty_tools.setFixedWidth(COLUMN)
        self.tool_list.addWidget(self.lock)
        naming = QWidget(self.extras)
        fields = QVBoxLayout(naming)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setSpacing(6)
        self.name = QLineEdit(naming)
        self.name.setObjectName("BudIntroName")
        self.name.setMaxLength(32)
        self.name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name.setAccessibleName("Bud name")
        # Fixed, so the page layout can never squeeze the field and cut off its words.
        self.name.setFixedHeight(44)
        self.name.textChanged.connect(self.name_changed)
        self.name.returnPressed.connect(self.go_next)
        hint = wraps(
            label("You can change its look, color and working style later.", "muted", wrap=True)
        )
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setFixedWidth(COLUMN)
        fields.addWidget(self.name)
        fields.addWidget(hint)
        self.extras.addWidget(naming)  # pages follow the screens: name, tools, then work
        self.extras.addWidget(tools)
        self.work_page = QWidget(self.extras)
        self.work_page.setMinimumWidth(COLUMN)  # the column's layout would narrow to its form
        self.work_box = QVBoxLayout(self.work_page)
        self.work_box.setContentsMargins(0, 0, 0, 0)
        self.extras.addWidget(self.work_page)

    # ---- flow -------------------------------------------------------------------------

    def start(self):
        for session in self.sessions.values():
            session.stop()
        self.sessions = {}
        self.clear_rows()
        self.connected = set()
        self.finishing = False
        self.drop_work()
        self.added_row = None
        self.bud_saving, self.after_bud = False, []
        self.marks.set_count(4)
        self.check_tasks()
        self.chosen = self.dialog.appearance.currentData()
        if self.chosen not in LOOKS:
            self.chosen = "builder"
        self.name.setText(self.dialog.name.text())
        self.status.clear()
        self.step = 0
        self.show()
        self.sync_stage()
        self.stage.show()
        self.show_screen(0)

    def use_connectors(self, providers):
        """The tool list arrived, from the dialog's own load or from a request of ours."""
        if self.connectors:
            return  # keep the first list: rebuilding the rows would drop a sign-in under way
        self.connectors = list(providers)
        if self.step == 1:
            self.fill_card()
        elif self.step == CONNECT:
            self.fill_tools()

    def load_connectors(self):
        if self.connectors:
            return
        if getattr(self.dialog, "connectors", None):
            self.use_connectors(self.dialog.connectors)
            return
        from aedrova.desktop import dots

        # A read, not a change: it must not put the dialog's form into its loading state.
        # A busy dialog skips it, so try again shortly instead of leaving the list empty.
        if (
            self.run(
                lambda service: dots.client(service).request("/api/buds/connectors")["providers"],
                self.use_connectors,
                recovery=True,
            )
            is False
            and self.isVisible()
        ):
            QTimer.singleShot(300, self, self.load_connectors)

    def show_screen(self, step):
        forward = step >= self.step
        previous = self.step
        self.step = step
        picking = step == 1
        self.stage.setVisible(not picking and self.isVisible())
        self.fit_picker()
        self.picker.setVisible(picking)
        if picking:
            QTimer.singleShot(0, self, self.fit_picker)
        self.heading.setVisible(not picking)
        self.lede.setVisible(not picking)
        if picking:
            self.picker.right.addWidget(self.primary)
            self.primary.setFocus()
        elif previous == 1:
            self.column.layout().insertWidget(self.primary_index, self.primary)
        self.primary.show()
        self.marks.set_current(step)
        self.stage.tint = self.dialog.color.currentData() if step >= NAME else None
        self.stage.set_scene(SCENES[step], self.chosen)
        label_text = SPECIALTIES[self.chosen].label
        self.heading.setText(
            (
                "Meet your Buds",
                "Who should join first?",
                "What should we call it?",
                f"Give {self.bud_name() or label_text} its tools",
                (
                    f"What should {self.bud_name()} take care of?"
                    if self.work and self.work.profile_shown()
                    else f"Anything for {self.bud_name()} to keep an eye on?"
                ),
            )[step]
        )
        self.lede.setText(
            (
                "Buds are teammates that know your tools. Each one has a specialty, "
                "and they work right inside your conversations.",
                "Pick a specialty. You can add more Buds later.",
                "Mention its name with @ in any conversation to bring it in.",
                "Connect what it should know about. Each one is optional.",
                "Everything here is optional, and you can change it later in its profile.",
            )[step]
        )
        self.extras.setCurrentIndex(step)
        self.extras.setVisible(step > 1)
        self.quiet.setText(SAFE_NOTE if step == 0 else "")
        self.quiet.setVisible(step == 0)
        self.stage.say("")
        if step == 0:
            self.greeting.start(0 if motion.reduced() else 1150)
        elif step == 1:
            self.load_connectors()
            if previous == 0 and not (self.dialog.current() or {}).get("id"):
                self.apply_look(self.chosen)  # a new Bud starts with the offered look's color
            self.fill_card()
        elif step == NAME:
            self.stage.say(f"Call me {self.name.text().strip() or '…'}?")
        elif step == CONNECT:
            self.fill_tools()
        elif step == WORK:
            self.stage.say("I can keep an eye on things for you.")
        self.place_words()
        if forward and step and not motion.reduced():
            motion.fade_in(self.column, motion.SLOW)
        elif step:
            motion.fade_in(self.column, motion.FAST)
        self.update_controls()

    def fit_picker(self):
        width = self.width() - 20
        self.column.setFixedWidth(max(680, min(820, width)) if self.step == 1 else COLUMN)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.step == 1:
            self.fit_picker()

    def content_top(self):
        targets = self.stage.targets()
        bottom = max(
            (point.y() + size / 2 for point, size, opacity in targets.values() if opacity > 0),
            default=200,
        )
        return int(bottom - self.stage.layout_rect().top() + (40 if self.step == 1 else 28))

    def place_words(self):
        if self.step >= 0:
            self.spacer.setFixedHeight(0 if self.step == 1 else max(0, self.content_top()))

    def sync_stage(self):
        surface = self.stage.parentWidget()
        if surface is None or surface is self:
            self.stage.setGeometry(self.canvas.geometry())
            self.stage.set_area(QRectF(0, 0, self.canvas.width(), self.canvas.height()))
            return
        self.stage.setGeometry(surface.rect())
        corner = self.canvas.mapTo(surface, QPoint(0, 0))
        self.stage.set_area(
            QRectF(corner.x(), corner.y(), self.canvas.width(), self.canvas.height())
        )
        self.stage.lower()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self.step >= 0:
            self.sync_stage()
            self.stage.setVisible(self.step != 1)

    def hideEvent(self, event):  # noqa: N802
        self.stage.hide()
        super().hideEvent(event)

    def hide_flow(self):
        self.hide()
        self.stage.hide()

    def greet(self):
        if self.step == 0:
            first = self.dialog.owner_first_name()
            self.stage.say(f"Hey {first}!" if first else "Hey there!")

    def pick(self, look):
        if self.step != 1 or look not in LOOKS:
            return
        self.apply_look(look)
        self.stage.set_scene("pick", look)
        self.fill_card()
        self.update_controls()

    def apply_look(self, look):
        """The specialty sets the Bud's look, role and color, picked or kept as offered:
        otherwise the color left from another Bud in the form would be saved with it."""
        self.chosen = look
        from aedrova.desktop.bud_setup import choose_look

        choose_look(self.dialog, look)
        color = BASE_COLORS[LOOKS.index(look)]
        if self.dialog.color.findData(color) < 0:
            self.dialog.color.addItem(SPECIALTIES[look].label, color)
        self.dialog.color.setCurrentIndex(self.dialog.color.findData(color))

    def fill_card(self):
        specialty = SPECIALTIES[self.chosen]
        from aedrova.dots.roles import NAMES

        self.card_name.setText(specialty.label)
        self.card_what.setText(specialty.sentence)
        self.picker.refresh()
        tools = intro_tools(self.chosen, self.connectors)
        self.card_tools.setText(" · ".join(NAMES.get(key, key) for key in tools))
        self.card_tools.setVisible(bool(tools))
        for widget in (self.card_what, self.card_tools):
            widget.setFixedHeight(widget.heightForWidth(COLUMN - 32))

    def clear_rows(self):
        for row in self.rows.values():
            row.release()
            self.tool_list.removeWidget(row)
            row.deleteLater()
        self.rows = {}

    def fill_tools(self):
        self.clear_rows()
        current = self.dialog.current() or {}
        already = {
            c["provider"] for c in current.get("connections", []) if c.get("status") == "Connected"
        } | self.connected
        providers = {p["id"]: p for p in self.connectors}
        specialty = SPECIALTIES[self.chosen]
        workspace = getattr(self.dialog.window, "workspace_name", lambda: "")
        topic = (workspace() if callable(workspace) else str(workspace or "")).strip()
        keys = intro_tools(self.chosen, self.connectors)
        for index, key in enumerate(keys):
            row = ConnectRow(
                providers[key],
                specialty.label,
                self.start_row,
                self,
                connected=key in already,
                topic_hint=(topic + " research").strip() if topic else "Team research",
            )
            row.state_changed.connect(self.row_changed)
            self.tool_list.insertWidget(index, row)
            self.rows[key] = row
        self.empty_tools.setText(TOOLS_LATER if self.connectors else TOOLS_LOADING)
        self.empty_tools.setVisible(not keys)
        who = self.bud_name() or specialty.label
        self.lock.setText(
            f"{who} sees only what you connect. It asks before it changes "
            "anything, and you can disconnect anytime in Settings."
        )
        self.lock.setVisible(bool(keys))
        self.stage.set_tools(keys)
        for key in keys:
            if key in already:
                self.stage.set_tool_state(key, "connected", animate=False)
            elif self.rows[key].state == "unavailable":
                self.stage.set_tool_state(key, "unavailable", animate=False)

    def start_row(self, row):
        """A person chose to connect a tool. Save the draft first if it is new or changed."""
        dialog = self.dialog
        if not dialog.admin():
            row.cancel(NOT_ADMIN)
            return
        if self.bud_saving:
            # The row already says it is connecting; sign-in opens once the Bud is saved.
            self.after_bud.append(lambda _saved: self.start_row(row))
            return
        if dialog.job or dialog.pending:
            # The dialog drops requests while one is running; say so instead of waiting.
            row.cancel("Still loading. Try again.")
            return
        session = self.sessions.get(row.provider["id"])
        if session is None:
            session = BudOAuth(self, self.run, dialog.workspace)
            self.sessions[row.provider["id"]] = session
        current = dialog.current()
        if current and not dialog.has_changes():
            row.begin(session, current["id"])
            return
        self.saving = row

        def saved(value):
            self.saving = None
            if value:
                row.begin(session, value["id"])
            else:
                row.cancel(dialog.status.text())

        dialog.save_dot(on_saved=saved, next_step=None)
        if self.saving is row and not dialog.pending and not dialog.job:
            self.saving = None
            row.cancel(dialog.status.text() or "Your Bud could not be saved. Try again.")

    def run(self, operation, completed, **options):
        dialog = self.dialog
        if dialog.job or dialog.pending:
            return False
        dialog.run(operation, completed, **options)
        return True

    def request_failed(self):
        if self.bud_saving:
            self.save_failed()
            return
        self.finishing = False
        # The dialog's own status line is hidden behind these screens; say it here instead.
        self.status.setText(self.dialog.status.text())
        if not self.connectors and self.step == CONNECT:
            self.empty_tools.setText(TOOLS_FAILED)
        if self.saving is not None:
            row, self.saving = self.saving, None
            row.cancel(self.dialog.status.text() or "Your Bud could not be saved. Try again.")
        for session in self.sessions.values():
            if session.active:
                session.request_failed()
        self.update_controls()

    def row_changed(self, key, state):
        if state == "connected":
            self.connected.add(key)
        self.stage.set_tool_state(key, state)
        self.update_controls()

    def pending(self):
        return self.saving is not None or any(
            row.state in ("busy", "choose") for row in self.rows.values()
        )

    def bud_name(self):
        return " ".join(self.name.text().split())

    def name_changed(self, text):
        if self.step == NAME:
            self.stage.say(f"Call me {text.strip() or '…'}?")
        self.update_controls()

    def go_back(self):
        if 0 < self.step < WORK and not self.pending():
            self.show_screen(self.step - 1)

    def go_next(self):
        if self.pending():
            return
        dialog = self.dialog
        if self.step == WORK:
            if self.work is not None:
                self.work.finish_step()
            return
        self.status.clear()
        if self.step == 0:
            self.show_screen(1)
        elif self.step == 1:
            if not dialog.admin():
                self.status.setText(NOT_ADMIN)
                return
            if dialog.current() and dialog.has_changes():
                if not self.save_behind(1):
                    return  # nothing was sent; save_then has said why
            self.show_screen(NAME)
        elif self.step == NAME:
            name = self.bud_name()
            if not name:
                return
            if dialog.job or dialog.pending:
                self.finishing = True
                self.update_controls()
                QTimer.singleShot(150, self, self.finish_when_free)
                return
            if self.bud_saving:
                # The specialty is still saving: carry on the moment it lands.
                self.after_bud.append(lambda _row: self.go_next())
                return
            dialog.name.setText(name)
            if dialog.has_changes():
                # The Bud is created or renamed here, before any tool is tied to its
                # settings. The tools show at once; the save finishes behind them.
                if not self.save_behind(NAME):
                    return  # nothing was sent; save_then has said why
            self.show_screen(CONNECT)
        elif self.step == CONNECT:
            name = self.bud_name()
            if self.bud_saving:
                self.finishing = True
                self.update_controls()
                self.after_bud.append(lambda _row: self.finish_after_save())
                return
            if dialog.job or dialog.pending:
                # Still loading: show the add is under way and run it the moment it is free.
                self.finishing = True
                self.update_controls()
                QTimer.singleShot(150, self, self.finish_when_free)
                return
            self.finishing = True
            self.update_controls()
            dialog.name.setText(name)
            current = dialog.current()
            if current and not dialog.has_changes():
                # Nothing to save. Sign-ins finished here are already known, so close now.
                self.added(self.finished_row(current, current))
                return
            self.save_then(
                lambda row: row and self.added(self.finished_row(current, row)),
                reload=False,
            )

    # ---- the Work screen -----------------------------------------------------------------

    def check_tasks(self):
        """Learn early, off the GUI thread, whether the server runs Bud tasks."""
        from PySide6.QtCore import QThreadPool

        from aedrova.desktop.bud_task_view import Call

        self.tasks, self.tasks_known = None, False
        account = getattr(getattr(self.dialog, "window", None), "account_dialog", None)
        service = getattr(account, "service", None)
        call = self.tasks_call = Call(lambda: find_tasks(service))

        def answered(result):
            if self.tasks_call is not call:
                return
            self.tasks, self.tasks_known = result.get("value"), True
            if self.tasks is not None:
                self.marks.set_count(5)

        call.signals.result.connect(answered)
        QThreadPool.globalInstance().start(call)

    def added(self, row):
        """The Bud is in the workspace. With Bud tasks on, ask about its work first."""
        import time

        self.added_row = row
        self.added_by = time.monotonic() + TASKS_WAIT
        self.after_added()

    def after_added(self):
        import time

        if not self.isVisible() or self.added_row is None:
            return
        if not self.tasks_known and time.monotonic() < self.added_by:
            QTimer.singleShot(100, self, self.after_added)
            return
        if self.tasks is None:
            self.completed.emit(self.added_row)
            return
        from aedrova.desktop.bud_work_step import build_work_step

        dialog = self.dialog
        clients = {
            "workspace": dialog.workspace,
            "profiles": profile_client(self.tasks),
            "monitors": monitor_client(self.tasks),
            "admin": dialog.admin(),
        }
        self.drop_work()
        self.work = build_work_step(
            self.work_page, self.added_row, clients, self.work_done, embedded=True
        )
        self.work.changed.connect(self.update_controls)
        self.work.changed.connect(self.fit_work)
        self.work_box.addWidget(self.work)
        self.finishing = False
        self.show_screen(WORK)
        self.fit_work()
        self.work.responsibilities.setFocus()

    def fit_work(self):
        """Give the Work step the height its words need at the column's width. Wrapped
        labels report a small minimum, and the intro's column would squeeze them together."""
        work = self.work
        if work is None:
            return
        box = work.layout()
        box.activate()
        height = (
            box.totalHeightForWidth(COLUMN)
            if box.hasHeightForWidth()
            else box.totalSizeHint().height()
        )
        work.setMinimumHeight(max(height, box.totalSizeHint().height()))
        self.place_words()

    def work_done(self, _result):
        if self.added_row is not None:
            self.completed.emit(self.added_row)

    def skip_work(self):
        if self.step == WORK and self.work is not None:
            self.work.skip_step()

    def finish_later(self):
        if self.step == WORK and self.work is not None:
            # The Bud is already added: leaving here skips the rest, it never discards it.
            self.work.skip_step()
            return
        self.dialog.finish_later()

    def drop_work(self):
        if self.work is not None:
            self.work.closed = True
            self.work.hide()
            self.work.deleteLater()
        self.work = None

    def save_behind(self, back_to):
        """Save the Bud while the next screen shows. A failure returns to `back_to`.

        False when nothing was sent because a check failed before the request."""
        dialog = self.dialog
        self.bud_saving, self.save_return, self.after_bud = True, back_to, []
        answered = []

        def landed(row):
            answered.append(True)
            self.bud_saving = False
            waiting, self.after_bud = self.after_bud, []
            for step in waiting:
                step(row)
            self.update_controls()

        self.landed = landed
        self.save_then(landed)
        if answered or dialog.pending or dialog.job:
            return True
        self.bud_saving = False
        return False

    def save_failed(self):
        """The save behind the screens did not land: go back to where it was asked for."""
        saved = self.dialog.created_row if self.dialog.save_confirmed else None
        if saved is not None:
            # The Bud is saved; only reading the list back failed. Going back to naming would
            # make the next Continue clash with this Bud's own name, so carry on instead.
            self.status.setText("Your Bud is saved. Its tools may take a moment to load.")
            self.landed(saved)
            return
        self.bud_saving, self.after_bud, self.finishing = False, [], False
        for row in self.rows.values():
            if row.state == "busy":
                row.cancel()
        message = self.dialog.status.text() or "Your Bud could not be saved. Try again."
        self.show_screen(self.save_return)
        self.status.setText(message)

    def finish_after_save(self):
        self.finishing = False
        self.go_next()

    def finish_when_free(self):
        if not self.finishing or self.step not in (NAME, CONNECT) or not self.isVisible():
            return
        self.finishing = False
        self.go_next()

    def finished_row(self, current, saved):
        """The saved Bud with every tool known to be connected, without reading all Buds again."""
        row = {**(current or {}), **saved}
        connections = [
            c for c in (current or {}).get("connections", []) if c.get("status") == "Connected"
        ]
        known = {c.get("provider") for c in connections}
        connections += [
            {"provider": key, "status": "Connected"}
            for key in self.rows
            if key in self.connected and key not in known
        ]
        row["connections"] = connections
        return row

    def save_then(self, after, *, reload=True):
        dialog = self.dialog
        done = []

        def saved(row):
            done.append(True)
            after(row)

        dialog.save_dot(on_saved=saved, next_step=None, reload=reload)
        if not done and not dialog.pending and not dialog.job:
            # Nothing was sent (the name or another check failed): let them fix it and retry.
            self.finishing = False
            self.status.setText(dialog.status.text())
            self.update_controls()

    def update_controls(self):
        waiting = self.pending()
        self.back.setVisible(0 < self.step < WORK)
        self.back.setEnabled(not waiting and not self.bud_saving)
        self.later.setEnabled(not waiting)
        if self.step == 0:
            text = "Continue"
        elif self.step == 1:
            text = "Continue with " + SPECIALTIES[self.chosen].label
        elif self.step == NAME:
            text = f"Saving {self.bud_name()}…" if self.finishing else "Continue"
        elif self.step == WORK:
            text = self.work.finish.text() if self.work else "Finish"
        else:
            name = self.bud_name()
            # The last screen: tools are optional, so this one button adds the Bud either way.
            adding = f"Add {name or 'your Bud'} to the workspace"
            text = f"Adding {name}…" if self.finishing else adding
        self.primary.setText(text)
        self.primary.setAccessibleName(text)
        self.primary.setEnabled(
            not waiting and not self.finishing and (self.step != NAME or bool(self.bud_name()))
        )
        work = self.work if self.step == WORK else None
        if work is not None:
            self.primary.setEnabled(work.finish.isEnabled())
        # Adding the Bud with no tools is the tools' skip; the Work screen has its own.
        self.skip.setVisible(work is not None)
        capacity = self.dialog.capacity
        self.capacity.setText(self.dialog.capacity_note.text() if capacity else "")
        self.capacity.setVisible(self.step == 0 and bool(capacity))
        self.skip.setEnabled(work.skip.isEnabled() if work is not None else not waiting)

    def keyPressEvent(self, event):  # noqa: N802
        if self.step == 1 and event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.stage.keyPressEvent(event)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.primary.isEnabled():
            self.go_next()
            return
        super().keyPressEvent(event)
