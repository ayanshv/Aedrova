"""The quiet right rail of a channel: what is running, what is pinned, files, who is here."""

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from shiboken6 import isValid
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

MIN_WINDOW_FOR_RAIL = 1180  # below this the conversation keeps the width instead

PANELS = ("thread_panel", "review_panel", "session_pane", "browser_panel")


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
            self.body.addSpacing(24)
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
        titles = dict(getattr(window, "session_titles", {}))
        pinned = [m for m in messages if m.pinned]
        files = [m for m in messages if m.attachment]
        people = []
        for message in messages:
            if message.initials and message.author not in [p[1] for p in people]:
                people.append((message.initials, message.author, message.tone))
        pill = getattr(getattr(window, "top_tabs", None), "people", None)
        if pill is not None:
            count = max(len(people), 1)
            pill.setText(f"{count} {'person' if count == 1 else 'people'}")
        signature = (
            channel.id,
            tuple(titles.items()),
            tuple((m.id, m.body) for m in pinned),
            tuple((m.id, m.attachment) for m in files),
            tuple(people),
        )
        if signature == self._signature:
            return
        self._signature = signature
        self.clear()
        self.heading("Working now")
        if titles:
            session, (title, source) = list(titles.items())[-1]
            self.body.addWidget(_line(title, "RailTitle"))
            self.muted(f"Agent · from # {source}")
            open_button = QPushButton("Open session ›")
            open_button.setObjectName("RailLink")
            open_button.setFlat(True)
            open_button.setCursor(Qt.CursorShape.PointingHandCursor)
            open_button.clicked.connect(
                lambda _=False, s=session, t=title, c=source: window.session_pane.open(
                    s, t, window.session_contexts[s], c
                )
            )
            self.body.addWidget(open_button, 0, Qt.AlignmentFlag.AlignLeft)
        else:
            self.muted("Nothing running. Hand a message to the agent.")
        self.heading("Pinned")
        if pinned:
            latest = pinned[-1]
            self.body.addWidget(_line(latest.body, "RailTitle"))
            kind = "Decision" if latest.decision else "Pinned"
            from aedrova.desktop.conversation import human_time

            when = human_time(latest.time)
            if when == human_time(latest.time, clock_only=True):
                when = "today"  # a time of day alone means it was today
            self.muted(f"{kind} · {latest.author}, {when}")
        else:
            self.muted("Pin a message to keep it here.")
        self.heading("Files")
        if files:
            for message in files[-4:]:
                self.body.addWidget(_line(message.attachment, "RailTitle"))
        else:
            self.muted("Nothing shared yet.")
        self.heading("In this channel")  # who has posted: the app has no presence to report
        if people:
            row = QHBoxLayout()
            row.setSpacing(-6)
            row.setContentsMargins(0, 0, 0, 6)
            for initials, name, tone in people[:5]:
                dot = QLabel(initials[:2])
                dot.setObjectName("RailAvatar")
                dot.setProperty("tone", tone % 4)
                dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
                dot.setFixedSize(24, 24)
                dot.setToolTip(name)
                row.addWidget(dot)
            row.addStretch(1)
            self.body.addLayout(row)
            names = ", ".join(n for _, n, _ in people[:3])
            extra = len(people) - 3
            self.muted(names + (f" and {extra} more" if extra > 0 else ""))
        else:
            self.muted("Just you so far.")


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
            window.isVisible() and roomy and not busy and window.pages.currentIndex() == 0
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
