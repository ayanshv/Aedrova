"""What a Bud's daily update watches, which apps it reads, and when it posts.

The same fields serve the Daily update dialog and the Work step in Bud setup. The form only
holds what the person is choosing; it never talks to the server and never saves on its own.
"""

from PySide6.QtCore import Qt, QTime, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget

from aedrova.desktop.clock_picker import ClockPicker
from aedrova.desktop.dialogs import label
from aedrova.dots.monitors import clock

LIMIT = 500  # characters the service takes for the goals
COUNT_FROM = 400  # the counter shows from here
NAME_LIMIT = 48
RECONNECT = "Reconnect to include it"


def source_name(provider, resource):
    from aedrova.dots.roles import NAMES

    name = NAMES.get(provider, str(provider).replace("_", " ").title())
    return name + " · " + resource if resource else name


class MonitorForm(QWidget):
    """Goals, the Bud's apps, a clock and weekdays or daily. Two columns, or one when stacked."""

    edited = Signal()

    def __init__(self, name, parent=None, *, stacked=False):
        super().__init__(parent)
        self.name = name
        self.sources, self.reasons, self.blocked = {}, {}, set()

        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(label("What should " + name + " watch?", "section"))
        self.goals = QPlainTextEdit()
        self.goals.setAccessibleName("What " + name + " should watch")
        self.goals.setPlaceholderText("For example: open pull requests and failed deploys")
        self.goals.setTabChangesFocus(True)
        self.goals.setFixedHeight(64 if stacked else 96)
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

        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(label("Time", "section"))
        self.clock = ClockPicker(compact=stacked)
        if not stacked:
            self.clock.setFixedWidth(248)
        right.addWidget(self.clock)
        self.weekdays = QCheckBox("Weekdays only")
        self.weekdays.setAccessibleName("Post on weekdays only")
        right.addWidget(self.weekdays)
        right.addStretch()

        if stacked:
            column = QVBoxLayout(self)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(16)
            column.addLayout(left)
            column.addLayout(right)
        else:
            left.addStretch()
            columns = QHBoxLayout(self)
            columns.setContentsMargins(0, 0, 0, 0)
            columns.setSpacing(32)
            columns.addLayout(left, 1)
            columns.addLayout(right)

    def fill(self, monitor, connections, timezone):
        """Show a saved daily update, or the defaults (9:00 AM, every day) when there is none."""
        m = monitor or {}
        self.goals.setPlainText(str(m.get("goals") or ""))
        when = QTime.fromString(str(m.get("local_time") or ""), "HH:mm")
        self.clock.setTime(when if when.isValid() else QTime(9, 0))
        self.clock.setTimezone(str(m.get("tz") or timezone))
        self.weekdays.setChecked(m.get("days") == "weekdays")
        self.build_sources(connections, m.get("sources") or [])

    def build_sources(self, connections, saved):
        """The Bud's apps, plus any app already in the daily update, as checkable rows."""
        while self.apps.count():
            item = self.apps.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.sources, self.reasons, self.blocked = {}, {}, set()
        rows = {}
        for connection in connections or []:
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

    def counted(self):
        count = len(self.goals.toPlainText())
        self.counter.setVisible(count >= COUNT_FROM)
        self.counter.setText(f"{count} / {LIMIT}")
        role = "error" if count > LIMIT else "muted"
        if self.counter.property("role") != role:
            self.counter.setProperty("role", role)
            self.counter.style().unpolish(self.counter)
            self.counter.style().polish(self.counter)
        self.edited.emit()

    def too_long(self):
        return len(self.goals.toPlainText()) > LIMIT

    def time_finished(self):
        hour, minute = self.clock.hour_field.text(), self.clock.minute_field.text()
        return hour.isdigit() and 1 <= int(hour) <= 12 and minute.isdigit() and int(minute) <= 59

    def fields(self):
        """What is sent: the goals, the chosen apps, the time read once, the zone and the days."""
        # Show exactly the time that is sent, even when a field is still being typed in.
        self.clock.refresh()
        return {
            "goals": self.goals.toPlainText().strip(),
            "sources": [
                {"provider": provider, "resource": resource}
                for (provider, resource), box in self.sources.items()
                if box.isChecked()
            ],
            "local_time": clock(self.clock.time()),
            "tz": self.clock.timezone(),
            "days": "weekdays" if self.weekdays.isChecked() else "daily",
        }
