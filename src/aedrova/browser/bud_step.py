"""A single desktop Bud request, serialized with the main agent by BrowserController."""

import json

from PySide6.QtCore import QTimer, QUrl

from aedrova.browser import scripts
from aedrova.browser.policy import Refusal, check_url, decide, sensitive_field

CHANGED = "That page changed. Ask again before using the new page."
KEYS = {"Enter", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Tab"}


class BudStep:
    def __init__(self, controller, action, args, future, task, title):
        self.controller, self.panel = controller, controller.panel
        self.action, self.args, self.future = action, args, future
        self.task = task
        self.title = " ".join(str(title).split())[:80] or "Bud task"
        self.page = self.panel.page
        self.initial = self.document()
        self.prompt = None
        self.loading = False

    def document(self):
        return (
            self.page,
            self.controller.document_revision,
            self.page.url().toEncoded().data().decode(),
        )

    def done(self, result):
        if self.controller.bud_step is not self:
            return
        if self.loading:
            self.page.loadFinished.disconnect(self.loaded)
            self.loading = False
        self.controller.bud_step = None
        if self.prompt is not None and self.panel.pending is self.prompt:
            self.panel.answer(False)
        self.controller.finish(self.future, result)

    def active(self):
        if self.controller.bud_step is not self:
            return False
        if self.future.cancelled() or self.panel.page is not self.page or self.controller.stopped:
            self.done(Refusal("The browser stopped."))
            return False
        return True

    def unchanged(self):
        if not self.active():
            return False
        if self.document() != self.initial or self.page.isLoading():
            self.done(Refusal(CHANGED))
            return False
        return True

    def checked(self, url):
        return check_url(
            url, **({"resolver": self.controller.resolver} if self.controller.resolver else {})
        )

    def start(self):
        if not self.task:
            raise Refusal("This step needs a Bud task.")
        if self.action == "wait":
            seconds = max(1, min(10, int(self.args.get("seconds", 1))))
            QTimer.singleShot(seconds * 1000, self.controller, lambda: self.done("Waited."))
            return
        if self.action == "open":
            self.target = QUrl(self.checked(self.args.get("url", "")))
            host = self.target.host()
            mode = self.controller.mode()
            # A Bud asks before any new site even in Full access: the path or a subdomain could
            # carry data out. An address carrying data in its query always asks.
            if (
                decide(
                    "auto" if mode == "full" else mode,
                    "open",
                    host=host,
                    approved=self.panel.approved,
                    url=self.target.toString(),
                )
                == "ask"
            ):
                self.ask(f"Open {host} for this task?", self.open)
            else:
                self.open()
            return
        if not self.unchanged():
            return
        if self.page.url().scheme() not in {"http", "https"}:
            raise Refusal("Open a public web page first.")
        self.checked(self.initial[2])
        self.host = self.page.url().host()
        if self.controller.bud_document == (self.task, self.initial):
            self.perform()
        else:
            self.ask(
                f"Allow this task to use the existing page on {self.host} and share its "
                f"text with the Bud for this step only?",
                self.perform,
            )

    def ask(self, question, proceed):
        def decided(allowed):
            self.prompt = None
            if not self.unchanged():
                return
            if allowed:
                proceed()
            else:
                self.done(Refusal("The person said no. Do not try the same step again."))

        self.prompt = decided
        self.panel.ask(f"Bud task “{self.title}”\n{question}", decided)
        if self.panel.pending is decided:
            self.panel.deny.setFocus()

    def open(self):
        if not self.active():
            return
        self.controller.bud_document = None
        self.loading = True
        self.page.loadFinished.connect(self.loaded)
        self.panel.view.load(self.target)

    def loaded(self, ok):
        if not self.active():
            return
        if not ok or self.page.url() != self.target or self.page.isLoading():
            self.done(Refusal("The requested page did not open. Check the address and try again."))
            return
        self.initial = self.document()
        self.controller.bud_document = self.task, self.initial
        self.read()

    def script(self, source, callback):
        if not self.unchanged():
            return
        # Check the document again in the renderer in case navigation raced the Qt dispatch.
        guard = f"location.href === {json.dumps(self.initial[2])}"
        source = f"({guard} ? ({source.strip().rstrip(';')}) : null)"

        def received(data):
            if not self.unchanged():
                return
            if not isinstance(data, dict) or data.get("error"):
                self.done(Refusal("This step could not run on that page."))
            else:
                callback(data)

        self.controller.run_script(source, received)

    def read(self):
        def got(data):
            if QUrl(data.get("url", "")) != self.page.url():
                self.done(Refusal(CHANGED))
                return
            # A signed URL or fragment must not be copied to the remote worker.
            address = QUrl(self.page.url())
            address.setQuery("")
            address.setFragment("")
            data["url"] = address.toString()
            self.done(self.controller.summary(data, controls_first=True)[:11700])

        self.script(scripts.READ, got)

    def perform(self):
        if self.action in {"read", "screenshot"}:
            # Only the text summary can cross the device channel.
            self.read()
        elif self.action == "scroll":
            pixels = -600 if self.args.get("direction") == "up" else 600
            self.script(
                f"(() => {{ window.scrollBy(0, {pixels}); return {{}}; }})()",
                lambda _: self.done("Scrolled."),
            )
        elif self.action == "back":
            # History can contain a completely unrelated page. Never return its text here.
            self.ask("Go back one page in this browser?", self.back)
        elif self.action == "press":
            key = self.args.get("text")
            if key not in KEYS:
                self.done(Refusal("That key is not available."))
                return

            def focused(info):
                if any(sensitive_field(field) for field in [info, *info.get("fields", [])]):
                    self.done(Refusal("This field needs the person to use it directly."))
                    return
                self.ask(f"Press {key} on {self.host}?", lambda: self.press(key))

            self.script(scripts.FOCUS, focused)
        elif self.action in {"click", "type"}:
            ref = str(self.args.get("ref", ""))
            if not ref.isascii() or not ref.isdecimal() or len(ref) > 2:
                self.done(Refusal("Read the page to find that element."))
                return
            self.ref = json.dumps(ref)
            self.script(scripts.INSPECT % self.ref, self.inspect)
        else:
            self.done(Refusal("That browser action is not available."))

    def back(self):
        self.controller.bud_document = None
        self.panel.view.back()
        self.done("Went back. Read the page to check its contents.")

    def press(self, key):
        self.script(scripts.PRESS % json.dumps(key), lambda _: self.done("Pressed the key."))

    def inspect(self, info):
        if sensitive_field(info):
            self.done(Refusal("This field needs the person to use it directly."))
            return
        text = str(self.args.get("text", ""))[:2000]
        if self.action == "type":
            if not info.get("editable"):
                self.done(Refusal("That element is not a text field."))
                return
            script = scripts.TYPE % (self.ref, json.dumps(text), "false")
            question = f"Type into the selected field on {self.host}?"
        else:
            script = scripts.CLICK % self.ref
            label = info.get("text") or info.get("aria") or info.get("tag") or "this control"
            question = f"Click “{' '.join(label.split())[:80]}” on {self.host}?"

        def proceed():
            # Check that the element is still the one the person approved, in the same JS turn.
            expected = json.dumps(info)
            check = scripts.INSPECT % self.ref
            guarded = f"""(() => {{
                const actual = {check};
                if (!actual || !Object.entries({expected}).every(([k,v]) => actual[k] === v))
                    return null;
                return {script.strip()};
            }})()"""
            self.script(
                guarded, lambda _: self.done("Clicked." if self.action == "click" else "Typed.")
            )

        mode = self.controller.mode()
        if decide("auto" if mode == "full" else mode, self.action, info=info, text=text) == "ask":
            self.ask(question, proceed)
        else:
            proceed()
