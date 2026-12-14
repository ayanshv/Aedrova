"""Browser sign-in for a single tool, reported as plain signals.

Uses the same service endpoints and safety checks as the connector gallery: the
authorization link must come from Aedrova's own origin, sign-in waits up to ten
minutes, and nothing is reported as connected until the service says so.
"""

import re
import time
from urllib.parse import urlencode

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices

from aedrova.agents.managed import connector_origin
from aedrova.dots.client import client

CONNECTION_HOURS = 30 * 24  # 30 days; the owner chose this on 2026-12-14
WAIT_SECONDS = 600
EXPIRED = "Sign-in expired. Try again."
UNFINISHED = "Sign-in did not finish. Try again."
NO_BROWSER = "Your browser could not open. Try again."
BAD_LINK = "The service returned an invalid sign-in link."


class BudOAuth(QObject):
    waiting = Signal()
    choose_resource = Signal(list, bool)
    connected = Signal()
    failed = Signal(str)

    def __init__(self, parent, run, workspace):
        super().__init__(parent)
        self.run, self.workspace = run, workspace
        self.state, self.deadline, self.attempt = "", 0.0, None
        self.timer = QTimer(self)
        self.timer.setInterval(3000)
        self.timer.timeout.connect(self.poll)
        # Waiting has one deadline, even while the person is choosing what to share.
        self.expiry = QTimer(self)
        self.expiry.setSingleShot(True)
        self.expiry.timeout.connect(lambda: self.state and self.fail(EXPIRED))

    @property
    def active(self):
        return bool(self.state) or self.attempt is not None

    def stop(self):
        self.timer.stop()
        self.expiry.stop()
        self.state, self.attempt = "", None

    def fail(self, message):
        self.stop()
        self.failed.emit(message)

    def request_failed(self):
        """A dialog request failed: before the browser opened, give up; while waiting, wait on."""
        if self.state:
            self.timer.start()
        elif self.attempt is not None:
            self.fail(UNFINISHED)

    def host_visible(self):
        host = self.parent()
        return not hasattr(host, "isVisible") or host.isVisible()

    def start(self, provider, bud_id):
        self.stop()
        attempt = self.attempt = object()
        body = {
            "workspace": self.workspace,
            "dot": bud_id,
            "provider": provider["id"],
            "resource": "",
            "hours": CONNECTION_HOURS,
        }
        if not bud_id:
            # A workspace connection made outside any Bud; the dot only picks where to return.
            del body["dot"]

        def started(value):
            if self.attempt is not attempt:
                return
            state = value.get("state", "")
            origin = connector_origin()
            if (
                not re.fullmatch(r"[A-Za-z0-9_-]{40,100}", state)
                or not origin
                or value.get("url") != origin.rstrip("/") + "/buds/authorize/" + state
            ):
                self.fail(BAD_LINK)
                return
            if not QDesktopServices.openUrl(QUrl(value["url"])):
                self.fail(NO_BROWSER)
                return
            self.state, self.deadline = state, time.monotonic() + WAIT_SECONDS
            self.timer.start()
            self.expiry.start(WAIT_SECONDS * 1000)
            self.waiting.emit()

        # A run that returns False was skipped by a busy dialog; nothing will call back.
        if (
            self.run(
                lambda service: client(service).request("/api/buds/oauth/start", body), started
            )
            is False
        ):
            self.fail(UNFINISHED)

    def poll(self):
        if not self.state:
            return
        if time.monotonic() >= self.deadline or not self.host_visible():
            self.fail(EXPIRED)
            return
        state = self.state
        self.timer.stop()

        def checked(value):
            if state != self.state:
                return
            status = value.get("status")
            if status == "connected":
                self.stop()
                self.connected.emit()
            elif status == "choose_resource":
                self.choose_resource.emit(
                    list(value.get("resources", [])), bool(value.get("requires_link"))
                )
            elif status == "failed":
                self.fail(UNFINISHED)
            else:
                self.timer.start()

        if (
            self.run(
                lambda service: client(service).request(
                    "/api/buds/oauth/status?" + urlencode({"state": state})
                ),
                checked,
            )
            is False
        ):
            self.timer.start()

    def select(self, resource):
        if not self.state:
            return
        if time.monotonic() >= self.deadline:
            self.fail(EXPIRED)
            return
        body = {"state": self.state, "resource": resource}

        def done(_value):
            self.stop()
            self.connected.emit()

        # A busy dialog skips the request; try again shortly so the choice is never lost.
        if (
            self.run(lambda service: client(service).request("/api/buds/oauth/select", body), done)
            is False
        ):
            self.timer.stop()
            QTimer.singleShot(300, self, lambda: self.select(resource))

    def enable_search(self, bud_id, topic):
        self.stop()
        attempt = self.attempt = object()
        body = {
            "workspace": self.workspace,
            "dot": bud_id,
            "topic": topic,
            "hours": CONNECTION_HOURS,
        }

        def done(_value):
            if self.attempt is attempt:
                self.stop()
                self.connected.emit()

        if (
            self.run(
                lambda service: client(service).request("/api/buds/connections/search", body), done
            )
            is False
        ):
            self.fail(UNFINISHED)
