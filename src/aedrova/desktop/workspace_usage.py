"""Read the current workspace's shared AI allowance without blocking chat."""

from datetime import UTC, datetime

from PySide6.QtCore import QPoint, QRectF, Qt, QThreadPool, QTimer, Slot
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from aedrova.agents.managed import ManagedClient, application_origin
from aedrova.desktop.account import AccountJob
from aedrova.desktop.dialogs import label


class UsagePopover(QFrame):
    """A quiet summary of both windows. Opens from the usage line and closes on any click."""

    def __init__(self, parent, weekly, five_hour, notes):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setObjectName("UsagePopoverShell")
        shell = QVBoxLayout(self)
        shell.setContentsMargins(8, 8, 8, 8)
        panel = QFrame()
        panel.setObjectName("UsagePopover")
        shell.addWidget(panel)
        column = QVBoxLayout(panel)
        column.setContentsMargins(14, 10, 14, 10)
        column.setSpacing(6)
        column.addWidget(label("Usage remaining", "muted"))
        self.rows = []
        self.note = notes
        for title, left, reset in (
            ("5 hours", five_hour[0], five_hour[1]),
            ("This week", weekly[0], weekly[1]),
        ):
            if left is None:
                continue
            line = QHBoxLayout()
            line.setSpacing(12)
            line.addWidget(label(title))
            line.addStretch()
            value = label(f"{left}% left")
            value.setObjectName("UsageValue")
            line.addWidget(value)
            column.addLayout(line)
            if reset:
                column.addWidget(label(reset.capitalize(), "muted"), 0, Qt.AlignmentFlag.AlignRight)
            self.rows.append(("Next 5 hours" if title == "5 hours" else title, left, reset))
        if notes:
            column.addWidget(label(notes, "muted", wrap=True))
        self.column = column
        self.setFixedWidth(248)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        from aedrova.desktop.motion import fade_in_window

        fade_in_window(self, 140)


class Ring(QProgressBar):
    """How much of the window is used, as a small circle."""

    def __init__(self):
        super().__init__()
        self.setObjectName("WorkspaceUsageRing")
        self.setFixedSize(16, 16)
        self.setTextVisible(False)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = self.palette().color(QPalette.ColorRole.WindowText)
        box = QRectF(2, 2, 12, 12)
        for alpha, span in ((45, 360), (170, 360 * max(0, self.value()) / 100)):
            colour = QColor(ink)
            colour.setAlpha(alpha)
            painter.setPen(QPen(colour, 2))
            painter.drawArc(box, 90 * 16, -round(span * 16))


class WorkspaceUsage(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.scope = None
        self.job = None
        self.job_scope = None
        self.refresh_pending = False
        self.activation_tried = set()
        self.timer = QTimer(self)
        self.timer.setInterval(15_000)
        self.timer.timeout.connect(self.refresh)
        self.failures = 0
        self.retry = QTimer(self)
        self.retry.setSingleShot(True)
        self.retry.setInterval(3_000)
        self.retry.timeout.connect(self.refresh)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(2)
        # Named only when it is not the usual window: a spent week.
        self.caption = label("Next 5 hours", "muted")
        self.caption.hide()
        layout.addWidget(self.caption)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.bar = Ring()
        self.remaining = label("", "muted")
        row.addWidget(self.bar)
        row.addWidget(self.remaining)
        row.addStretch()
        layout.addLayout(row)
        self.bar.setAccessibleName("AI allowance used in the next 5 hours")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("AI usage. Press to see weekly and five-hour details")
        self.data = None
        self.popover = None
        self.note = label("", "muted", wrap=True)
        self.note.hide()
        layout.addWidget(self.note)
        self.hide()

    def sync_scope(self):
        connected = self.window.connected
        service = connected.account.service if connected and connected.active else None
        origin = application_origin() if service and service.user else ""
        scope = (
            (service, str(service.user.id), self.window.workspace_id, origin) if origin else None
        )
        if scope == self.scope:
            return
        self.scope = scope
        self.failures = 0
        self.retry.stop()
        self.setVisible(scope is not None)
        self.refresh_pending = False
        self.set_state("Checking…")
        if scope is None:
            self.timer.stop()
            return
        self.timer.start()
        self.refresh()

    def refresh(self, workspace=None):
        scope = self.scope
        if scope is None or (workspace is not None and workspace != scope[2]):
            return
        if self.job is not None:
            self.refresh_pending = True
            return
        service, expected, workspace, origin = scope

        def operation():
            _, _, access, user = service.realtime_credentials()
            if user == expected:
                try:
                    return ManagedClient(origin, access).balance(workspace)
                except RuntimeError as error:
                    if "not active yet" in str(error):
                        # A workspace with no plan yet is inactive, not unavailable.
                        return {"status": "inactive"}
                    raise
            return None

        self.job = AccountJob(operation)
        self.job_scope = scope
        self.job.signals.finished.connect(self.loaded)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object, bool)
    def loaded(self, data, ok):
        self.job = None
        current = self.job_scope is self.scope
        if current:
            self.failures = 0 if ok else self.failures + 1
            if self.failures == 1:
                # One slow or dropped check is not news: keep what is shown and ask again.
                self.retry.start()
            else:
                self.show_balance(data if ok else None)
        self.job_scope = None
        if (
            current
            and ok
            and isinstance(data, dict)
            and (data.get("status") != "active" or data.get("early_access_available"))
        ):
            # Not started yet, or a Free space the early-access beta can upgrade. Once per scope.
            self.activate()
        if self.refresh_pending:
            self.refresh_pending = False
            self.refresh()

    def activate(self):
        """Included AI starts on its own. The service still checks role and eligibility.

        One automatic attempt per account and workspace; Settings keeps the manual button.
        """
        scope = self.scope
        if scope is None or self.job is not None or scope[1:] in self.activation_tried:
            return
        self.activation_tried.add(scope[1:])
        service, expected, workspace, origin = scope

        def operation():
            _, _, access, user = service.realtime_credentials()
            if user == expected:
                return ManagedClient(origin, access).activate_free(workspace)
            return None

        self.set_state("Setting up…", detail="Turning on included AI for this workspace.")
        self.job = AccountJob(operation)
        self.job_scope = scope
        self.job.signals.finished.connect(self.activated)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object, bool)
    def activated(self, data, ok):
        self.job = None
        if self.job_scope is self.scope and ok and isinstance(data, dict):
            self.show_balance(data)
        elif self.job_scope is self.scope:
            self.set_state(
                "Inactive",
                detail="Included AI could not start automatically. "
                "A workspace owner can retry in Settings → Plan & AI access.",
            )
        self.job_scope = None
        if self.refresh_pending:
            self.refresh_pending = False
            self.refresh()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.show_details()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.show_details()
            return
        super().keyPressEvent(event)

    def show_details(self):
        data = self.data
        if not isinstance(data, dict) or self.popover is not None and self.popover.isVisible():
            return
        weekly = self.window_left(data.get("weekly_budget"), self.used(data, "weekly"))
        five = self.window_left(data.get("five_hour_budget"), self.used(data, "five_hour"))
        notes = ""
        if five == 0:
            notes = "AI is paused until the 5-hour window frees up. Chat still works."
        elif weekly == 0:
            notes = "AI is paused until this week’s usage ages out. Chat still works."
        self.popover = UsagePopover(
            self.window,
            (weekly, self.reset_words(data.get("weekly_reset_at"), short=False)),
            (five, self.reset_words(data.get("five_hour_reset_at"), short=True)),
            notes,
        )
        if (
            data.get("router")
            and self.scope
            and any(
                m.get("workspace_id") == self.scope[2]
                and m.get("user_id") == self.scope[1]
                and m.get("role") in ("owner", "admin")
                for m in self.window.account_dialog.snapshot.get("members", [])
            )
        ):
            from PySide6.QtWidgets import QPushButton

            button = QPushButton("Manage workspace models")
            button.clicked.connect(self.manage_models)
            self.popover.column.addWidget(button)
        self.popover.adjustSize()
        anchor = self.mapToGlobal(QPoint(self.width() + 4, self.height() - self.popover.height()))
        self.popover.move(anchor)
        self.popover.show()

    def manage_models(self):
        from aedrova.desktop.model_admin import ModelAdmin

        self.popover.close()
        if self.scope:
            self.model_admin = ModelAdmin(self)
            self.model_admin.open()

    def set_note(self, words):
        """Why AI is unavailable and until when, here and under the Build composer."""
        self.note.setText(words)
        self.note.setVisible(bool(words))
        page = getattr(self.window, "build_page", None)
        if page is not None:
            page.set_limit(words)

    def set_state(self, text, *, used=None, detail=""):
        if text != "Limit reached":
            self.set_note("")
        self.remaining.setText(text)
        if used is None:
            self.caption.hide()
        self.bar.setVisible(used is not None)
        self.bar.setValue(used or 0)
        # A healthy balance needs no words; they return when it is low or something is wrong.
        healthy = used is not None and used < 80 and text.endswith("% left")
        self.remaining.setVisible(not healthy)
        if text.endswith("% left"):
            detail = f"{text} · click for details" if detail == "Click for details" else detail
        self.setToolTip(detail)

    @staticmethod
    def used(data, window):
        """Finished usage. `spent` also holds the worst case of requests still running, which
        made the number drop and rebound. Older services only send `spent`."""
        settled = data.get(window + "_settled")
        return settled if type(settled) is int else data.get(window + "_spent")

    @staticmethod
    def window_left(budget, spent):
        """Percent left in one window, or None when the server did not report it."""
        if type(budget) is not int or budget <= 0 or type(spent) is not int:
            return None
        return 100 * max(0, budget - max(0, spent)) // budget

    @staticmethod
    def reset_words(stamp, *, short):
        now = datetime.now(UTC).timestamp()
        if type(stamp) is not int or stamp <= now or stamp > 4_102_444_800:
            return ""
        if short:
            hours, minutes = divmod(int((stamp - now) // 60), 60)
            return f"resets in {hours} h {minutes:02d} min" if hours else f"resets in {minutes} min"
        moment = datetime.fromtimestamp(stamp).astimezone()
        date = f"{moment.strftime('%a %b')} {moment.day}"
        clock = f"{moment.hour % 12 or 12}:{moment.minute:02d} {moment.strftime('%p')}"
        return f"resets {date}, {clock}"

    def show_balance(self, data):
        if not isinstance(data, dict):
            self.set_state("Unavailable", detail="Could not refresh your workspace’s AI usage.")
            return
        keys = ("plan", "status", "personal", "early_access", "router", "model_revision")
        plan = tuple(data.get(key) for key in keys)
        if hasattr(self.window, "composer") and plan != getattr(self, "_model_plan", None):
            self._model_plan = plan
            from aedrova.desktop.model_picker import sync

            sync(self.window, force=True)
        if data.get("status") != "active":
            self.set_state("Inactive", detail="Included AI is inactive for this workspace.")
            return
        weekly = self.window_left(data.get("weekly_budget"), self.used(data, "weekly"))
        five = self.window_left(data.get("five_hour_budget"), self.used(data, "five_hour"))
        if weekly is not None:
            self.data = data
            # The main line is always the five-hour window; a full week still stops work.
            shown = five if five is not None else weekly
            text = "<1% left" if 0 < shown < 1 else f"{shown}% left"
            full = [name for name, value in (("5-hour", five), ("weekly", weekly)) if value == 0]
            # Nothing available only because of holds is not a reached limit.
            held = any(
                data.get(name + "_spent") != self.used(data, name)
                for name in ("five_hour", "weekly")
            )
            if full or (data.get("available") == 0 and not held):
                text = "Limit reached"
            if weekly == 0:
                self.caption.setText("This week")
            else:
                self.caption.setText("Next 5 hours")
            self.caption.setVisible(weekly == 0)
            used = 100 if weekly == 0 or text == "Limit reached" else 100 - shown
            self.set_state(text, used=used, detail="Click for details")
            if text == "Limit reached":
                window = "weekly" if weekly == 0 else "five_hour"
                stamp = data.get(window + "_reset_at")
                when = self.reset_words(stamp, short=window == "five_hour")
                words = f"AI {when}" if when else "AI is paused until the limit resets."
                if not full:  # neither window is spent, so it is the longer limit
                    reset = data.get("reset_at")
                    words = "This month’s AI limit is reached."
                    if type(reset) is int and 0 < reset < 4_102_444_800:
                        day = datetime.fromtimestamp(reset, UTC)
                        words += f" Resets {day.strftime('%b')} {day.day}."
                self.set_note(words)
            return
        budget = data.get("monthly_budget", data.get("allowance"))
        settled = data.get("monthly_settled")
        spent = settled if type(settled) is int else data.get("monthly_spent", data.get("spent"))
        if type(budget) is not int or budget <= 0 or type(spent) is not int:
            self.set_state("Unavailable")
            return
        remaining = max(0, budget - max(0, spent))
        percent = 100 * remaining // budget
        text = "<1% left" if remaining and not percent else f"{percent}% left"
        used = 100 - percent
        detail = f"{text} in your shared monthly AI allowance."
        pending = data.get("monthly_pending")
        if type(settled) is not int:
            detail += " This estimate can change while requests finish."
        elif type(pending) is int and pending > 0:
            detail += " Requests in progress have reserved some of this allowance."
        if data.get("available") == 0:
            text = "Limit reached"
            detail = f"AI is at a usage limit. {detail}"
        reset = data.get("reset_at")
        if type(reset) is int and 0 < reset < 4_102_444_800:
            date = datetime.fromtimestamp(reset, UTC).strftime("%b %d")
            detail += f" Monthly allowance resets {date} (UTC)."
        if text.endswith("% left") and type(settled) is not int:
            text = "≈" + text
        self.set_state(text, used=used, detail=detail)
