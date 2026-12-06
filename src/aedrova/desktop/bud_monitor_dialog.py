"""A Bud's daily update in #general: what it watches, which apps, and when.

The dialog keeps no schedule of its own. It shows what the server holds and sends every
change straight back, so the same daily update shows on every computer. Nothing is saved
until Save; the clock reports every keystroke, so saving on each change would store
in-between times such as 9:03 on the way to 9:30.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from PySide6.QtCore import QDate, QLocale, QRectF, QSize, Qt, QThreadPool, QTime, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QHBoxLayout,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop import clock_picker
from aedrova.desktop.bud_task_view import POLL_INTERVAL, Call, retry_delay
from aedrova.desktop.clock_picker import ClockPicker, theme_of
from aedrova.desktop.controls import AppDialog
from aedrova.desktop.dialogs import button, label
from aedrova.dots.monitors import clock
from aedrova.dots.tasks import TERMINAL, task_gone

LIMIT = 500  # characters the service takes for the goals
COUNT_FROM = 400  # the counter shows from here
NAME_LIMIT = 48
POSTED = "Posted in #general"
GONE = "This daily update no longer exists."
RECONNECT = "Reconnect to include it"
FALLBACK = {
    "load": "Couldn’t load the daily update. Try again.",
    "save": "Couldn’t save the daily update. Try again.",
    "stop": "Couldn’t stop the daily update. Try again.",
    "turn_on": "Couldn’t turn the daily update back on. Try again.",
    "run": "Couldn’t start the update. Try again.",
}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def local_now():
    return datetime.now().astimezone()


def system_timezone():
    return clock_picker.system_timezone()


def clock_text(moment):
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d} {'PM' if moment.hour >= 12 else 'AM'}"


def when_text(iso, now):
    """A server time read in the person's own time zone: "tomorrow at 9:00 AM"."""
    moment = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(now.tzinfo)
    days = (moment.date() - now.date()).days
    if days == 0:
        day = "today"
    elif days == 1:
        day = "tomorrow"
    elif 1 < days < 7:
        day = DAYS[moment.weekday()]
    else:
        day = f"{MONTHS[moment.month - 1]} {moment.day}"
    return f"{day} at {clock_text(moment)}"


def day_text(day, locale=None):
    """A month and day in the person's own order: "Dec 6" or "6 Dec"."""
    locale = locale or QLocale.system()
    pattern = locale.dateFormat(QLocale.FormatType.ShortFormat)
    day_first = 0 <= pattern.find("d") < pattern.find("M")
    return locale.toString(day, "d MMM" if day_first else "MMM d")


def last_text(monitor, locale=None):
    status, state = monitor.get("last_status"), monitor.get("last_task_state")
    if status == "created":
        text = {
            "completed": POSTED,
            "failed": "Couldn’t post",
            "cancelled": "Stopped",
            None: "Started",
        }.get(state, "Working on it")
    elif status == "skipped":
        text = "Skipped, it missed its time"
    elif status == "paused":
        text = "Paused"
    elif status == "failed":
        text = "Couldn’t start"
    else:
        return "No updates yet."
    day = QDate.fromString(str(monitor.get("last_local_date") or ""), "yyyy-MM-dd")
    if day.isValid():
        return f"Last update: {day_text(day, locale)}, {text[0].lower()}{text[1:]}"
    return "Last update: " + text


def zone_city(name):
    return name.rsplit("/", 1)[-1].replace("_", " ")


def next_text(monitor, now, home):
    """When the next update posts, in local time; with the zone's own time when it differs."""
    paused = monitor.get("paused_reason")
    if paused:
        return "Paused: " + " ".join(str(paused).split())
    if not monitor.get("enabled"):
        return "Updates are off."
    if not monitor.get("next_run"):
        return "Updates are on."
    text = "Next update: " + when_text(monitor["next_run"], now)
    zone = str(monitor.get("tz") or "")
    if zone and zone != home:
        try:
            moment = datetime.fromisoformat(str(monitor["next_run"]).replace("Z", "+00:00"))
            there = moment.astimezone(ZoneInfo(zone))
        except (ValueError, KeyError, OSError):
            return text
        text += f" your time · {clock_text(there)} in {zone_city(zone)}"
    return text


def plain(error):
    """The service's own message when it gave one, else None."""
    text = str(error).strip() if isinstance(error, RuntimeError) else ""
    return text or None


def source_name(provider, resource):
    from aedrova.dots.roles import NAMES

    name = NAMES.get(provider, str(provider).replace("_", " ").title())
    return name + " · " + resource if resource else name


class Switch(QAbstractButton):
    """An on/off row: the words on the left, the switch on the right. It changes instantly."""

    TRACK = QSize(36, 20)

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setAccessibleName(text)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):  # noqa: N802
        width = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(width + 16 + self.TRACK.width() + 4, max(32, self.fontMetrics().height()))

    def paintEvent(self, _event):  # noqa: N802
        t = theme_of(self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.5)
        painter.setPen(QColor(t.text))
        text = self.rect().adjusted(0, 0, -(self.TRACK.width() + 16), 0)
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        painter.drawText(text, align, self.text())
        track = QRectF(
            self.width() - self.TRACK.width() - 2,
            (self.height() - self.TRACK.height()) / 2,
            self.TRACK.width(),
            self.TRACK.height(),
        )
        radius = track.height() / 2
        if self.hasFocus():
            painter.setPen(QPen(QColor(t.accent), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            ring = track.adjusted(-2.5, -2.5, 2.5, 2.5)
            painter.drawRoundedRect(ring, ring.height() / 2, ring.height() / 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(t.accent if self.isChecked() else t.border))
        painter.drawRoundedRect(track, radius, radius)
        knob = track.height() - 4
        x = track.right() - knob - 2 if self.isChecked() else track.left() + 2
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(x, track.top() + 2, knob, knob))


class TeammateUpdate(QWidget):
    """A teammate's daily update, as an admin sees it: a summary and Stop updates, no edits."""

    def __init__(self, monitor, stop):
        super().__init__()
        self.monitor = dict(monitor)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        self.heading = label("Set up by a teammate", "section")
        self.goals = label(str(monitor.get("goals") or ""), wrap=True)
        self.goals.setAccessibleName("What the teammate’s daily update watches")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.next_line = label("", "muted", wrap=True)
        self.stop = button("Stop updates", "Stop your teammate’s daily update", "outline")
        self.stop.clicked.connect(lambda: stop(self))
        row.addWidget(self.next_line, 1)
        row.addWidget(self.stop, 0, Qt.AlignmentFlag.AlignTop)
        column.addWidget(self.heading)
        column.addWidget(self.goals)
        column.addLayout(row)
        self.show_monitor(monitor)

    def show_monitor(self, monitor):
        self.monitor = dict(monitor)
        self.goals.setText(str(monitor.get("goals") or ""))
        self.next_line.setText(next_text(self.monitor, local_now(), system_timezone()))
        self.stop.setVisible(bool(monitor.get("enabled")))


class BudMonitorDialog(AppDialog):
    def __init__(self, parent, bud, workspace, monitors, tasks, *, interval=POLL_INTERVAL):
        super().__init__(parent)
        self.bud, self.workspace = dict(bud), workspace
        self.monitors, self.tasks = monitors, tasks
        self.interval = interval
        self.name = " ".join(str(self.bud.get("name") or "This Bud").split())
        self.monitor = None
        self.loaded = self.busy = self.closed = self.running = False
        self.jobs = []
        self.run_task, self.failures = None, 0
        self.sources, self.reasons, self.blocked = {}, {}, set()
        self.teammate_blocks, self.teammate_target = [], None
        self.setWindowTitle("Aedrova · Daily update")
        self.setMinimumSize(600, 560)
        self.resize(700, 660)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        self.title = label("Daily update", "title")
        heading.addWidget(self.title)
        heading.addWidget(
            label(
                self.name + " looks at what you choose and posts a short update in #general.",
                "muted",
                wrap=True,
            )
        )
        layout.addLayout(heading)
        self.switch = Switch("Post a daily update in #general")
        self.switch.setEnabled(False)
        self.switch.toggled.connect(lambda _on: self.refresh())
        self.switch.clicked.connect(self.switched)
        layout.addWidget(self.switch)

        # What the server says about this daily update. Read only, except "Turn back on".
        self.status_block = QWidget()
        status = QVBoxLayout(self.status_block)
        status.setContentsMargins(0, 0, 0, 0)
        status.setSpacing(4)
        self.next_line = label("", wrap=True)
        self.next_line.setAccessibleName("Next update")
        self.last_line = label("", "muted", wrap=True)
        self.last_line.setAccessibleName("Last update")
        status.addWidget(self.next_line)
        self.paused = QWidget()
        paused = QHBoxLayout(self.paused)
        paused.setContentsMargins(0, 4, 0, 0)
        paused.setSpacing(12)
        self.paused_line = label("", wrap=True)
        self.paused_line.setAccessibleName("Why updates are paused")
        self.turn_on = button("Turn back on", "Turn the daily update back on", "outline")
        self.turn_on.clicked.connect(self.turn_back_on)
        paused.addWidget(self.paused_line, 1)
        paused.addWidget(self.turn_on, 0, Qt.AlignmentFlag.AlignTop)
        status.addWidget(self.paused)
        status.addWidget(self.last_line)
        layout.addWidget(self.status_block)

        self.details = QWidget()
        columns = QHBoxLayout(self.details)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(32)
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(label("What should " + self.name + " watch?", "section"))
        self.goals = QPlainTextEdit()
        self.goals.setAccessibleName("What " + self.name + " should watch")
        self.goals.setPlaceholderText("For example: open pull requests and failed deploys")
        self.goals.setTabChangesFocus(True)
        self.goals.setFixedHeight(96)
        self.goals.textChanged.connect(self.counted)
        left.addWidget(self.goals)
        self.counter = label("", "muted")
        self.counter.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.counter.hide()
        left.addWidget(self.counter)
        left.addSpacing(8)
        left.addWidget(label("Apps to include", "section"))
        self.apps = QVBoxLayout()
        self.apps.setSpacing(6)
        left.addLayout(self.apps)
        self.no_apps = label("Connect an app in Configure to include it.", "muted", wrap=True)
        left.addWidget(self.no_apps)
        left.addStretch()
        columns.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(label("Time", "section"))
        self.clock = ClockPicker()
        self.clock.setFixedWidth(248)
        right.addWidget(self.clock)
        self.weekdays = QCheckBox("Weekdays only")
        self.weekdays.setAccessibleName("Post on weekdays only")
        right.addWidget(self.weekdays)
        right.addStretch()
        columns.addLayout(right)
        layout.addWidget(self.details, 1)
        # An admin also sees teammates' daily updates for this Bud, read only.
        self.teammates = QWidget()
        self.teammate_rows = QVBoxLayout(self.teammates)
        self.teammate_rows.setContentsMargins(0, 0, 0, 0)
        self.teammate_rows.setSpacing(12)
        self.teammates.hide()
        layout.addWidget(self.teammates)
        layout.addStretch()

        self.status = label("", "muted", wrap=True)
        self.status.setAccessibleName("Daily update status")
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.retry = button("Retry", "Load the daily update again", "outline")
        self.retry.clicked.connect(lambda: self.load())
        self.retry.hide()
        self.stop_updates = button("Stop updates", "Stop the daily update", "outline")
        self.stop_updates.clicked.connect(self.stop)
        self.run_now = button("Run it now", "Post an update in #general now", "outline")
        self.run_now.clicked.connect(self.start_run)
        close = button("Close", role="outline")
        close.clicked.connect(self.reject)
        self.save = button("Save", "Save the daily update", "primary")
        self.save.clicked.connect(self.save_changes)
        for widget in (self.retry, self.stop_updates, self.run_now):
            actions.addWidget(widget)
        actions.addStretch()
        actions.addWidget(close)
        actions.addWidget(self.save)
        layout.addLayout(actions)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.poll)
        self.finished.connect(self.shutdown)
        self.show_monitor(None)
        self.switch.setFocus()
        self.load()

    # Talking to the server, off the GUI thread.

    def perform(self, operation, done, kind=None):
        """Run one request in the background. `done` gets {"value"}, or "failed" with a
        plain "error", the HTTP "status" and "gone". Nothing is delivered after closing."""

        def work():
            try:
                return {"value": operation()}
            except Exception as error:  # noqa: BLE001 - shown as a plain sentence
                return {
                    "failed": True,
                    "error": plain(error) or FALLBACK.get(kind, FALLBACK["save"]),
                    "status": getattr(error, "status", None),
                    "gone": task_gone(error),
                }

        call = Call(work)
        self.jobs.append(call)

        def finished(result):
            if call in self.jobs:
                self.jobs.remove(call)
            if not self.closed:
                done(result["value"])

        call.signals.result.connect(finished)
        QThreadPool.globalInstance().start(call)

    def request(self, kind, operation, done):
        """One change or read at a time; errors are shown in the dialog's own words."""
        self.busy = True
        self.set_status("")
        self.refresh()

        def answered(result):
            self.busy = False
            if result.get("failed"):
                self.refused(kind, result)
            else:
                done(result["value"])
            self.refresh()

        self.perform(operation, answered, kind)

    def refused(self, kind, result):
        status = result.get("status")
        if kind == "teammate":
            if status == 404 and self.teammate_target is not None:
                self.show_teammates(
                    [b.monitor for b in self.teammate_blocks if b is not self.teammate_target]
                )
                self.set_status(GONE, error=True)
            else:
                self.set_status(result["error"], error=True)
            return
        if status == 404 and self.monitor is not None and kind != "load":
            self.reset()
            self.set_status(GONE, error=True)
            return
        if status == 409 and kind == "save" and self.monitor is None:
            # One daily update per Bud and person: show the one that already exists, keeping
            # what the person typed. Nothing is saved on its own.
            self.set_status(result["error"], error=True)
            self.load(keep_status=True, typed=self.goals.toPlainText())
            return
        if kind == "load":
            self.retry.show()
            if status == 404:
                self.set_status("Daily updates aren’t available right now.", error=True)
                return
        self.set_status(result["error"], error=True)

    def load(self, *, keep_status=False, typed=None):
        monitors, workspace, dot = self.monitors, self.workspace, self.bud["id"]
        self.retry.hide()
        note = self.status.text() if keep_status else ""
        error = self.status.property("role") == "error"

        def loaded(items):
            self.loaded = True
            # Only the caller's own daily update is edited here; an admin also gets teammates'.
            here = list(items)  # the listing is already for this Bud only
            mine = next((i for i in here if i.get("mine") is True), None)
            self.show_monitor(mine)
            self.show_teammates([i for i in here if i.get("mine") is not True])
            if typed is not None and mine and typed.strip() != str(mine.get("goals") or ""):
                self.goals.setPlainText(typed)
                self.set_status("Loaded your existing daily update. Your typed text is kept.")
            elif note:
                self.set_status(note, error=error)
            self.focus_first()

        self.request("load", lambda: monitors.listing(workspace, dot), loaded)

    # What the dialog shows.

    def show_monitor(self, monitor, *, fields=True):
        """Show the server's daily update. `fields=False` keeps the person's unsaved edits."""
        self.monitor = dict(monitor) if monitor else None
        m = self.monitor or {}
        # A paused daily update looks off until it is turned back on.
        self.switch.setChecked(self.running_state())
        if fields:
            self.goals.setPlainText(str(m.get("goals") or ""))
            when = QTime.fromString(str(m.get("local_time") or ""), "HH:mm")
            self.clock.setTime(when if when.isValid() else QTime(9, 0))
            self.clock.setTimezone(str(m.get("tz") or system_timezone()))
            self.weekdays.setChecked(m.get("days") == "weekdays")
            self.build_sources(m.get("sources") or [])
        paused = " ".join(str(m.get("paused_reason") or "").split())
        self.paused_line.setText("Paused: " + paused if paused else "")
        self.next_line.setText(next_text(m, local_now(), system_timezone()) if m else "")
        self.last_line.setText(last_text(m))
        self.refresh()

    def running_state(self):
        """On as the server sees it: turned on and not paused."""
        m = self.monitor or {}
        return bool(m.get("enabled") and not m.get("paused_reason"))

    def reset(self):
        self.show_monitor(None)

    def show_teammates(self, monitors):
        while self.teammate_rows.count():
            item = self.teammate_rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.teammate_blocks = [TeammateUpdate(m, self.stop_teammate) for m in monitors]
        for block in self.teammate_blocks:
            self.teammate_rows.addWidget(block)
        self.teammates.setVisible(bool(self.teammate_blocks))
        self.refresh()

    def stop_teammate(self, block):
        if self.busy or block not in self.teammate_blocks:
            return
        monitors, monitor_id = self.monitors, block.monitor["id"]
        self.teammate_target = block

        def stopped(monitor):
            block.show_monitor(monitor)
            self.set_status("Stopped your teammate’s daily update.")

        self.request("teammate", lambda: monitors.update(monitor_id, enabled=False), stopped)

    def build_sources(self, saved):
        """The Bud's apps, plus any app already in the daily update, as checkable rows."""
        while self.apps.count():
            item = self.apps.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.sources, self.reasons, self.blocked = {}, {}, set()
        rows = {}
        for connection in self.bud.get("connections") or []:
            if not isinstance(connection, dict) or not connection.get("provider"):
                continue
            key = (str(connection["provider"]), str(connection.get("resource") or ""))
            ready = connection.get("status") == "Connected" and connection.get("actions") != (
                "reconnect"
            )
            if connection.get("status") in ("Connected", "Error"):
                rows[key] = {"checked": False, "reason": None if ready else RECONNECT}
        for source in saved:
            if not isinstance(source, dict) or not source.get("provider"):
                continue
            key = (str(source["provider"]), str(source.get("resource") or ""))
            reason = None
            if source.get("available") is False:
                reason = " ".join(str(source.get("fix") or RECONNECT).split())
            rows[key] = {"checked": True, "reason": reason}
        previous = self.goals
        for key, row in rows.items():
            holder = QWidget()
            column = QVBoxLayout(holder)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(0)
            full = source_name(*key)
            shown = full if len(full) <= NAME_LIMIT else full[: NAME_LIMIT - 1] + "…"
            box = QCheckBox(shown.replace("&", "&&"))
            box.setAccessibleName(full)
            box.setToolTip(full)
            box.setChecked(row["checked"])
            column.addWidget(box)
            if row["reason"]:
                self.blocked.add(key)
                box.setEnabled(row["checked"])
                box.toggled.connect(lambda on, b=box: on or b.setEnabled(False))
                reason = label(row["reason"], "muted", wrap=True)
                reason.setContentsMargins(27, 0, 0, 0)
                box.setAccessibleDescription(row["reason"])
                self.reasons[key] = reason
                column.addWidget(reason)
            self.sources[key] = box
            self.apps.addWidget(holder)
            QWidget.setTabOrder(previous, box)
            previous = box
        QWidget.setTabOrder(previous, self.clock.hour_field)
        self.no_apps.setVisible(not rows)

    def refresh(self):
        """Which parts show, from the server's state and the switch. Changes are instant."""
        m = self.monitor
        on = self.switch.isChecked()
        paused = bool(m and m.get("paused_reason"))
        idle = self.loaded and not self.busy
        self.switch.setEnabled(idle)
        self.details.setVisible(bool(on or m))
        self.save.setVisible(bool(on or m))
        self.save.setEnabled(idle and len(self.goals.toPlainText()) <= LIMIT)
        self.status_block.setVisible(bool(m))
        self.next_line.setVisible(bool(m) and not paused)
        self.paused.setVisible(paused)
        self.turn_on.setEnabled(idle)
        self.stop_updates.setVisible(bool(m and m.get("enabled")))
        self.stop_updates.setEnabled(idle)
        self.run_now.setVisible(bool(m) and not paused)
        self.run_now.setEnabled(idle and not self.running)
        for block in self.teammate_blocks:
            block.stop.setEnabled(idle)

    def set_status(self, text, *, error=False):
        self.status.setText(text)
        role = "error" if error else "muted"
        if self.status.property("role") != role:
            self.status.setProperty("role", role)
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)

    def counted(self):
        count = len(self.goals.toPlainText())
        self.counter.setVisible(count >= COUNT_FROM)
        self.counter.setText(f"{count} / {LIMIT}")
        role = "error" if count > LIMIT else "muted"
        if self.counter.property("role") != role:
            self.counter.setProperty("role", role)
            self.counter.style().unpolish(self.counter)
            self.counter.style().polish(self.counter)
        self.refresh()

    def focus_first(self):
        # The goals, not the clock: focusing the hour field would light the hour hand.
        target = self.switch if self.details.isHidden() else self.goals
        target.setFocus()

    def switched(self, on):
        if on:
            self.goals.setFocus()

    # Changes, each sent straight to the server.

    def save_changes(self):
        if self.busy or not self.loaded:
            return
        if not self.time_finished():
            self.set_status("Finish the time first.", error=True)
            return
        # Show exactly the time that is sent, even when a field is still being typed in.
        self.clock.refresh()
        goals = self.goals.toPlainText().strip()
        if not goals:
            self.set_status("Tell " + self.name + " what to watch.", error=True)
            self.goals.setFocus()
            return
        if len(goals) > LIMIT:
            return
        sources = [
            {"provider": provider, "resource": resource}
            for (provider, resource), box in self.sources.items()
            if box.isChecked()
        ]
        # The time is read once, here, never on each change of the clock.
        fields = {
            "goals": goals,
            "sources": sources,
            "local_time": clock(self.clock.time()),
            "tz": self.clock.timezone(),
            "days": "weekdays" if self.weekdays.isChecked() else "daily",
        }
        monitors = self.monitors
        if self.monitor is None:
            if not self.switch.isChecked():
                return
            workspace, dot = self.workspace, self.bud["id"]

            def operation():
                return monitors.create(
                    workspace, dot, fields["goals"], fields["sources"], fields["local_time"],
                    fields["tz"], fields["days"],
                )  # fmt: skip
        else:
            monitor_id = self.monitor["id"]
            # On/off is sent only when the switch was changed: saving an edit to a paused
            # daily update leaves it paused until "Turn back on".
            if self.switch.isChecked() != self.running_state():
                fields["enabled"] = self.switch.isChecked()

            def operation():
                return monitors.update(monitor_id, **fields)

        def saved(monitor):
            self.show_monitor(monitor)
            self.set_status("Saved.")

        self.request("save", operation, saved)

    def time_finished(self):
        hour, minute = self.clock.hour_field.text(), self.clock.minute_field.text()
        return hour.isdigit() and 1 <= int(hour) <= 12 and minute.isdigit() and int(minute) <= 59

    def stop(self):
        self.change_enabled(
            False, "stop", "Daily updates stopped. Turn the switch on and save to start again."
        )

    def turn_back_on(self):
        self.change_enabled(True, "turn_on", "Daily updates are back on.")

    def change_enabled(self, on, kind, done_text):
        if self.busy or not self.monitor:
            return
        monitors, monitor_id = self.monitors, self.monitor["id"]

        def changed(monitor):
            self.show_monitor(monitor, fields=False)
            self.set_status(done_text)

        self.request(kind, lambda: monitors.update(monitor_id, enabled=on), changed)

    # Run it now: start one update, then follow its task until the server says it ended.

    def start_run(self):
        if self.running or not self.monitor:
            return
        monitors, monitor_id = self.monitors, self.monitor["id"]
        self.running, self.failures = True, 0
        self.run_now.setText("Running…")
        self.set_status("")
        self.refresh()

        def started(result):
            if result.get("failed"):
                self.run_ended()
                if result.get("status") == 404:
                    self.reset()
                    self.set_status(GONE, error=True)
                else:
                    self.set_status(result["error"], error=True)
                return
            task = (result["value"] or {}).get("task") or {}
            if not task.get("id"):
                self.run_ended()
                self.set_status(FALLBACK["run"], error=True)
                return
            self.run_task = task["id"]
            self.followed(task)

        self.perform(lambda: monitors.run_now(monitor_id), started, "run")

    def poll(self):
        if self.closed or not self.running or not self.run_task:
            return
        tasks, task_id = self.tasks, self.run_task
        self.perform(lambda: tasks.get(task_id), self.polled, "run")

    def polled(self, result):
        if not self.running:
            return
        if result.get("failed"):
            if result.get("gone"):
                self.run_ended()
                self.set_status("Couldn’t follow this update. Check #general.", error=True)
                return
            self.failures += 1
            self.timer.start(retry_delay(self.interval, self.failures))
            return
        self.failures = 0
        self.followed((result["value"] or {}).get("task") or {})

    def followed(self, task):
        state = task.get("state")
        reason = " ".join(str(task.get("error") or "").split())
        if state == "completed":
            self.run_ended()
            self.set_status(POSTED)
        elif state in TERMINAL or state == "blocked":
            self.run_ended()
            stopped = "The update was stopped." if state == "cancelled" else None
            self.set_status(reason or stopped or "Couldn’t post the update.", error=True)
        else:
            self.timer.start(self.interval)

    def run_ended(self):
        self.timer.stop()
        self.running, self.run_task = False, None
        self.run_now.setText("Run it now")
        self.refresh()

    def shutdown(self, *_):
        """Closing stops following; any update already started still posts."""
        self.closed = True
        self.timer.stop()
        self.running = False
