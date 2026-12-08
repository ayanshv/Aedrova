"""One tool in the onboarding list. Connecting happens right here, without another window.

The row only ever shows Connected after the service confirms it. Every other state
says plainly what is happening and what the person can do next.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from aedrova.desktop.bud_intro_copy import tool_reason
from aedrova.desktop.controls import ChoiceBox
from aedrova.desktop.dialogs import button, label

WAITING = "Finish in your browser. We'll pick up right here."
UNAVAILABLE = "Sign-in isn't available for this tool yet."
# The onboarding column is 460 wide; the words get what the icon and button leave.
SUBTITLE_WIDTH = 460 - 34 - 116 - 24 - 20
ACTIONS = {
    "ready": "Connect",
    "busy": "Connecting",
    "choose": "Try again",
    "connected": "Connected",
    "unavailable": "Not available yet",
}


class ConnectRow(QFrame):
    state_changed = Signal(str, str)

    def __init__(self, provider, bud_label, start, parent=None, *, connected=False, topic_hint=""):
        super().__init__(parent)
        self.provider, self.bud_label, self.start = provider, bud_label, start
        self.topic_hint, self.oauth, self.bud_id = topic_hint, None, ""
        self.handlers = []
        self.setObjectName("BudConnectRow")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(provider["name"])
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 9, 10, 9)
        outer.setSpacing(8)
        line = QHBoxLayout()
        line.setSpacing(12)
        from aedrova.desktop.connector_icons import connector_pixmap

        icon = label("")
        icon.setObjectName("BudConnectIcon")
        icon.setFixedSize(34, 34)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark = connector_pixmap(provider["id"], 26)
        if not mark.isNull():
            icon.setPixmap(mark)
        line.addWidget(icon)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.title = label(provider["name"])
        self.title.setObjectName("BudConnectName")
        self.subtitle = label(tool_reason(provider["id"]), "muted")
        from PySide6.QtWidgets import QSizePolicy

        self.subtitle.setWordWrap(True)
        self.subtitle.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.subtitle.setFixedWidth(SUBTITLE_WIDTH)
        words.addWidget(self.title)
        words.addWidget(self.subtitle)
        line.addLayout(words, 1)
        self.action = button("Connect")
        self.action.setObjectName("BudConnectAction")
        self.action.setFixedWidth(116)
        self.action.clicked.connect(self.activate)
        line.addWidget(self.action)
        outer.addLayout(line)
        self.chooser = QWidget(self)
        choose = QHBoxLayout(self.chooser)
        choose.setContentsMargins(46, 0, 0, 0)
        choose.setSpacing(8)
        self.picker = ChoiceBox(self.chooser)
        self.picker.setAccessibleName("What " + bud_label + " may read in " + provider["name"])
        self.link = QLineEdit(self.chooser)
        self.link.setAccessibleName(provider["name"] + " link or topic")
        self.link.returnPressed.connect(self.submit_choice)
        self.use = button("Use this", role="primary")
        self.use.clicked.connect(self.submit_choice)
        choose.addWidget(self.picker, 1)
        choose.addWidget(self.link, 1)
        choose.addWidget(self.use)
        outer.addWidget(self.chooser)
        self.chooser.hide()
        self.state = ""
        available = provider.get("oauth_available") or provider.get("managed_available")
        if connected:
            self.set_state("connected", announce=False)
        elif not available:
            self.set_state("unavailable", announce=False)
        else:
            self.set_state("ready", announce=False)

    # ---- state ------------------------------------------------------------------------

    def set_state(self, state, *, subtitle=None, action=None, announce=True):
        changed = state != self.state
        self.state = state
        words = {
            "ready": tool_reason(self.provider["id"]),
            "busy": WAITING,
            "connected": "Connected · " + self.bud_label + " asks before any change",
            "unavailable": UNAVAILABLE,
        }
        if subtitle is not None or state in words:
            self.subtitle.setText(subtitle if subtitle is not None else words[state])
        self.action.setText(action or ACTIONS[state])
        # While choosing, the button offers a fresh sign-in, so nobody is ever stuck here.
        self.action.setEnabled(state in ("ready", "choose"))
        self.action.setProperty("connected", state == "connected")
        self.action.style().unpolish(self.action)
        self.action.style().polish(self.action)
        self.chooser.setVisible(state == "choose")
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if state == "ready" else Qt.CursorShape.ArrowCursor
        )
        self.fit_subtitle()
        self.setAccessibleDescription(self.subtitle.text())
        if changed and announce:
            self.state_changed.emit(self.provider["id"], state)

    def fit_subtitle(self):
        self.subtitle.setFixedHeight(self.subtitle.heightForWidth(SUBTITLE_WIDTH))

    def activate(self):
        if self.state == "choose" and self.oauth is not None:
            self.oauth.stop()
        elif self.state != "ready":
            return
        self.set_state("busy")
        self.start(self)

    def release(self):
        """Stop listening to the sign-in session before this row goes away."""
        oauth, self.oauth = self.oauth, None
        if oauth is None:
            return
        for signal, handler in self.handlers:
            try:
                signal.disconnect(handler)
            except (RuntimeError, TypeError):
                pass
        self.handlers = []

    def begin(self, oauth, bud_id):
        """The Bud is saved; open sign-in (or the search topic) for this tool."""
        if self.oauth is not oauth:
            self.release()
            self.oauth = oauth
            self.handlers = [
                (oauth.waiting, self.waited),
                (oauth.choose_resource, self.choose),
                (oauth.connected, self.done),
                (oauth.failed, self.fail),
            ]
            for signal, handler in self.handlers:
                signal.connect(handler)
        self.bud_id = bud_id
        if self.provider.get("managed_available"):
            self.link.setPlaceholderText("What should it research?")
            self.link.setText(self.topic_hint)
            self.picker.hide()
            self.link.show()
            self.set_state("choose", subtitle="Choose a topic. No extra account needed.")
            return
        oauth.start(self.provider, bud_id)

    def waited(self):
        if self.state == "busy":
            self.set_state("busy")

    def done(self):
        self.set_state("connected")

    def cancel(self, message=""):
        """The draft could not be saved; nothing was opened."""
        self.set_state("ready", subtitle=message or None, action="Try again" if message else None)

    def fail(self, message):
        self.set_state("ready", subtitle=message, action="Try again")

    def choose(self, resources, requires_link):
        self.picker.clear()
        self.picker.addItem("Choose…", "")
        for row in resources:
            self.picker.addItem(row["name"], row["id"])
        self.picker.setVisible(not requires_link)
        self.link.setVisible(requires_link)
        if requires_link:
            self.link.clear()
            self.link.setPlaceholderText("Paste a " + self.provider["name"] + " file link")
        words = (
            "Paste the file it should read."
            if requires_link
            else "Choose what it may read."
            if resources
            else "Nothing to choose yet. Share access in "
            + self.provider["name"]
            + ", then try again."
        )
        self.use.setVisible(requires_link or bool(resources))
        self.set_state("choose", subtitle=words)

    def submit_choice(self):
        if self.oauth is None:
            return
        if self.provider.get("managed_available"):
            topic = self.link.text().strip()
            if not 3 <= len(topic) <= 200:
                self.subtitle.setText("Use a topic of 3 to 200 characters.")
                self.fit_subtitle()
                return
            self.set_state("busy", subtitle="Turning it on…")
            self.oauth.enable_search(self.bud_id, topic)
            return
        from aedrova.desktop.bud_connectors import normalize_resource

        try:
            resource = (
                normalize_resource(self.provider["id"], self.link.text())
                if self.link.isVisible()
                else self.picker.currentData()
            )
        except ValueError as error:
            self.subtitle.setText(str(error))
            self.fit_subtitle()
            return
        if not resource:
            self.subtitle.setText("Choose what it may read first.")
            self.fit_subtitle()
            return
        # Saving the connection takes the service a few seconds; answer the click right away.
        label = self.picker.currentText() if not self.link.isVisible() else resource
        self.set_state("busy", subtitle=f"Connecting {label}…")
        self.oauth.select(resource)

    # ---- input ------------------------------------------------------------------------

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.activate()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activate()
            return
        super().keyPressEvent(event)
