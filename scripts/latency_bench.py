"""Measure how long a chat message takes to answer, stage by stage.

Two modes:

  simulated (default)
      Runs the real reply pipeline (QueryJob, context gathering, managed client, reply
      streaming) against a fake Supabase and a fake Aedrova gateway on localhost. Every
      network call waits a fixed round-trip time, so the result shows how much time the
      pipeline itself adds: how many calls it makes, which ones wait on each other, and when
      the first words appear. The model's own thinking time is one fixed number for every
      scenario, so before/after differences come only from the pipeline, never from the model.

      QT_QPA_PLATFORM=offscreen uv run python scripts/latency_bench.py --runs 5

  live
      Times real requests against an Aedrova server and its model provider: starting a run,
      the first byte, the first visible word, the finished reply and giving the run back.
      Needs a signed-in access token. Nothing is printed except timings.

      AEDROVA_BENCH_ORIGIN=https://aedrova.com AEDROVA_BENCH_WORKSPACE=<workspace id> \\
      AEDROVA_BENCH_TOKEN=<access token> uv run python scripts/latency_bench.py --live

      Or let it borrow the Aedrova app's saved sign-in (quit Aedrova first). The token stays
      inside this process and is never printed. Without a workspace it lists yours and stops:

      uv run python scripts/latency_bench.py --live --app-session [--workspace <id>]

Results print as a table and are written as JSON next to --out, so two runs can be compared.
"""

import argparse
import base64
import json
import os
import re
import statistics
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

WORKSPACE = "11111111-1111-4111-8111-111111111111"
USER = "22222222-2222-4222-8222-222222222222"
BUD = "33333333-3333-4333-8333-333333333333"
CONNECTION = "44444444-4444-4444-8444-444444444444"
CITATION = f"bud:{BUD}:{CONNECTION}:recent_changes"
BUSY = "This build already has a model request running. Wait before retrying."

# What each scenario sends, and how the app would receive it.
SCENARIOS = [
    {"name": "greeting", "task": "Hey! How is your day going?"},
    {"name": "factual", "task": "What is the difference between TCP and UDP?"},
    {"name": "workspace", "task": "What did we decide about the pricing page?"},
    {"name": "summary", "task": "Summarize the messages in this channel"},
    {
        "name": "research",
        "task": "Investigate our recent onboarding decisions and list the open questions",
    },
    {"name": "connected_app", "task": "@GitHub what changed in the repo this week?", "bud": True},
    {"name": "build", "task": "Add a dark mode toggle to the settings screen", "build": True},
]


def percentile(values, share):
    values = sorted(values)
    if not values:
        return None
    index = min(len(values) - 1, max(0, round(share * (len(values) - 1))))
    return values[index]


def summarize(rows, field):
    values = [r[field] for r in rows if r.get(field) is not None]
    if not values:
        return None
    return {"p50": round(statistics.median(values)), "p95": round(percentile(values, 0.95))}


# ----------------------------------------------------------------------------------------------
# Fake Supabase: real IdentityService, fake HTTP answers, a fixed wait on every request.
# ----------------------------------------------------------------------------------------------


class FakeSupabase:
    def __init__(self, rtt_ms, channels):
        self.rtt = rtt_ms / 1000
        self.channels = [
            {
                "id": f"00000000-0000-4000-8000-{index:012d}",
                "workspace_id": WORKSPACE,
                "name": f"channel-{index}",
                "private": False,
            }
            for index in range(channels)
        ]
        self.calls = 0
        self.peak = 0
        self.active = 0
        self.lock = threading.Lock()

    def message(self, channel, number):
        return {
            "id": f"{int(channel[-8:]):08x}-0000-4000-8000-{number:012d}",
            "channel_id": channel,
            "sequence": number,
            "parent_id": None,
            "author_id": USER,
            "body": f"Note {number}: we decided the pricing page shows annual first.",
            "created_at": "2026-12-01T00:00:00Z",
            "decision": False,
        }

    def answer(self, request):
        path = request.url.path
        query = parse_qs(urlsplit(str(request.url)).query)
        body = json.loads(request.content or b"{}") if request.method == "POST" else {}
        if path == "/auth/v1/user":
            return {
                "id": USER,
                "aud": "authenticated",
                "role": "authenticated",
                "email": "bench@example.com",
                "app_metadata": {},
                "user_metadata": {},
                "created_at": "2026-01-01T00:00:00Z",
            }
        if path == "/rest/v1/workspaces":
            return [{"id": WORKSPACE, "name": "Bench"}]
        if path == "/rest/v1/workspace_members":
            return [{"workspace_id": WORKSPACE, "user_id": USER, "role": "owner"}]
        if path == "/rest/v1/channels":
            return [] if any(v.startswith("gt.") for v in query.get("id", [])) else self.channels
        if path == "/rest/v1/rpc/memory_list":
            return {"items": [], "total": 0}
        if path == "/rest/v1/rpc/context_revision":
            return 1
        if path == "/rest/v1/rpc/search_workspace_context":
            channel = self.channels[0]["id"]
            return [self.message(channel, n) for n in range(1, 6)]
        if path == "/rest/v1/rpc/message_page":
            channel = body.get("p_channel")
            if body.get("p_parent"):
                return []
            if body.get("p_before"):
                return []
            return [self.message(channel, n) for n in range(1, 21)]
        if path == "/rest/v1/messages":
            ids = [v.removeprefix("eq.") for v in query.get("id", [])]
            channels = [v.removeprefix("eq.") for v in query.get("channel_id", [])]
            if ids and channels:
                number = int(ids[0][-12:])
                return [self.message(channels[0], number)]
            return []
        return []

    def handle(self, request):
        with self.lock:
            self.calls += 1
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(self.rtt)
            return httpx.Response(200, json=self.answer(request))
        finally:
            with self.lock:
                self.active -= 1


def token():
    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    claims = {"sub": USER, "exp": int(time.time()) + 3600, "role": "authenticated"}
    return (
        part({"alg": "HS256", "typ": "JWT"})
        + "."
        + part(claims)
        + "."
        + base64.urlsafe_b64encode(b"bench-signature").rstrip(b"=").decode()
    )


def signed_in_service(supabase):
    from aedrova.identity import service as module

    real = httpx.Client
    module.httpx.Client = lambda **kw: real(transport=httpx.MockTransport(supabase.handle), **kw)
    try:
        connection = SimpleNamespace(url="https://bench.supabase.test", public_key="anon")
        service = module.IdentityService(connection, meeting_context_enabled=False)
    finally:
        module.httpx.Client = real
    service.client.auth.set_session(token(), "refresh")
    service.user = service.client.auth.get_user().user
    service.realtime_credentials = lambda: (connection.url, "anon", token(), USER)
    return service


# ----------------------------------------------------------------------------------------------
# Fake Aedrova gateway: /api/runs, one model request per run, streamed replies, Bud tools.
# ----------------------------------------------------------------------------------------------


class Gateway:
    def __init__(self, server_ms, connect_ms, model_ms, words, word_ms):
        self.server = server_ms / 1000
        self.connect = connect_ms / 1000
        self.model = model_ms / 1000
        self.words, self.word = words, word_ms / 1000
        self.pending = set()
        self.lock = threading.Lock()
        self.events = []
        self.connections = 0
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                with gateway.lock:
                    gateway.connections += 1
                time.sleep(gateway.connect)  # TCP and TLS setup on a new connection

            def log_message(self, *_):
                pass

            def json(self, status, value):
                data = json.dumps(value).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                time.sleep(gateway.server)
                if self.path.startswith("/api/dots"):
                    return self.json(200, {"items": [gateway.bud()]})
                return self.json(404, {"error": "Not found"})

            def do_POST(self):
                size = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(size) or b"{}")
                if self.path == "/api/runs":
                    time.sleep(gateway.server)
                    gateway.events.append(("run", body.get("task_kind", "general")))
                    return self.json(200, gateway.run(body))
                if self.path.endswith("/close"):
                    time.sleep(gateway.server)
                    return self.json(200, {"ok": True})
                if self.path == "/api/dots/tools":
                    time.sleep(gateway.server)
                    return self.json(200, {"results": [gateway.evidence()]})
                if self.path.endswith("/responses"):
                    return gateway.respond(self, body)
                return self.json(404, {"error": "Not found"})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.origin = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def bud(self):
        return {
            "id": BUD,
            "name": "GitHub",
            "provider": "github",
            "resource": "acme/app",
            "status": "Connected",
            "version": 1,
            "role": "engineering",
            "instructions": "",
            "tools": ["recent_changes"],
            "connections": [
                {
                    "id": CONNECTION,
                    "provider": "github",
                    "resource": "acme/app",
                    "status": "Connected",
                    "version": 1,
                }
            ],
        }

    def evidence(self):
        return {
            "dot": BUD,
            "dot_version": 1,
            "name": "GitHub",
            "connection_id": CONNECTION,
            "connection_version": 1,
            "tool": "recent_changes",
            "citation": CITATION,
            "untrusted": True,
            "coverage": "Recent merged pull requests in acme/app.",
            "records": [{"title": "Merged: faster sign-in"}],
        }

    def run(self, body):
        identifier = "run" + os.urandom(12).hex()
        return {
            "id": identifier,
            "token": "tok" + os.urandom(20).hex(),
            "provider": "codex",
            "model": "or-openai.gpt-6.2-sol",
            "base_url": self.origin + "/gateway/codex/v1",
            "limits": {"output_tokens": 4096, "run_seconds": 7200},
            "model_capabilities": {
                "reasoning_efforts": ["low", "medium", "high", "xhigh"],
                "task_kind": body.get("task_kind", "general"),
            },
            "run_seconds": 7200,
        }

    def respond(self, handler, body):
        run = handler.headers.get("Authorization", "")
        with self.lock:
            busy = run in self.pending
            if not busy:
                self.pending.add(run)
        if busy:
            return handler.json(409, {"error": BUSY})
        prompt = body.get("input", "")
        purpose = (
            "checklist"
            if prompt.startswith("List the")
            else "tool_router"
            if prompt.startswith("Select only relevant read-only Bud tools")
            else "reply"
        )
        self.events.append(("model", purpose, (body.get("reasoning") or {}).get("effort")))
        try:
            time.sleep(self.server)  # the gateway's own checks before it calls the provider
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream")
            handler.send_header("Transfer-Encoding", "chunked")
            handler.end_headers()

            def send(event):
                data = ("data: " + json.dumps(event) + "\n\n").encode()
                handler.wfile.write(f"{len(data):X}\r\n".encode() + data + b"\r\n")
                handler.wfile.flush()

            time.sleep(self.model)
            question = (re.search(r'\nQuestion: ("(?:[^"\\]|\\.)*")', prompt) or [None, '""'])[1]
            question = json.loads(question)
            if purpose == "checklist":
                words = ["Reading the request\n", "Writing the reply\n"]
            elif purpose == "tool_router":
                words = [json.dumps({"calls": [{"dot": BUD, "tool": "recent_changes"}]})]
            elif "AEDROVA_BUILD" in prompt and "dark mode" in question:
                words = ["AEDROVA_BUILD"]
            elif CITATION in prompt and "github" in question.lower():
                words = [f"Sign-in got faster [{CITATION}]. "] + ["More "] * (self.words - 1)
            elif "pricing page" in question or "Summarize" in question or "onboarding" in question:
                cite = re.search(r'"message": \{"id": "([0-9a-f-]{36})"', prompt)
                words = [f"We chose annual first [message:{cite[1]}]. "] + ["Detail "] * (
                    self.words - 1
                )
            else:
                words = ["Word "] * self.words
            for word in words:
                send({"type": "response.output_text.delta", "delta": word})
                time.sleep(self.word)
            send({"type": "response.completed", "response": {"status": "completed"}})
            handler.wfile.write(b"0\r\n\r\n")
        finally:
            with self.lock:
                self.pending.discard(run)


# ----------------------------------------------------------------------------------------------
# Simulated runs through the real QueryJob.
# ----------------------------------------------------------------------------------------------


def wires_chat_checklist():
    """Whether this checkout still asks for a written checklist on every chat reply."""
    import inspect

    from aedrova.desktop import dot_analysis

    return "request_steps(" in inspect.getsource(dot_analysis.start_analysis)


@contextmanager
def environment(gateway):
    saved = {k: os.environ.get(k) for k in ("AEDROVA_MANAGED_ORIGIN", "AEDROVA_CONNECTOR_ORIGIN")}
    os.environ["AEDROVA_MANAGED_ORIGIN"] = gateway.origin
    os.environ["AEDROVA_CONNECTOR_ORIGIN"] = gateway.origin
    os.environ["AEDROVA_AI_ACCESS_MODE"] = "included"
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def simulate_once(scenario, supabase, gateway, checklist):
    from aedrova.agents import step_plan
    from aedrova.desktop.dot_analysis import QueryJob

    service = signed_in_service(supabase)
    bud = None
    if scenario.get("bud"):
        bud = {"id": BUD, "name": "GitHub", "version": 1, "role": "engineering"}
    supabase.calls = 0
    supabase.peak = 0
    gateway.events.clear()
    gateway.connections = 0
    marks = {}
    started = time.perf_counter()

    def mark(name):
        marks.setdefault(name, (time.perf_counter() - started) * 1000)

    job = QueryJob(
        service,
        WORKSPACE,
        supabase.channels[0]["id"],
        scenario["task"],
        "codex",
        bud=bud,
        can_build=bool(scenario.get("build")),
        model=("codex", "auto"),
    )
    if bud:
        job.bud = {**bud, "name": "GitHub"}
    checklist_threads = []
    if checklist:

        def access_ready(access):
            thread = threading.Thread(
                target=step_plan.steps_for,
                args=(access, scenario["task"], "chat", job.runner.cancelled),
            )
            thread.start()
            checklist_threads.append(thread)

        job.signals.access.connect(access_ready)
    job.signals.access.connect(lambda _a: mark("run_ready_ms"))
    job.signals.progress.connect(lambda _t: mark("first_progress_ms"))
    job.signals.reply.connect(lambda text: text.strip() and mark("first_words_ms"))
    result = {}
    job.signals.finished.connect(lambda value: (mark("finished_ms"), result.update(value)))
    job.run()
    for thread in checklist_threads:
        thread.join()
    if result.get("error"):
        raise RuntimeError(f"{scenario['name']}: {result['text']}")
    trace = getattr(job, "trace", None)
    if trace is not None:
        # The job's own record: streamed words arrive on another thread, so queued signals
        # would only count them once an event loop runs.
        for stage in ("context", "run_ready", "asked", "first_words", "answered", "delivered"):
            if stage + "_ms" in trace.marks:
                marks[stage + "_ms"] = trace.marks[stage + "_ms"]
        if "delivered_ms" in marks:
            marks["finished_ms"] = marks["delivered_ms"]
    if "first_words_ms" not in marks:
        # Nothing streamed: the whole reply appears at once when it is finished.
        marks["first_words_ms"] = marks["finished_ms"]
    models = [e for e in gateway.events if e[0] == "model"]
    return {
        **{k: round(v, 1) for k, v in marks.items()},
        "supabase_calls": supabase.calls,
        "supabase_peak_parallel": supabase.peak,
        "model_calls": len(models),
        "model_purposes": [e[1] for e in models],
        "efforts_requested": sorted({str(e[2]) for e in models}),
        "task_kind": next((e[1] for e in gateway.events if e[0] == "run"), None),
        "new_connections": gateway.connections,
        "outcome": "build" if result.get("build") else "text",
    }


def simulated(args):
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.instance() or QCoreApplication([])
    supabase = FakeSupabase(args.supabase_ms, args.channels)
    gateway = Gateway(args.server_ms, args.connect_ms, args.model_ms, args.words, args.word_ms)
    checklist = wires_chat_checklist()
    report = {
        "mode": "simulated",
        "assumptions": {
            "supabase_round_trip_ms": args.supabase_ms,
            "aedrova_server_work_ms": args.server_ms,
            "new_connection_ms": args.connect_ms,
            "model_first_token_ms": args.model_ms,
            "reply_words": args.words,
            "ms_per_word": args.word_ms,
            "workspace_channels": args.channels,
            "chat_checklist_model_call": checklist,
        },
        "scenarios": {},
    }
    with environment(gateway):
        for scenario in SCENARIOS:
            rows = [simulate_once(scenario, supabase, gateway, checklist) for _ in range(args.runs)]
            last = rows[-1]
            report["scenarios"][scenario["name"]] = {
                "first_progress_ms": summarize(rows, "first_progress_ms"),
                "run_ready_ms": summarize(rows, "run_ready_ms"),
                "first_words_ms": summarize(rows, "first_words_ms"),
                "finished_ms": summarize(rows, "finished_ms"),
                **{
                    k: last[k]
                    for k in (
                        "supabase_calls",
                        "supabase_peak_parallel",
                        "model_calls",
                        "model_purposes",
                        "efforts_requested",
                        "task_kind",
                        "new_connections",
                        "outcome",
                    )
                },
            }
    return report


# ----------------------------------------------------------------------------------------------
# Live runs against a real server.
# ----------------------------------------------------------------------------------------------

LIVE = [
    ("greeting", "general", "Hey! How is your day going?"),
    ("factual", "general", "What is the difference between TCP and UDP?"),
    ("summary", "context", "Summarize this in one sentence: the team chose annual pricing first."),
    ("research", "research", "List three risks of launching a beta without a waitlist."),
]


@contextmanager
def app_session():
    """The Aedrova app's saved sign-in, refreshed and saved back exactly as the app does.

    The app holds a lock while it runs, and a refresh here rotates the saved sign-in, so this
    refuses to run while the app is open rather than signing it out.
    """
    from PySide6.QtCore import QCoreApplication, QLockFile, QSettings, QStandardPaths

    from aedrova.identity.service import Connection, IdentityService
    from aedrova.identity.session_vault import SessionVault

    app = QCoreApplication.instance() or QCoreApplication([])
    app.setApplicationName("Aedrova")
    app.setOrganizationName("Aedrova")
    connection = Connection.for_application()
    vault = SessionVault.for_connection(connection) if connection else None
    if vault is None:
        raise SystemExit("No saved Aedrova sign-in on this computer.")
    location = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    lock = QLockFile(str(location / f"session-{vault.scope}.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        raise SystemExit("Quit Aedrova first: it is using the saved sign-in.")
    try:
        slot = QSettings("Aedrova", "Desktop").value(f"sessionSlot/{vault.scope}", "", type=str)
        if len(slot) != 32:
            raise SystemExit("Aedrova has no saved sign-in. Open it and sign in once.")
        service = IdentityService(connection)
        user, _saved = service.restore_session(vault, slot)
        if user is None:
            raise SystemExit("The saved sign-in has expired. Open Aedrova and sign in again.")
        yield service
    finally:
        lock.unlock()


def live(args):
    if args.app_session:
        with app_session() as service:
            if not args.workspace:
                for row in service.snapshot()["workspaces"]:
                    print(row["id"], row.get("name", ""))
                raise SystemExit("Run again with --workspace <id> from the list above.")
            token = service.client.auth.get_session().access_token
            return timed_live(
                args,
                os.environ.get("AEDROVA_BENCH_ORIGIN", "https://aedrova.com"),
                args.workspace,
                token,
            )
    return timed_live(
        args,
        os.environ["AEDROVA_BENCH_ORIGIN"],
        args.workspace or os.environ["AEDROVA_BENCH_WORKSPACE"],
        os.environ["AEDROVA_BENCH_TOKEN"],
    )


def timed_live(args, origin, workspace, access_token):
    from aedrova.agents.managed import ManagedClient
    from aedrova.agents.replies import reply

    report = {"mode": "live", "origin": origin, "scenarios": {}}
    for name, kind, prompt in LIVE:
        rows = []
        for _ in range(args.runs):
            cancelled = threading.Event()
            managed = ManagedClient(origin, access_token)
            marks = {}
            started = time.perf_counter()
            try:
                body = {"model": "auto", "task_kind": kind}
                try:
                    access = managed.begin(workspace, "codex", os.urandom(16).hex(), **body)
                except RuntimeError as refused:
                    if kind != "context" or "task_kind" not in str(refused):
                        raise
                    access = managed.begin(
                        workspace, "codex", os.urandom(16).hex(), model="auto", task_kind="research"
                    )
                marks["run_ready_ms"] = (time.perf_counter() - started) * 1000

                def emit(text, marks=marks, started=started):
                    if text.strip():
                        marks.setdefault("first_words_ms", (time.perf_counter() - started) * 1000)

                reply(access, prompt, cancelled, emit)
                marks["finished_ms"] = (time.perf_counter() - started) * 1000
            finally:
                closing = time.perf_counter()
                managed.close()
                marks["close_ms"] = (time.perf_counter() - closing) * 1000
            rows.append({**marks, "model": access.model})
        report["scenarios"][name] = {
            "model": rows[-1]["model"],
            **{f: summarize(rows, f) for f in ("run_ready_ms", "first_words_ms", "finished_ms")},
            "close_ms": summarize(rows, "close_ms"),
        }
    return report


def show(report):
    print(json.dumps(report["assumptions"] if "assumptions" in report else {}, indent=1))
    header = f"{'scenario':15} {'progress':>9} {'run':>9} {'words':>9} {'done':>9}  extra"
    print(header)
    for name, row in report["scenarios"].items():

        def p50(field, row=row):
            value = row.get(field)
            return f"{value['p50']:>9}" if value else f"{'-':>9}"

        extra = (
            f"db={row.get('supabase_calls')} peak={row.get('supabase_peak_parallel')} "
            f"models={row.get('model_purposes')} effort={row.get('efforts_requested')} "
            f"kind={row.get('task_kind')} conns={row.get('new_connections')}"
            if report["mode"] == "simulated"
            else f"model={row.get('model')} close={row.get('close_ms')}"
        )
        print(
            f"{name:15} {p50('first_progress_ms')} {p50('run_ready_ms')} "
            f"{p50('first_words_ms')} {p50('finished_ms')}  {extra}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--app-session", action="store_true")
    parser.add_argument("--workspace", default="")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", default="")
    # Defaults: measured from a home connection on 2026-12-14 (see docs/agent-latency.md),
    # except the model numbers, which are fixed placeholders kept equal before and after.
    parser.add_argument("--supabase-ms", type=float, default=48)
    parser.add_argument("--server-ms", type=float, default=162)
    parser.add_argument("--connect-ms", type=float, default=165)
    parser.add_argument("--model-ms", type=float, default=800)
    parser.add_argument("--words", type=int, default=40)
    parser.add_argument("--word-ms", type=float, default=15)
    parser.add_argument("--channels", type=int, default=30)
    args = parser.parse_args()
    report = live(args) if args.live else simulated(args)
    show(report)
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
