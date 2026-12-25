"""Compact agent transcript: public messages and expandable tool activity."""

import json
import re
import webbrowser
from datetime import datetime
from math import ceil
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from aedrova.agents import tool_calls
from aedrova.desktop.agent_activity import AgentClock, activity_icon
from aedrova.desktop.agent_components import (
    ApprovalCard,
    ApprovalLog,
    Card,
    ChoiceCard,
    FourDots,
    PromptCard,
    StepChecklist,
    StepIcon,
    StepSummary,
    UpdateRow,
)
from aedrova.desktop.brand import BrandMark
from aedrova.desktop.conversation import human_time
from aedrova.desktop.icons import assign
from aedrova.desktop.materials import system_font
from aedrova.desktop.response_view import ResponseView
from aedrova.desktop.run_timeline import RunTimeline
from aedrova.desktop.working_line import WorkingLine
from aedrova.desktop.working_spot import LivingSpot


class ActivityRow(QFrame):
    file_requested = Signal(str)
    reply_action = Signal(object, str)

    def __init__(
        self,
        summary,
        details="",
        *,
        tool=False,
        pending=False,
        author="Aedrova",
        character_config=None,
        markdown=True,
        streaming=False,
    ):
        super().__init__()
        self.sent_at = datetime.now().astimezone()
        self.summary = summary
        self.character_config = dict(character_config) if character_config else None
        self.response_id = None
        self.rating = ""
        self.copied = False
        self.file_summary = None
        self.streaming = streaming
        self.choice_card = None
        self.actions_label = None
        self.pending = pending
        self.status = "running" if pending else "done"
        if not pending and details.startswith("$ "):
            self.status = "done" if details.splitlines()[-1] == "Exit code: 0" else "failed"
        self.setObjectName("AgentMessage")
        if tool:
            outer = QVBoxLayout(self)
            outer.setContentsMargins(74, 2, 20, 10)
            container = QFrame()
            container.setObjectName("AgentTool")
            outer.addWidget(container)
            layout = QVBoxLayout(container)
            layout.setContentsMargins(12, 8, 12, 8)
        else:
            layout = QVBoxLayout(self)
            layout.setContentsMargins(2, 4, 2, 8)
        layout.setSpacing(6)
        self.toggle = None
        self.details = None
        self.avatar = self.identity = self.timestamp = self.body_layout = None
        if tool:
            self.toggle = QPushButton()
            self.toggle.setObjectName("AgentDisclosure")
            self.toggle.setCheckable(True)
            self.toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            self.toggle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            self.toggle.setMinimumHeight(28)
            self.toggle.setAccessibleName("Expand command activity")
            self.toggle.toggled.connect(self.expand)
            layout.addWidget(self.toggle)
            self.details = QPlainTextEdit()
            self.details.setReadOnly(True)
            self.details.setObjectName("AgentCommandOutput")
            self.details.setAccessibleName("Command and output")
            self.details.setMaximumHeight(160)
            self.details.document().documentLayout().documentSizeChanged.connect(self.resize_output)
            self.details.setPlainText(details[:20000])
            self.details.hide()
            layout.addWidget(self.details)
            self.expand(False)
        else:
            layout.setContentsMargins(28, 10, 20, 12)
            layout.setSpacing(6)
            body = QHBoxLayout()
            body.setSpacing(12)
            if self.character_config:
                from aedrova.desktop.ai_teammates import Character

                avatar = Character(
                    self.character_config,
                    reduced_motion=QApplication.instance().property("reduceMotion") is True,
                )
                avatar.setFixedSize(34, 32)
            else:
                avatar = BrandMark(34)
            self.avatar, self.body_layout = avatar, body
            body.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)
            column = QVBoxLayout()
            self.column = column
            column.setSpacing(6)
            header = QHBoxLayout()
            self.header = header
            header.setSpacing(12)
            self.author = QLabel(author)
            self.author.setTextFormat(Qt.TextFormat.PlainText)
            self.author.setFont(system_font(14))
            self.author.setStyleSheet("font-weight: 600;")
            self.author.setAccessibleName("Agent sender: " + author)
            self.timestamp = QLabel(human_time(self.sent_at.strftime("%Y-%m-%d %H:%M")))
            self.timestamp.setProperty("role", "muted")
            self.timestamp.setObjectName("MessageTimestamp")
            self.timestamp.setFont(system_font(11))
            self.timestamp.setToolTip(self.sent_at.strftime("%A, %B %d, %Y at %I:%M:%S %p %Z"))
            header.addWidget(self.author)
            identity = QLabel("Agent")
            identity.setObjectName("AgentIdentity")
            identity.setAccessibleName("Agent")
            self.identity = identity
            header.addWidget(identity)
            header.addWidget(self.timestamp)
            header.addStretch()
            column.addLayout(header)
            if markdown:
                from aedrova.desktop.response_view import ResponseView

                self.message = ResponseView(system_font(14))
                self.message.linkActivated.connect(self.open_source)
                self.message.linkHovered.connect(self.show_action_tooltip)
                self.set_message(summary)
            else:
                self.message = QLabel(summary)
                self.message.setFont(system_font(14))
                self.message.setTextFormat(Qt.TextFormat.PlainText)
                self.message.setTextInteractionFlags(
                    Qt.TextInteractionFlag.TextSelectableByMouse
                    | Qt.TextInteractionFlag.TextSelectableByKeyboard
                    | Qt.TextInteractionFlag.LinksAccessibleByMouse
                    | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
                )
                self.message.linkActivated.connect(self.open_source)
                self.message.linkHovered.connect(self.show_action_tooltip)
                self.message.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                self.message.setMargin(0)
                self.message.setWordWrap(True)
                self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self.message.setAccessibleName("Agent update")
            column.addWidget(self.message)
            body.addLayout(column, 1)
            layout.addLayout(body)

    def set_message(self, text):

        from aedrova.desktop.conversation import markdown_html
        from aedrova.desktop.documents import split_documents
        from aedrova.desktop.response_actions import response_parts, streaming_body

        body = streaming_body(text) if self.streaming else text
        options = None
        if self.response_id:
            body, options = response_parts(text)
        body, documents = split_documents(body, streaming=self.streaming)
        self.message.setProperty("aedrovaSourceText", body)
        self.message.setProperty("aedrovaDocuments", documents)
        self.message.setProperty("aedrovaReplyOptions", options)
        self.message.setProperty("aedrovaReplyRating", self.rating)
        self.message.setProperty("aedrovaFileSummary", self.file_summary)
        self.message.setProperty("aedrovaTranslatingStream", self.streaming or self.pending)
        self.message.setProperty("aedrovaPlainReply", self.choice_card is not None)
        if not isinstance(self.message, ResponseView):
            return
        self.message.render(
            body,
            streaming=self.streaming,
            options=options,
            rating=self.rating,
            file_summary=self.file_summary,
            copied=self.copied,
            documents=documents,
            plain=self.choice_card is not None,
        )
        if self.choice_card is not None:
            # Choices are buttons below the answer; ratings and actions sit under them.
            from aedrova.desktop.conversation import markdown_html

            self.actions_label.setText(
                markdown_html(
                    "",
                    base_font=self.message.base_font,
                    agent=True,
                    options=(),
                    rating=self.rating,
                    file_summary=self.file_summary,
                    copied=self.copied,
                    documents=documents,
                )
            )

    def install_choices(self, options):
        """Replace the choice links with buttons and a text box under the answer."""
        if self.choice_card is not None or not options:
            return None
        self.choice_card = ChoiceCard(options)
        self.actions_label = QLabel()
        self.actions_label.setTextFormat(Qt.TextFormat.RichText)
        self.actions_label.setFont(system_font(14))
        self.actions_label.linkActivated.connect(self.open_source)
        self.actions_label.linkHovered.connect(self.show_action_tooltip)
        self.actions_label.setAccessibleName("Response actions")
        self.actions_label.setFixedHeight(32)
        self.actions_label.setAlignment(Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft)
        index = self.column.indexOf(self.message) + 1
        self.column.insertWidget(index, self.choice_card)
        self.column.insertWidget(index + 1, self.actions_label)
        return self.choice_card

    def show_action_tooltip(self, link):
        from aedrova.desktop.response_actions import HoverTip, reply_action_label

        if getattr(self, "hover_tip", None) is None:
            self.hover_tip = HoverTip(self)
        label = reply_action_label(link, copied=self.copied, rating=self.rating)
        if self.response_id and label:
            self.hover_tip.move((link, label), label, self.message)
        else:
            self.hover_tip.leave()

    def open_source(self, value):
        from aedrova.desktop.response_actions import ACTION_PREFIX, FILE_PREFIX, SOURCE_PREFIX

        if value.startswith(FILE_PREFIX):
            self.file_requested.emit(value.removeprefix(FILE_PREFIX))
            return
        if value.startswith((ACTION_PREFIX, SOURCE_PREFIX)):
            if self.response_id:
                self.reply_action.emit(self, value)
            return
        try:
            parsed = urlsplit(value)
            if (
                parsed.scheme == "https"
                and parsed.hostname
                and not (parsed.username or parsed.password)
            ):
                webbrowser.open(value)
        except ValueError:
            return

    def resize_output(self, size):
        height = ceil(size.height() * self.details.fontMetrics().lineSpacing()) + 16
        self.details.setFixedHeight(min(160, max(60, height)))

    def expand(self, expanded):
        marker = {"running": "◦", "done": "✓", "failed": "!", "stopped": "□"}[self.status]
        assign(self.toggle, activity_icon(self.summary))
        self.toggle.setText(f"{marker}  {self.summary}")
        self.toggle.setToolTip(self.summary)
        card = self.toggle.parentWidget()
        if card is not None:
            card.setProperty("state", self.status)
            card.style().unpolish(card)
            card.style().polish(card)
        self.details.setVisible(expanded)
        self.toggle.setAccessibleDescription("Expanded" if expanded else "Collapsed")

    def complete(self, summary, details):
        self.summary, self.pending = summary, False
        self.status = "done" if details.splitlines()[-1] == "Exit code: 0" else "failed"
        self.details.setPlainText(details[:20000])
        self.expand(self.toggle.isChecked())


class AgentStream(QScrollArea):
    changed = Signal()
    reply_action = Signal(object, str)
    file_requested = Signal(str)
    choice_requested = Signal(str, str, bool, str)

    def __init__(self):
        super().__init__()
        self.setObjectName("AgentStream")
        self.setAccessibleName("Agent updates and actions")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMaximumHeight(230)
        self.setMinimumHeight(70)
        content = QWidget()
        content.setObjectName("AgentStreamContent")
        self.layout = QVBoxLayout(content)
        self.layout.setContentsMargins(2, 0, 8, 0)
        self.layout.setSpacing(7)
        self.layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.setWidget(content)
        self.status_row = None
        self.tail = None  # the working dots, always the last thing in the stream
        self.status_controls = None
        self.personal_steps = None  # (labels, flow) written for this request, once they arrive
        self.author_name = "Aedrova"
        self.character_config = None
        self.inline = False
        self.rows = []
        self.running = {}
        self.typed = {}  # the agent's messages being typed out, by item
        self.timeline = RunTimeline(self)  # the run card reads these events
        from aedrova.desktop.run_card import RunCard

        self.run_card = RunCard(self.timeline)
        self.run_card.changed.connect(self.changed)
        self.layout.insertWidget(0, self.run_card)
        self.scroll_timer = QTimer(self)
        self.scroll_timer.setSingleShot(True)
        self.scroll_timer.timeout.connect(self.scroll_latest)
        self.hide()

    def sizeHint(self):  # noqa: N802
        return QSize(600, self.height() if self.inline else 230)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(100, self.height() if self.inline else 70)

    def personalize(self, labels, flow):
        """Show the steps written for this request, now or as soon as the task list exists."""
        self.personal_steps = (list(labels), flow)
        checklist = getattr(self.status_row, "checklist", None)
        if checklist is not None:
            checklist.personalize(*self.personal_steps)

    quiet = False

    def set_quiet(self, on):
        """A plain log for the Build page: no mascot, badges, clock or moving ornaments."""
        self.quiet = on
        self.measured = None
        if self.run_card.quiet != on:
            self.run_card.quiet = on
            inset = 0 if on else 10  # Build keeps one left edge for everything
            self.run_card.head.layout().setContentsMargins(inset, 0, 10, 0)
            self.run_card.lines.setContentsMargins(inset, 4, 10, 8)
            self.run_card.refresh()
        self.run_card.layout().setContentsMargins(*((0, 2, 0, 8) if on else (74, 2, 20, 8)))
        for row in [*self.rows, self.status_row]:
            if row is None:
                continue
            if getattr(row, "is_update", False):
                margins = row.layout().contentsMargins()
                margins.setLeft(0 if on else 74)
                row.layout().setContentsMargins(margins)
                continue
            if not isinstance(row, ActivityRow):  # approval and question cards
                if isinstance(row, Card):
                    row.layout().setContentsMargins(*((0, 4, 0, 8) if on else (74, 4, 20, 8)))
                continue
            for part in (row.avatar, row.identity, row.timestamp):
                if part is not None:
                    part.setVisible(not on)
            if row.body_layout is not None:
                row.layout().setContentsMargins(*((0, 6, 0, 8) if on else (28, 10, 20, 12)))
            elif row.toggle is not None:
                row.layout().setContentsMargins(*((0, 2, 0, 8) if on else (74, 2, 20, 10)))
        if self.status_row is not None:
            self.status_row.setVisible(not on)  # Build says it once, in the line at the foot
        if self.tail is not None:
            self.settle_tail()
        checklist = getattr(self.status_row, "checklist", None)
        if checklist is not None:
            checklist.quiet = on
            # A to-do list reads as one object: a hairline box, as in the reference tools.
            checklist.setObjectName("RunSteps" if on else "")
            checklist.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, on)
            checklist.column.setContentsMargins(*((12, 10, 12, 10) if on else (0, 0, 0, 0)))
            checklist.style().unpolish(checklist)
            checklist.style().polish(checklist)
            for icon in checklist.findChildren(StepIcon):
                icon.quiet = on
                icon.update()
            checklist.sync_timer()

    def clear(self):
        self.timeline.reset()
        self.retired_updates = []
        self.personal_steps = None
        self.typed, self.doing = {}, ""
        self.resolve_cards()
        self.scroll_timer.stop()
        if self.status_controls:
            self.status_controls.hide()
            self.status_controls.setParent(self)
        self.status_row = None
        self.hide_tail()
        for row in self.rows:
            self.layout.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows.clear()
        self.running.clear()
        self.changed.emit()

    def toPlainText(self):  # noqa: N802
        return "\n".join(row.summary for row in self.rows)

    def appendPlainText(self, text):  # noqa: N802
        self.add_row(
            ActivityRow(
                text[:50000],
                author=self.author_name,
                character_config=self.character_config,
                markdown=False,
            )
        )

    def add_row(self, row):
        bar = self.verticalScrollBar()
        follow = bar.value() >= bar.maximum() - 8
        self.rows.append(row)
        if self.tail is not None:
            self.layout.insertWidget(self.layout.indexOf(self.tail), row)
        else:
            self.layout.addWidget(row)
        if len(self.rows) > 100:
            old = self.rows.pop(1 if self.rows[0] is self.status_row else 0)
            self.running = {key: value for key, value in self.running.items() if value is not old}
            self.layout.removeWidget(old)
            old.hide()
            old.deleteLater()
        if row.toggle:
            row.toggle.toggled.connect(lambda *_: self.changed.emit())
        self.show()
        self.changed.emit()
        if follow:
            self.scroll_timer.start(0)

    def scroll_latest(self):
        if self.inline:
            return
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    def finish_pending(self):
        if self.timeline.state == "running":
            self.timeline.finish("stopped")
        for row in self.running.values():
            row.pending = False
            row.status = "stopped"
            row.summary = "Ended · " + row.summary.removeprefix("Running ")
            row.expand(row.toggle.isChecked())
        self.running.clear()

    def show_working(self, text):
        """Name what the agent is doing now: a tool call, a command, or plain work."""
        line = getattr(self.status_row, "working", None)
        if line is None:
            return
        self.doing = ""
        parsed = tool_calls.parse(text)
        if parsed:
            self.doing = tool_calls.sentence(parsed)
            line.set_state(self.doing, parsed[0])
        elif text.startswith("Running:"):
            self.doing = "Running a command"
            line.set_state(self.doing)
        elif text.startswith("$ "):
            line.set_state("Working")

    def live_item(self, kind, key, text):
        self.timeline.live(kind, key, text)
        row = self.status_row
        if row is None:
            return
        if kind == "terminal":
            row.checklist.inspect_output(key, "Terminal", text)
        elif kind == "message":
            typed = self.typed.get(key)
            if typed not in self.rows:
                last = next((r for r in reversed(self.rows) if isinstance(r, UpdateRow)), None)
                typed = self.typed[key] = UpdateRow("", first=last is None)
                self.fit_update(typed)
                typed.type_out(text)
                self.add_row(typed)
                if last is not None:
                    last.live = False
                    last.set_older()
            else:
                typed.type_out(text)
            self.changed.emit()

    def fit_update(self, row):
        """Build has no avatar column, so its words start at the edge."""
        if self.quiet:
            margins = row.layout().contentsMargins()
            margins.setLeft(0)
            row.layout().setContentsMargins(margins)

    def add_event(self, text):
        self.timeline.event(text)
        self.show_working(text)
        try:
            self.record_event(text)
        finally:
            self.sync_now()

    def record_event(self, text):
        if tool_calls.parse(text):
            return  # the line beside the name says it; the task list stays about steps
        checklist = getattr(self.status_row, "checklist", None)
        if checklist is not None:
            checklist.observe(text)
            if text.startswith("$ "):
                checklist.inspect_output(str(uuid4()), "Terminal", text)
            elif text.startswith("Files changed:"):
                try:
                    changes = json.loads(text.partition(":")[2])
                    for change in changes[:6]:
                        if isinstance(change, dict) and change.get("path"):
                            path = str(change["path"])
                            checklist.inspect_output(
                                "file:" + path, path, str(change.get("diff") or "File changed")
                            )
                except (ValueError, TypeError):
                    pass
            return
        if text.startswith("Running:"):
            command = text.removeprefix("Running:").strip()
            row = ActivityRow("Running " + command[:180], command, tool=True, pending=True)
            self.running[command] = row
            self.add_row(row)
        elif text.startswith("$ "):
            lines = text.splitlines()
            command = lines[0][2:]
            code = lines[-1] if lines[-1].startswith("Exit code:") else "Command finished"
            summary = command[:180] + " · " + code
            row = self.running.pop(command, None)
            if row:
                row.complete(summary, text)
                self.changed.emit()
            else:
                self.add_row(ActivityRow(summary, text, tool=True))
        elif text.startswith("Files changed:"):
            try:
                files = json.loads(text.split(":", 1)[1])
                names = [Path(item["path"]).name for item in files]
                summary = "Edited " + ", ".join(names[:6])
                details = "\n".join(str(item["path"]) for item in files)
            except (ValueError, TypeError, KeyError):
                summary, details = "Updated project files", text
            self.add_row(ActivityRow(summary, details, tool=True))
        else:
            self.appendPlainText(text)

    def make_inline(self):
        self.inline = True
        self.setMaximumHeight(16777215)
        self.setMinimumHeight(0)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(2)

    def measured_state(self, width):
        """Everything that can change the height. Cheap, and it disturbs no layout."""
        state = [width, len(self.rows), self.inline]
        for child in self.widget().findChildren(QWidget):
            hint = child.sizeHint()
            text = child.text() if isinstance(child, (QLabel, QAbstractButton)) else ""
            state.append((child.isHidden(), hint.width(), hint.height(), hash(text)))
        return state

    def content_height(self, width):
        # The message list asks on every repaint, and the working spot repaints many times
        # a second. Re-measuring invalidates layouts, which costs far more than the spot.
        state = self.measured_state(width)
        measured = getattr(self, "measured", None)
        if measured is not None and measured[0] == state:
            return measured[1]
        width = max(100, width)
        self.widget().setFixedWidth(width)
        self.layout.invalidate()
        self.layout.activate()
        margins = self.layout.contentsMargins()
        inner_width = width - margins.left() - margins.right()
        heights = []
        for index in range(self.layout.count()):
            child = self.layout.itemAt(index).widget()
            if child.isHidden():
                continue
            layout = child.layout()
            layout.invalidate()
            measured_height = layout.totalHeightForWidth(inner_width)
            if measured_height < 0:
                measured_height = layout.totalSizeHint().height()
            if self.inline and isinstance(child, UpdateRow):
                # Qt may give a wrapped rich-text update less than its measured height.
                child.setMinimumHeight(measured_height)
            heights.append(measured_height)
        height = max(
            1,
            margins.top()
            + margins.bottom()
            + sum(heights)
            + self.layout.spacing() * max(0, len(heights) - 1),
        )
        if self.inline:
            self.widget().setFixedHeight(height)
            self.setFixedHeight(height)
        self.layout.activate()
        self.measured = (self.measured_state(width), height)  # as it is after laying out
        return height

    def add_approval(self, tool, data, *, can_always=False, **where):
        """An inline Allow once / Always allow / Deny card. The caller waits for `decided`.

        Earlier decided approvals fold into one summary row first, so only the question that
        is waiting takes up room and the agent's own progress stays in view.
        """
        self.fold_decided_approvals()
        card = ApprovalCard(tool, data, can_always=can_always, **where)
        step = self.timeline.needs_you("approval", f"Needs your approval \u00b7 {tool}")
        card.decided.connect(lambda allowed=True, *_: self.timeline.answered(step, bool(allowed)))
        card.decided.connect(lambda *_: self.changed.emit())  # the list and the pill follow
        self.add_row(card)
        return card

    def attach_card(self, card):
        """Put a card under the reply and keep the stream sized to it as it changes."""
        self.reply_row.column.addWidget(card)
        card.changed.connect(self.changed)
        self.changed.emit()

    MAX_UPDATES = 20

    def add_narration(self, text):
        """A short update from the agent, kept in order. A repeat of the last one is skipped."""
        last = next((row for row in reversed(self.rows) if isinstance(row, UpdateRow)), None)
        if last is not None and last.text() == text:
            last.live = False
            return
        self.fold_decided_approvals()  # approvals decided before this update become one line
        checklist = getattr(self.status_row, "checklist", None)
        if checklist is not None:
            # During the building itself, an update reports finished work: move to the next
            # written step. Before the work starts, or on its last step, nothing moves.
            checklist.advance_work()
            self.sync_now()
        opening = " ".join(re.sub(r"[*`]", "", text).split())[:24]
        if last is not None and last.live:
            typed = " ".join(re.sub(r"[*`]", "", last.text()).split())
            if typed.startswith(opening):
                last.live = False  # it was typed out here already, so it stays as it is
                return
        follows_an_update = bool(self.rows) and isinstance(self.rows[-1], UpdateRow)
        self.add_row(UpdateRow(text, first=not follows_an_update))
        if last is not None:
            last.set_older()
        updates = [row for row in self.rows if isinstance(row, UpdateRow)]
        for old in updates[: -self.MAX_UPDATES]:
            self.remove_row(old)

    def fold_decided_approvals(self):
        trailing = []
        for row in reversed(self.rows):
            if isinstance(row, ApprovalLog) or (isinstance(row, ApprovalCard) and row.resolved):
                trailing.append(row)
            else:
                break
        decided = [row for row in reversed(trailing) if isinstance(row, ApprovalCard)]
        log = next((row for row in trailing if isinstance(row, ApprovalLog)), None)
        # One decided approval is already a single quiet line; a summary of one is heavier
        # than the line it replaces. Fold only when there is something to gather.
        if not decided or (log is None and len(decided) < 2):
            return
        for card in decided:
            self.remove_row(card)
        if log is None:
            log = ApprovalLog()
            self.add_row(log)
        for card in decided:
            log.absorb(card)

    def waiting_on_person(self):
        return any(not card.resolved for card in self.cards())

    def waiting_text(self):
        """What the agent is waiting for, or nothing when it is simply working."""
        for card in self.cards():
            if not card.resolved:
                if isinstance(card, ApprovalCard):
                    return "Needs your approval"
                return "Needs your answer"
        return ""

    def add_prompt(self, question):
        """The agent's clarifying question as buttons and a text box."""
        card = PromptCard(question)
        step = self.timeline.needs_you("question", "The agent asked you a question")
        card.submitted.connect(lambda *_: self.timeline.answered(step))
        card.changed.connect(self.changed)
        card.submitted.connect(lambda *_: self.changed.emit())
        self.add_row(card)
        card.focus_first()
        return card

    def remove_row(self, row):
        if row in self.rows:
            self.rows.remove(row)
        self.layout.removeWidget(row)
        row.hide()
        row.deleteLater()
        self.changed.emit()

    def cards(self):
        return [row for row in self.rows if isinstance(row, (ApprovalCard, PromptCard))]

    def resolve_cards(self):
        """Deny anything still waiting, so no run is left blocked on a hidden card."""
        for card in self.cards():
            if isinstance(card, ApprovalCard) and not card.resolved:
                card.resolve(False)

    def install_status_controls(self, controls):
        self.status_controls = controls
        controls.setParent(self)
        controls.hide()

    def set_status(self, author, text):
        self.author_name = author
        if self.status_row is None:
            self.status_row = ActivityRow(
                text, author=author, character_config=self.character_config
            )
            self.status_row.message.hide()
            self.status_row.working = WorkingLine("Working")
            self.status_row.header.insertWidget(2, self.status_row.working)
            if self.status_controls is not None:
                self.status_row.column.addWidget(self.status_controls)
                self.status_controls.show()
            self.show_tail()
            self.status_row.checklist = StepChecklist()
            self.status_row.checklist.changed.connect(self.changed)
            self.status_row.column.addWidget(self.status_row.checklist)
            self.status_row.checklist.observe(text)
            if self.personal_steps:
                self.status_row.checklist.personalize(*self.personal_steps)
            self.add_row(self.status_row)
            self.status_row.setVisible(not self.quiet)
            self.sync_now()
        else:
            self.status_row.summary = text
            self.status_row.checklist.observe(text)
            self.sync_now()

    def show_tail(self):
        """Four dots under the latest thing the agent said, in line with its text."""
        if self.tail is None:
            self.tail = QWidget()
            line = QHBoxLayout(self.tail)
            line.setContentsMargins(76, 0, 0, 2)  # the text column: padding, avatar, gap
            self.tail.dots = FourDots()
            line.addWidget(self.tail.dots)
            self.tail.spot = LivingSpot()
            line.addWidget(self.tail.spot)
            self.tail.now = WorkingLine("Working")
            line.addWidget(self.tail.now)
            self.tail.clock = AgentClock()
            line.addWidget(self.tail.clock)
            line.addStretch()
            self.layout.addWidget(self.tail)
        self.tail.show()
        self.settle_tail()
        return self.tail.dots

    def settle_tail(self):
        """Build ends with the living spot. A chat reply keeps its four dots."""
        self.tail.dots.setVisible(not self.quiet)
        self.tail.spot.setVisible(self.quiet)
        self.tail.now.setVisible(self.quiet)
        source = self.status_controls and self.status_controls.findChild(AgentClock)
        if source and source.started is not None:
            self.tail.clock.started = source.started  # one clock, from when it was sent
        self.tail.clock.set_active(self.quiet)
        self.sync_now()
        margins = (0, 6, 0, 6) if self.quiet else (76, 0, 0, 2)
        self.tail.layout().setContentsMargins(*margins)

    doing = ""

    def sync_now(self):
        """The live line at the foot of a build: the command or tool in use, else the step."""
        if self.tail is None:
            return
        checklist = getattr(self.status_row, "checklist", None)
        step = checklist.current() if checklist is not None else None
        words = "Working"
        if step is not None:
            words = "Making changes" if step["key"] == "build" else step["label"]
        words = self.doing or words
        if self.tail.now.text != words:
            self.tail.now.set_state(words)

    def hide_tail(self):
        if self.tail is not None:
            self.layout.removeWidget(self.tail)
            self.tail.hide()
            self.tail.deleteLater()
            self.tail = None

    def record_work(self, text):
        """The task list is the single record of progress; no repeated sentences."""
        return False

    def collect_updates(self):
        """Keep what the agent said so far, so the finished answer can fold it away."""
        said = [row.text() for row in self.rows if isinstance(row, UpdateRow) and not row.live]
        if said:
            self.retired_updates = said

    def retire_status(self):
        """Fold the live status row into the answer so nothing jumps when it arrives."""
        steps = []
        self.collect_updates()
        for update in [row for row in self.rows if isinstance(row, UpdateRow)]:
            self.remove_row(update)  # the answer takes over; the story is kept in its summary
        row = self.status_row
        if row is None:
            return steps
        if getattr(row, "checklist", None):
            row.checklist.finish()
            steps = [dict(s) for s in row.checklist.steps]
        self.layout.removeWidget(row)
        if row in self.rows:
            self.rows.remove(row)
        if self.status_controls:
            self.status_controls.hide()
            self.status_controls.setParent(self)
        row.hide()
        row.deleteLater()
        self.status_row = None
        return steps

    def attach_summary(self, steps):
        reply = getattr(self, "reply_row", None)
        said = getattr(self, "retired_updates", [])
        if reply is None or (len(steps) < 2 and not said) or getattr(reply, "step_summary", None):
            return
        summary = StepSummary(steps, updates=said)
        self.retired_updates = []
        summary.changed.connect(self.changed)
        reply.step_summary = summary
        reply.column.insertWidget(1, summary)

    def finish_with_result(self, text, *, file_summary=None, outcome="done"):
        self.timeline.finish(outcome)
        self.resolve_cards()
        self.collect_updates()  # before the live rows are cleared away
        content = self.widget()
        content.setUpdatesEnabled(False)  # one clean repaint, never a half-built answer
        try:
            for transient in list(self.rows):
                if transient is self.status_row or getattr(transient, "is_reply", False):
                    continue
                self.layout.removeWidget(transient)
                self.rows.remove(transient)
                transient.hide()
                transient.deleteLater()
            steps = self.retire_status()
            self.hide_tail()
            self.set_reply(text)
            reply = self.reply_row
            if reply:
                self.attach_summary(steps)
                reply.response_id = "agent-" + str(uuid4())
                reply.rating = ""
                reply.file_summary = file_summary
                reply.streaming = False
                from aedrova.desktop.response_actions import closing_question, response_parts

                options = response_parts(text)[1]
                card = reply.install_choices(options)
                author = reply.author.text()
                if card is not None:
                    question = closing_question(text)
                    card.chosen.connect(
                        lambda value, free: self.choice_requested.emit(
                            author, value, free, question
                        )
                    )
                reply.set_message(text)
                reply.message.setProperty("aedrovaTranslatingStream", False)
        finally:
            content.setUpdatesEnabled(True)
            self.changed.emit()

    def set_reply(self, text):
        """Update a single streaming response without adding activity-log rows."""
        if not getattr(self, "reply_row", None) or self.reply_row not in self.rows:
            content = self.widget()
            content.setUpdatesEnabled(False)
            try:
                steps = self.retire_status()
                self.reply_row = ActivityRow(
                    text,
                    author=self.author_name,
                    character_config=self.character_config,
                    streaming=True,
                )
                self.reply_row.is_reply = True
                self.reply_row.reply_action.connect(self.reply_action)
                self.reply_row.file_requested.connect(self.file_requested)
                self.reply_row.message.setProperty("aedrovaTranslatingStream", True)
                self.add_row(self.reply_row)
                self.attach_summary(steps)
            finally:
                content.setUpdatesEnabled(True)
        elif self.reply_row.summary != text:
            self.reply_row.summary = text
            self.reply_row.set_message(text)
            self.reply_row.message.setProperty("aedrovaTranslatingStream", True)
            self.changed.emit()
