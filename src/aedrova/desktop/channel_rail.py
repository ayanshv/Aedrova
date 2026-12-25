"""The quiet right rail of a channel: what is running, what is pinned, files, who is here."""

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout
from shiboken6 import isValid

from aedrova.desktop.agent_runs import ACTIVE, STATUS, WAITING, short_task

MIN_WINDOW_FOR_RAIL = 1180  # below this the conversation keeps the width instead

PANELS = ("thread_panel", "review_panel", "browser_panel")


def _open(panel):
    """A panel counts as open only while it still exists and shows."""
    if panel is None or not isValid(panel):
        return False
    return panel.isVisible()


SIZES = {"RailHeading": 11, "RailTitle": 13, "RailMuted": 12, "RailText": 13}


def _line(text, name="RailText", wrap=True):
    from html import escape

    from aedrova.desktop.conversation import font

    item = QLabel()
    item.setObjectName(name)
    item.setWordWrap(wrap)
    item.setFont(font(SIZES.get(name, 14)))  # the message list's own face and size
    if name in ("RailTitle", "RailMuted") and wrap:
        item.setTextFormat(Qt.TextFormat.RichText)  # room between wrapped lines, as drawn
        item.setText(f'<p style="line-height:130%; margin:0">{escape(text)}</p>')
    else:
        item.setText(text)
    return item


class ChannelRail(QFrame):
    """Reads the open channel; it owns no data and changes nothing."""

    def __init__(self, window):
        super().__init__()
        self.window_ref = window
        self.setObjectName("ChannelRail")
        self.setFixedWidth(300)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(23, 20, 23, 20)
        outer.setSpacing(0)
        self.body = QVBoxLayout()
        self.body.setSpacing(0)
        outer.addLayout(self.body)
        outer.addStretch(1)
        self._signature = None
        self.has_content = False
        self.changed = lambda: None  # set by install: show or hide the panel
        self.refresh()
        self.timer = QTimer(self)
        self.timer.setInterval(800)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    def clear(self):
        while self.body.count():
            item = self.body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                while item.layout().count():
                    child = item.layout().takeAt(0).widget()
                    if child:
                        child.deleteLater()

    def heading(self, text):
        if self.body.count():
            self.body.addSpacing(32)
        self.body.addWidget(_line(text, "RailHeading", wrap=False))
        self.body.addSpacing(14)

    def muted(self, text):
        self.body.addSpacing(3)
        self.body.addWidget(_line(text, "RailMuted"))

    def refresh(self):
        window = self.window_ref
        try:
            channel = window.channel
        except (StopIteration, AttributeError, KeyError):
            return  # no open channel yet, or the workspace is being swapped
        messages = channel.messages
        pinned = [m for m in messages if m.pinned]
        files = [m for m in messages if m.attachment]
        authors = {m.author for m in messages if m.initials}
        pill = getattr(getattr(window, "top_tabs", None), "people", None)
        if pill is not None:
            count = max(len(authors), 1)
            pill.setText(f"{count} {'person' if count == 1 else 'people'}")
        agent_runs = getattr(window, "agent_runs", None)
        runs = sorted(
            agent_runs.rows() if agent_runs else [],
            key=lambda r: r.get("updated", 0),
            reverse=True,
        )
        live = [r for r in runs if r["state"] in ACTIVE + WAITING][:3]
        done = [r for r in runs if r["state"] == "completed"][:3]
        signature = (
            channel.id,
            tuple((m.id, m.body) for m in pinned),
            tuple((m.id, m.attachment) for m in files),
            tuple((r["id"], r["state"]) for r in live + done),
        )
        if signature == self._signature:
            return
        self._signature = signature
        self.clear()
        self.has_content = bool(live or done or pinned or files)
        if live:
            self.heading("Working now")
            for run in live:
                self.run_link(run)
        if done:
            self.heading("Recent results")
            for run in done:
                self.run_link(run)
        if pinned:
            self.heading("Pinned")
            latest = pinned[-1]
            self.body.addWidget(_line(latest.body, "RailTitle"))
            kind = "Decision" if latest.decision else "Pinned"
            from aedrova.desktop.conversation import human_time

            when = human_time(latest.time)
            if when == human_time(latest.time, clock_only=True):
                when = "today"  # a time of day alone means it was today
            self.muted(f"{kind} · {latest.author}, {when}")
        if files:
            self.heading("Files")
            for message in files[-4:]:
                self.body.addWidget(_line(message.attachment, "RailTitle"))
        self.changed()

    def link(self, text):
        item = QPushButton(text)
        item.setObjectName("RailLink")
        item.setFlat(True)
        item.setCursor(Qt.CursorShape.PointingHandCursor)
        self.body.addWidget(item, 0, Qt.AlignmentFlag.AlignLeft)
        return item

    def run_link(self, run):
        self.body.addWidget(_line(short_task(run["task"], 36), "RailTitle"))
        self.muted(STATUS.get(run["state"], run["state"]))
        action = "Review ›" if run["state"] in WAITING else "Open ›"
        self.link(action).clicked.connect(
            lambda _=False, r=run["id"]: self.window_ref.agent_runs.open_run(r)
        )
        self.body.addSpacing(10)


def install(window, row):
    """Adds the rail to the chat row and shows it only when no other side panel is open."""
    rail = ChannelRail(window)
    rail.hide()  # shown by place() once the window is on screen and wide enough
    row.addWidget(rail)
    window.channel_rail = rail

    def place():
        if not isValid(window) or not isValid(rail):
            return
        browser = getattr(window, "browser_button", None)
        busy = any(_open(getattr(window, name, None)) for name in PANELS) or bool(
            browser is not None and isValid(browser) and browser.isChecked()
        )
        roomy = window.width() >= MIN_WINDOW_FOR_RAIL
        want = (
            window.isVisible()
            and roomy
            and not busy
            and rail.has_content  # an empty panel gives its room back to the chat
            and window.pages.currentIndex() == 0
        )
        if want != rail.isVisibleTo(window):
            rail.setVisible(want)  # only on a change: a redundant call re-lays the chat out
            window.sync_pinned_banner()
        margins = window.composition.contentsMargins()
        right = 0 if want else 28  # beside the rail the prompt runs to its edge
        if margins.right() != right:
            window.composition.setContentsMargins(28, margins.top(), right, margins.bottom())

    class Watcher(QObject):
        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Resize):
                QTimer.singleShot(0, place)
            return False

    watcher = Watcher(window)
    rail.changed = lambda: QTimer.singleShot(0, place)
    window.channel_rail_watcher = watcher
    window.installEventFilter(watcher)
    for name in PANELS:
        panel = getattr(window, name, None)
        if panel is not None and isValid(panel):
            panel.installEventFilter(watcher)
    window.pages.currentChanged.connect(lambda _: place())
    browser_button = getattr(window, "browser_button", None)
    if browser_button is not None:
        browser_button.toggled.connect(lambda _: place())
    place()
    return rail
