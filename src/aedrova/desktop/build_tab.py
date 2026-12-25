"""The Build tab: hand work to a Bud or a teammate from one calm screen.

Collaborate keeps the existing channel pages. Build is a second place in the same window, so
chat stays chat and agent work stops crowding it. The composer is the same Composer the channel
uses, so Return, Shift+Return, growth, attachments, the .md card for long text, @mentions of
Buds, models and approval all behave the same here.
"""

from datetime import datetime

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop import build_heading
from aedrova.desktop.build_side import BuildSide
from aedrova.desktop.controls import ChoiceBox
from aedrova.desktop.conversation import Composer
from aedrova.desktop.depth import Depth
from aedrova.desktop.dialogs import button, label
from aedrova.desktop.icons import assign
from aedrova.desktop.materials import system_font
from aedrova.desktop.response_view import ResponseView
from aedrova.desktop.why_list import WhyList

COLLABORATE, BUILD = "collaborate", "build"


STARTERS = (
    ("Website", "globe", "Build a website for "),
    ("Mobile app", "camera", "Build a mobile app that "),
    ("Dashboard", "spaces", "Build a dashboard that shows "),
    ("Automation", "refresh", "Automate "),
    ("Repository", "terminal", "In our repository, "),
)


class ModeSwitch(QFrame):
    """Collaborate | Build, a two-button segmented control that sits in the header."""

    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ModeSwitch")
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        self.setFixedSize(232, 36)
        self.buttons = {}
        for key, title in ((COLLABORATE, "Collaborate"), (BUILD, "Build")):
            tab = QPushButton(title)
            tab.setObjectName("ModeTab")
            tab.setCheckable(True)
            tab.setFixedHeight(32)
            tab.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            tab.setAccessibleName(f"{title} mode")
            tab.clicked.connect(lambda _=False, k=key: self.set_mode(k, notify=True))
            self.buttons[key] = tab
            row.addWidget(tab)
        self.mode = COLLABORATE
        self.set_mode(COLLABORATE)

    def set_mode(self, mode, *, notify=False):
        self.mode = mode
        for key, tab in self.buttons.items():
            tab.setChecked(key == mode)
        if notify:
            self.changed.emit(mode)


class Answer(ResponseView):
    """The agent's finished words, drawn as the chat draws them. `text` is what it wrote."""

    def __init__(self):
        super().__init__(system_font(14))
        self.source = ""
        self.setAccessibleName("The agent's answer")
        self.linkActivated.connect(self.open_link)

    def text(self):
        return self.source

    def plain_text(self):
        from PySide6.QtGui import QTextDocument

        document = QTextDocument()
        document.setHtml(super().text())
        return document.toPlainText()

    def setText(self, text):  # noqa: N802
        from aedrova.desktop.response_actions import response_parts

        self.source = text
        self.render(response_parts(text)[0])

    def clear(self):
        self.setText("")

    def draw_text(self, label, text):
        from aedrova.desktop.conversation import markdown_html

        # File names stay plain here: Review changes and Open saved files lead to them.
        label.setText(markdown_html(text, base_font=self.base_font, agent=True))

    @staticmethod
    def open_link(value):
        url = QUrl(value)
        if url.scheme() == "https" and url.host() and not url.userInfo():
            QDesktopServices.openUrl(url)


class BuildPage(Depth):
    """A personal heading, the composer, quick actions and your recent builds."""

    def __init__(self, window):
        super().__init__()
        self.setObjectName("BuildPage")
        self.window_ref = window
        split = QHBoxLayout(self)
        split.setContentsMargins(0, 0, 0, 0)
        split.setSpacing(0)
        outer = self.left = QVBoxLayout()
        split.addLayout(outer, 4)
        self.side = BuildSide(window)
        self.side.hide()
        self.cards = lambda: (self.side,)
        side_frame = QVBoxLayout()
        side_frame.setContentsMargins(8, 8, 16, 18)
        side_frame.addWidget(self.side)
        split.addLayout(side_frame, 0)
        self.holding = False  # the agent's live view is on this page
        self.viewing = False  # this page shows a run rather than the prompt
        self.asked = self.answered = ""  # the live run's own words, kept while a past one shows
        self._build_run_area(outer)
        column = QWidget()
        column.setMaximumWidth(1000)
        body = QVBoxLayout(column)
        body.setContentsMargins(24, 24, 24, 24)
        body.setSpacing(10)
        heading = self.heading = label("", "page-title", wrap=True)
        self.heading_turn = build_heading.turn(window)
        heading.setObjectName("BuildTitle")
        from PySide6.QtGui import QFont

        from aedrova.desktop.theme import title_font_family

        face = QFont(title_font_family())  # Plus Jakarta Sans, set light in the stylesheet
        face.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.2)
        heading.setFont(face)
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub = label(
            "Builds use what your team said in Collaborate.",
            "muted",
        )
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addStretch(1)  # equal stretch above and below keeps the prompt centred
        self.home = QWidget()
        top = QVBoxLayout(self.home)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        top.addWidget(heading)
        top.addWidget(sub)
        top.addSpacing(8)
        self.current = button("View the current run", "View the current run", "outline")
        self.current.clicked.connect(self.show_run)
        self.current.hide()
        top.addWidget(self.current, 0, Qt.AlignmentFlag.AlignHCenter)
        body.addWidget(self.home)
        self.composer = Composer()
        self.composer.setAccessibleName("Build composer")
        self.composer.set_placeholder("Ask the agent for a change…")
        self.composer.submitted.connect(self.submit)
        self.composer.emoji_button.hide()
        self.composer.mention.hide()
        self.composer.setMaximumWidth(760)
        centred = QHBoxLayout()
        centred.addStretch(1)
        centred.addWidget(self.composer, 100)
        centred.addStretch(1)
        body.addLayout(centred)
        self.pinned = ()
        self.pinned_workspace = ""
        self.reference_row = QWidget()
        reference = QHBoxLayout(self.reference_row)
        reference.setContentsMargins(0, 0, 0, 0)
        reference.addStretch(1)
        self.reference = label("", "muted")
        reference.addWidget(self.reference)
        self.reference_remove = button("Remove", "Remove the referenced message", "outline")
        self.reference_remove.clicked.connect(self.clear_reference)
        reference.addWidget(self.reference_remove)
        reference.addStretch(1)
        self.reference_row.hide()
        body.insertWidget(body.indexOf(centred), self.reference_row)
        hint = label("↵ send   ⇧↵ new line   long paste becomes a .md file", "muted")
        hint.setObjectName("BuildHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(hint)
        self.hint = hint
        self.extras = QWidget()
        more = QVBoxLayout(self.extras)
        more.setContentsMargins(0, 0, 0, 0)
        more.setSpacing(10)
        chips = QHBoxLayout()
        chips.setSpacing(8)
        chips.addStretch(1)
        self.starters = []
        for title, symbol, words in STARTERS:
            chip = button(title, f"Start: {title.lower()}", "outline")
            assign(chip, symbol)
            chip.clicked.connect(lambda _=False, w=words: self.start_with(w))
            chips.addWidget(chip)
            self.starters.append(chip)
        chips.addStretch(1)
        more.addLayout(chips)
        more.addSpacing(8)
        # Closed until asked for, so the prompt is the only thing on the page.
        self.sessions_heading = button("Recent builds", "Show recent builds", "icon")
        self.sessions_heading.setObjectName("RecentBuilds")
        self.sessions_heading.setCheckable(True)
        self.sessions_heading.setCursor(Qt.CursorShape.PointingHandCursor)
        assign(self.sessions_heading, "chevron_right")
        self.sessions_heading.setIconSize(QSize(14, 14))
        more.addWidget(self.sessions_heading, 0, Qt.AlignmentFlag.AlignLeft)
        self.recent = QWidget()
        inside = QVBoxLayout(self.recent)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.setSpacing(10)
        self.recent.hide()
        self.sessions_heading.toggled.connect(self.show_recent)
        more.addWidget(self.recent)
        body.addWidget(self.extras)
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search = QLineEdit()
        self.search.setObjectName("HomeSearch")
        self.search.setPlaceholderText("Search builds…")
        self.search.setAccessibleName("Search builds")
        self.search.textChanged.connect(lambda _: self.refresh())
        filters.addWidget(self.search, 2)
        self.sort = ChoiceBox()
        self.sort.setAccessibleName("Sort builds")
        for text in ("Last edited", "Name"):
            self.sort.addItem(text, text)
        self.sort.currentIndexChanged.connect(lambda _: self.refresh())
        filters.addWidget(self.sort, 1)
        self.grid_button = QPushButton("Grid")
        self.list_button = QPushButton("List")
        for toggle in (self.grid_button, self.list_button):
            toggle.setObjectName("ViewToggle")
            toggle.setCheckable(True)
            toggle.setFixedHeight(30)
            toggle.clicked.connect(lambda _=False: self.refresh())
            filters.addWidget(toggle)
        self.grid_button.setChecked(True)
        self.grid_button.clicked.connect(lambda: self.list_button.setChecked(False))
        self.list_button.clicked.connect(lambda: self.grid_button.setChecked(False))
        inside.addLayout(filters)
        self.sessions = QGridLayout()
        self.sessions.setSpacing(12)
        inside.addLayout(self.sessions)
        self.limit_note = label("", "muted", wrap=True)
        self.limit_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.limit_note.hide()
        body.insertWidget(body.indexOf(centred) + 1, self.limit_note)
        body.addStretch(1)
        self.body = body
        self.tail_stretch = body.count() - 1
        centre = QHBoxLayout()
        centre.addStretch(1)
        centre.addWidget(column, 100)
        centre.addStretch(1)
        outer.addLayout(centre)

    def _build_run_area(self, outer):
        """One run, read top to bottom: what you asked, what the agent is doing, the answer."""
        self.run_area = QScrollArea()
        self.run_area.setObjectName("BuildRun")
        self.run_area.setFrameShape(QFrame.Shape.NoFrame)
        self.run_area.setWidgetResizable(True)
        self.run_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = Depth()
        page.setObjectName("BuildRunPage")
        page.cards = lambda: [
            card
            for card in page.findChildren(QWidget)
            if card.objectName() in ("RunSteps", "AgentCardPanel")
        ]
        row = QHBoxLayout(page)
        row.setContentsMargins(24, 16, 24, 8)
        row.addStretch(1)
        self.run_column = QWidget()
        self.run_column.setMinimumWidth(280)
        self.run_column.setMaximumWidth(760)
        column = QVBoxLayout(self.run_column)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        head = QHBoxLayout()
        self.new_build = button("New build", "Start a new build", "ghost")
        self.new_build.clicked.connect(self.start_over)
        head.addWidget(self.new_build)
        head.addStretch(1)
        column.addLayout(head)
        self.prompt = label("", "", wrap=True)
        self.prompt.setObjectName("RunPrompt")
        self.prompt.setTextFormat(Qt.TextFormat.PlainText)
        column.addWidget(self.prompt, 0, Qt.AlignmentFlag.AlignRight)
        self.asked_for = ("", [], "")  # the live build's list: workspace, rows, phase
        self.why = WhyList(self.people)
        self.why.opened.connect(self.open_said)
        column.addWidget(self.why)
        self.waiting = label("Starting…", "muted")
        column.addWidget(self.waiting)
        self.stream = QVBoxLayout()
        column.addLayout(self.stream)
        self.result = Answer()
        self.result.hide()
        column.addWidget(self.result)
        from aedrova.desktop.past_build import PastBuild

        self.past = PastBuild(self)
        column.addWidget(self.past)
        column.addStretch(1)
        row.addWidget(self.run_column, 100)
        row.addStretch(1)
        self.run_area.setWidget(page)
        self.run_area.viewport().installEventFilter(self)
        self.run_area.hide()
        outer.addWidget(self.run_area, 1)

    def busy(self):
        window = self.window_ref
        build = getattr(window, "build_dialog", None)
        return bool(getattr(window, "dot_query", None) or (build and build.pending))

    def has_run(self):
        return bool(self.busy() or self.window_ref.agent_feed.toPlainText())

    def show_run(self):
        self._leave_past()
        self.viewing = True
        self.set_prompt(self.asked)
        self.result.setText(self.answered)
        self.result.setVisible(bool(self.answered))
        self._show_live_requests()
        self._lay_out()
        self.take_feed()

    def people(self):
        window = self.window_ref
        return {
            row["user_id"]: row["display_name"]
            for row in window.account_dialog.snapshot.get("directory", [])
            if row["workspace_id"] == window.workspace_id
        }

    def open_said(self, channel, message):
        from aedrova.desktop.collaboration import message_link

        window = self.window_ref
        window.collaboration.open_link(message_link(window.workspace_id, channel, message))

    def show_requests(self, workspace, rows, phase):
        """The live build's list. A past build being read keeps its own until it is left."""
        self.asked_for = (workspace, rows, phase)
        if self.past.row is None:
            self._show_live_requests()

    def _show_live_requests(self):
        workspace, rows, phase = self.asked_for
        mine = workspace == self.window_ref.workspace_id
        self.why.show_rows(rows if mine else [], phase)
        self.refit()

    def greet(self):
        self.heading.setText(build_heading.heading(self.window_ref, self.heading_turn))

    def start_over(self):
        self.heading_turn = build_heading.turn(self.window_ref)
        self.show_home()

    def show_home(self):
        self.greet()
        self._leave_past()
        self.viewing = False
        self.return_feed()
        self._lay_out()

    def open_past(self, run_id):
        """An earlier build as its own chat. False when it is not here to show."""
        self._leave_past()
        self.return_feed()
        if not self.past.open(run_id):
            self.show_home()
            return False
        self.viewing = True
        self.past.refresh()
        self._lay_out()
        self.run_area.verticalScrollBar().setValue(0)
        return True

    def show_past(self, task, answer):
        """Called by the past build each time it reads itself again."""
        if self.prompt.text() != task:
            self.set_prompt(task)
        if self.result.text() != answer:
            self.result.setText(answer)
        self.result.setVisible(bool(answer))
        self.waiting.hide()
        self.place_side()

    def follow(self, task):
        """The build being read is running now, so watch it live."""
        self.asked, self.answered = task, ""
        self.window_ref.close_review_panel()
        self.show_run()

    def _leave_past(self):
        if self.past.row is None:
            return
        reviewing = self.past.studio is not None
        self.past.close_run()
        self.why.show_rows([], "")
        self.prompt.clear()
        self.result.clear()
        self.result.hide()
        if reviewing:
            self.window_ref.close_review_panel()

    def signed_out(self):
        self.asked = self.answered = ""
        self.asked_for = ("", [], "")
        self.why.show_rows([], "")
        self.show_home()

    def shows(self, studio):
        """Whether this build's changes belong beside what the page shows."""
        return self.viewing and (self.past.row is None or studio is self.past.studio)

    def set_limit(self, words):
        """Why AI is unavailable, in the line under the composer in place of the typing hint."""
        self.limit_note.setText(words)
        self.limit_note.setVisible(bool(words))
        self.hint.setVisible(not self.viewing and not words)

    def _lay_out(self):
        running = self.viewing
        self.run_area.setVisible(running)
        self.home.setVisible(not running)
        self.extras.setVisible(not running)
        self.hint.setVisible(not running and not self.limit_note.text())
        # With a run above, the composer sits at the foot of the page.
        self.body.setStretch(0, 0 if running else 1)
        self.body.setStretch(self.tail_stretch, 0 if running else 1)
        self.left.setStretch(1, 0 if running else 1)
        self.place_side()
        self.current.setVisible(not running and self.has_run())

    def place_side(self):
        """The panel stays beside a run wherever the window is wide enough for both."""
        shown = self.viewing and self.width() >= 700
        if self.past.row is not None:  # nothing is coming, so no empty panel
            shown = shown and self.side.panel is not None
        self.side.setVisible(shown)
        self.layout().setStretch(1, 6 if shown else 0)

    def take_feed(self):
        window = self.window_ref
        feed, view = window.agent_feed, window.messages
        if not self.holding:
            self.holding = True
            self.stream.addWidget(feed)  # out of the chat row before the row goes
            view.agent_elsewhere = True
            view.show_messages(view.source_messages, force=True)
        self.fit()

    def return_feed(self):
        if not self.holding:
            return
        window = self.window_ref
        feed, view = window.agent_feed, window.messages
        self.holding = False
        self.stream.removeWidget(feed)
        feed.hide()
        feed.set_quiet(False)
        feed.setParent(view)
        view.agent_elsewhere = False
        view.refresh_agent()

    def set_prompt(self, text):
        """A bubble as wide as its words, up to a readable line, and as tall as they wrap."""
        self.prompt.setText(text)
        self.size_prompt()

    def size_prompt(self):
        """Never wider than the run beside it: the preview panel takes room after the send."""
        text = self.prompt.text()
        if not text:
            return
        self.prompt.ensurePolished()
        metrics = self.prompt.fontMetrics()
        longest = max(metrics.horizontalAdvance(line) for line in text.splitlines() or [""])
        room = self.run_area.viewport().width() - 48  # the run page's side margins
        self.prompt.setFixedWidth(max(160, min(560, room, longest + 32)))
        self.prompt.setFixedHeight(self.prompt.heightForWidth(self.prompt.width()))

    def fit(self):
        """Size the live view to what it holds; the page around it does the scrolling."""
        if not self.holding:
            return
        self.run_area.widget().update()  # shadows reach past their cards, so redraw them all
        feed = self.window_ref.agent_feed
        feed.set_quiet(True)  # again each time: rows and steps arrive as the run goes
        text = bool(feed.toPlainText())
        self.waiting.setVisible(not text and self.result.isHidden())
        feed.setVisible(text)
        if not text:
            return
        bar = self.run_area.verticalScrollBar()
        follow = bar.value() >= bar.maximum() - 24
        self.run_area.widget().layout().activate()
        width = min(self.run_column.width(), self.run_area.viewport().width() - 48)
        feed.content_height(width)
        if follow:
            QTimer.singleShot(0, self, lambda: bar.setValue(bar.maximum()))

    def refit(self):
        self.size_prompt()
        self.fit()

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() == QEvent.Type.Resize and watched is self.run_area.viewport():
            QTimer.singleShot(0, self, self.refit)
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.place_side()
        self.fit()

    def show_result(self, text):
        """The live view clears when a reply is done; the reply itself stays here."""
        self.answered = text
        if self.viewing and self.past.row is None:
            self.result.setText(text)
            self.result.show()
            self.fit()

    def show_recent(self, shown):
        self.recent.setVisible(shown)
        assign(self.sessions_heading, "chevron" if shown else "chevron_right")
        self.sessions_heading.setIconSize(QSize(14, 14))

    def start_with(self, words):
        editor = self.composer.editor
        if not editor.toPlainText().strip():
            editor.setPlainText(words)
        editor.moveCursor(QTextCursor.MoveOperation.End)
        editor.setFocus()

    def refresh(self):
        """Lists this person's recent builds."""
        while self.sessions.count():
            item = self.sessions.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        needle = self.search.text().strip().lower()
        runs = self.past_runs(needle)
        if self.sort.currentData() == "Name":
            runs.sort(key=lambda run: str(run["task"]).lower())
        self.run_cards = {run["id"]: self.run_card(run) for run in runs}
        anything = bool(self.run_cards or needle)
        for control in (self.search, self.sort, self.grid_button, self.list_button):
            control.setVisible(anything)
        if not self.run_cards:
            empty = "No builds match." if needle else "Nothing built yet. Describe something above."
            self.sessions.addWidget(label(empty, "muted"), 0, 0)
        columns = 1 if self.list_button.isChecked() else 3
        for position, card in enumerate(self.run_cards.values()):
            self.sessions.addWidget(card, position // columns, position % columns)
        for column in range(columns):
            self.sessions.setColumnStretch(column, 1)

    def past_runs(self, needle):
        """This person's recent builds, the same ones the sidebar lists."""
        agent_runs = getattr(self.window_ref, "agent_runs", None)
        rows = agent_runs.rows() if agent_runs else []
        found = [r for r in rows if needle in str(r["task"]).lower()]
        return sorted(found, key=lambda r: r.get("updated", 0), reverse=True)[:12]

    def run_card(self, run):
        from aedrova.desktop.agent_runs import STATUS, ElidedLabel, short_task

        card = QPushButton()
        card.setObjectName("SessionCard")
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setMinimumHeight(84)
        word = STATUS.get(run["state"], run["state"])
        card.setAccessibleName(f"{short_task(run['task'])}. {word}.")
        card.setToolTip(str(run["task"]))
        column = QVBoxLayout(card)
        column.setContentsMargins(14, 12, 14, 12)
        column.setSpacing(6)
        name = ElidedLabel(short_task(run["task"], 80))
        name.setText(name.full)
        name.setObjectName("SessionCardTitle")
        when = datetime.fromtimestamp(run.get("updated", 0))
        state = label(f"{word} \u00b7 {when:%b} {when.day}", "muted")
        for part in (name, state):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            column.addWidget(part)
        card.clicked.connect(lambda _=False, r=run["id"]: self.window_ref.agent_runs.open_run(r))
        return card

    def set_reference(self, workspace, item):
        self.pinned, self.pinned_workspace = (item,), workspace
        words = " ".join(item.preview.split())
        words = words if len(words) <= 70 else words[:69] + "…"
        author = item.label.rsplit("· ", 1)[-1]
        whose = "your message" if author == "You" else author
        self.reference.setText(f"Building on {whose}: “{words}”")
        self.reference.setToolTip(item.preview)
        self.reference_row.show()
        self.composer.editor.setFocus()

    def clear_reference(self):
        self.pinned, self.pinned_workspace = (), ""
        self.reference_row.hide()

    def submit(self, text):
        window = self.window_ref
        asked = text
        if window.connected and window.connected.active:
            from aedrova.agents.context import build_command
            from aedrova.desktop.build_reference import agent_prefix
            from aedrova.dots.client import mention, mention_match

            prefix = agent_prefix(window)
            buds = [
                row
                for row in window.account_dialog.snapshot.get("dots", [])
                if row["workspace_id"] == window.workspace_id
            ]
            # Build is where you ask the agent, so a plain sentence is addressed to it.
            bud = mention(text, buds)
            if bud and (found := mention_match(text, bud)):  # Build always goes to the agent
                text = " ".join((text[: found.start()] + " " + text[found.end() :]).split())
            if build_command(text, prefix[1:]) is None:
                text = f"{prefix} {text}"
            pinned = self.pinned if self.pinned_workspace == window.workspace_id else ()
            self.composer.sent_as = (text, asked)
            if window.start_agent_request(text, composer=self.composer, pinned=pinned):
                self.clear_reference()
                self.asked, self.answered = asked, ""
                self.asked_for = ("", [], "")
                window.close_review_panel()  # the last build's preview is not this one's
                self.show_run()
            return  # a refusal says why itself, and the draft stays
        window.notify("Saved locally. Agent execution isn’t connected in demo mode.")
        self.composer.clear()


def install(window, header_layout):
    """Adds the mode switch and the Build page to the window, then wires them together."""
    switch = ModeSwitch()
    page = BuildPage(window)
    window.mode_switch = switch
    window.build_page = page
    window.build_composer = page.composer
    window.pages.addWidget(page)
    window.build_index = window.pages.indexOf(page)
    window.agent_feed.changed.connect(lambda: QTimer.singleShot(0, page, page.fit))
    hidden_in_build = (window.top_tabs,)

    def set_mode(mode):
        switch.set_mode(mode)
        if mode == BUILD:
            page.refresh()
            window.pages.setCurrentIndex(window.build_index)
            window.primary_navigation.hide()
            if page.has_run():
                page.show_run()
            else:
                page.show_home()
        else:
            page.return_feed()
            window.select_tab(window.last_tab)
        for widget in hidden_in_build:
            widget.setVisible(mode != BUILD)
        for name in ("space_symbol", "channel_topic", "thread_picker", "share_button"):
            widget = getattr(window, name, None)
            if widget is not None:
                widget.setVisible(mode != BUILD)
        if mode == BUILD:
            window.channel_title.setText("Build")
        else:
            window.channel_title.setText(window.channel.name)

    original = window.select_tab
    window.last_tab = 0

    def select_tab(index):
        page.return_feed()
        original(index)
        window.last_tab = index
        if switch.mode != COLLABORATE:
            switch.set_mode(COLLABORATE)
            for widget in hidden_in_build:
                widget.setVisible(True)
            for name in ("space_symbol", "channel_topic", "share_button"):
                widget = getattr(window, name, None)
                if widget is not None:
                    widget.setVisible(True)

    window.select_tab = select_tab
    window.set_mode = set_mode
    switch.changed.connect(set_mode)
    from aedrova.desktop.dialogs import row_button

    window.home_button = row_button("home", "Home")
    window.home_button.setAccessibleName("Home")
    window.home_button.clicked.connect(lambda: set_mode(BUILD))
    side = window.sidebar.layout()
    side.insertWidget(side.indexOf(window.nav_threads_button), window.home_button)
    window.home_button.hide()  # the Build side of the switch is Home
    window.brand_lockup.parentWidget().hide()  # the design opens the sidebar with the switch
    margins = side.contentsMargins()
    margins.setTop(51)  # where the mock puts the switch, under its window controls
    side.setContentsMargins(margins)
    side.insertWidget(0, switch, 0, Qt.AlignmentFlag.AlignHCenter)
