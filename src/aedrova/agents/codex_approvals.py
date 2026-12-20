"""Private stdio approval transport; never grants session-wide escalation."""

import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def session_home(runner):
    """The Codex home for this run: kept on disk for a durable session, otherwise temporary."""
    from aedrova.agents.runtime import codex_home

    if runner.session_home is None:
        with codex_home("aedrova-approval-runtime-") as home:
            yield home
        return
    home = Path(runner.session_home)
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    if sys.platform != "win32":
        home.chmod(0o700)
    try:
        yield str(home)
    finally:
        # The sign-in copy is made fresh for every attempt and never left behind on disk.
        (home / "auth.json").unlink(missing_ok=True)
        if sys.platform == "win32":
            from aedrova.agents import windows_sandbox

            windows_sandbox.discard_run_state(home, keep_sessions=True)


def run(runner, project, prompt, *, plan, command, env):
    from aedrova.agents.runtime import (
        NO_WINDOW,
        BuildCancelled,
        pipe_events,
        stop_process,
    )

    configs = []
    for index, arg in enumerate(command[:-1]):
        if arg == "-c" and not command[index + 1].startswith("approval_policy="):
            configs.extend(["-c", command[index + 1]])
    with session_home(runner) as home:
        if not runner.managed:
            source = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "auth.json"
            if source.is_file():
                destination = Path(home) / "auth.json"
                shutil.copyfile(source, destination)
                destination.chmod(0o600)
        clean = {**env, "CODEX_HOME": home}
        process = subprocess.Popen(
            [command[0], "app-server", *configs, "--listen", "stdio://"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=clean,
            start_new_session=True,
            creationflags=NO_WINDOW,
            **(
                {"pass_fds": (runner.lease_fd,)}
                if runner.lease_fd is not None and sys.platform != "win32"
                else {}
            ),
        )
        runner.process = process
        started = time.monotonic()
        last = started
        pending, diagnostics = b"", b""
        thread, turn, final = None, None, ""
        from aedrova.agents.live_items import LiveItems

        live = LiveItems(getattr(runner, "live_item", None))
        item_details = {}
        tools = set()
        next_id = 3
        requests = {1: "initialize"}
        job = None

        def send(value):
            process.stdin.write(json.dumps(value).encode() + b"\n")
            process.stdin.flush()

        try:
            if sys.platform == "win32":
                from aedrova.agents.windows_job import WindowsJob

                job = WindowsJob(process)
                runner.job = job
            send(
                {
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "clientInfo": {"name": "aedrova", "version": "1.0.0"},
                    },
                }
            )
            events = pipe_events(process)
            try:
                for stream, data in events:
                    if runner.cancelled.is_set():
                        raise BuildCancelled()
                    if time.monotonic() - started > runner.timeout:
                        raise TimeoutError("Build exceeded its configured time limit.")
                    if time.monotonic() - last > runner.idle_timeout:
                        raise TimeoutError(runner.idle_message())
                    if stream is None:
                        continue
                    last = time.monotonic()
                    if stream is process.stderr:
                        diagnostics = (diagnostics + data)[-16384:]
                        continue
                    pending += data
                    if len(pending) > 2 * 1024 * 1024:
                        raise ValueError("Provider event exceeded its size limit.")
                    lines = pending.split(b"\n")
                    pending = lines.pop()
                    for line in lines:
                        if runner.cancelled.is_set():
                            raise BuildCancelled()
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if not isinstance(event, dict):
                            continue
                        if "method" not in event:
                            phase = requests.pop(event.get("id"), None)
                            if event.get("error"):
                                raise runner.failure(str(event["error"]))
                            if phase == "initialize":
                                send({"method": "initialized", "params": {}})
                                requests[2] = "thread"
                                resume = runner.resume_thread
                                send(
                                    {
                                        "id": 2,
                                        "method": "thread/resume" if resume else "thread/start",
                                        "params": {
                                            **({"threadId": resume} if resume else {}),
                                            "cwd": str(project),
                                            # A durable session is kept on disk for resuming.
                                            **(
                                                {}
                                                if resume
                                                else {"ephemeral": runner.session_home is None}
                                            ),
                                            # Every mode asks Aedrova, which answers from the
                                            # access chosen right now. Full Access answers yes
                                            # itself, and a change mid-build applies at once.
                                            "approvalPolicy": "untrusted",
                                            "approvalsReviewer": "user",
                                            # Added to Codex's own agent prompt. Replacing
                                            # it (baseInstructions) made builds announce a
                                            # plan and stop without running anything.
                                            "developerInstructions": (
                                                "You are Aedrova. "
                                                "Follow the supplied build instructions. "
                                                "Do not access secrets, publish "
                                                "or change permissions."
                                            ),
                                        },
                                    }
                                )
                            elif phase == "thread":
                                thread = event["result"]["thread"]["id"]
                                runner.started_thread(thread)
                                requests[next_id] = "turn"
                                send(
                                    {
                                        "id": next_id,
                                        "method": "turn/start",
                                        "params": {
                                            "threadId": thread,
                                            "input": [{"type": "text", "text": prompt}],
                                        },
                                    }
                                )
                                next_id += 1
                            elif phase == "turn":
                                turn = event["result"]["turn"]["id"]
                            continue
                        method, params = event["method"], event.get("params") or {}
                        if "id" in event:
                            same_scope = (
                                bool(thread and turn)
                                and params.get("threadId") == thread
                                and params.get("turnId") == turn
                            )
                            allowed = False
                            if same_scope and method in {
                                "item/commandExecution/requestApproval",
                                "item/fileChange/requestApproval",
                            }:
                                details = item_details.get(params.get("itemId"), {})
                                if method == "item/fileChange/requestApproval":
                                    paths = [
                                        row.get("path", "") for row in details.get("changes", [])
                                    ]
                                    root = Path(project).resolve()
                                    grant = Path(params.get("grantRoot") or root).resolve()
                                    from aedrova.agents.permissions import automatic

                                    valid = grant.is_relative_to(root) and automatic(
                                        "Edit", {"paths": paths}, root
                                    )
                                    if valid and not plan:
                                        allowed = runner.approve(
                                            "Edit",
                                            {"paths": paths, "changes": details.get("changes", [])},
                                        )
                                elif (
                                    not params.get("networkApprovalContext")
                                    and params.get("kind", "command") == "command"
                                ):
                                    from aedrova.agents.runtime import network_command

                                    action = params.get("command") or details.get("command") or ""
                                    if action and not network_command(action):
                                        allowed = runner.approve(
                                            "Bash",
                                            {
                                                "command": action,
                                                "cwd": params.get("cwd"),
                                                "reason": params.get("reason"),
                                            },
                                        )
                            if runner.cancelled.is_set():
                                raise BuildCancelled()
                            if method == "item/permissions/requestApproval":
                                result = {"permissions": {}, "scope": "turn"}
                            elif method in {
                                "item/commandExecution/requestApproval",
                                "item/fileChange/requestApproval",
                            }:
                                result = {"decision": "accept" if allowed else "decline"}
                            else:
                                send(
                                    {
                                        "id": event["id"],
                                        "error": {
                                            "code": -32601,
                                            "message": "Unsupported Aedrova action",
                                        },
                                    }
                                )
                                continue
                            send({"id": event["id"], "result": result})
                            # Waiting for the person to answer is not the agent being idle.
                            last = time.monotonic()
                            continue
                        if params.get("threadId") not in {None, thread}:
                            continue
                        if method.startswith("item/"):
                            if (
                                not turn
                                or params.get("turnId") != turn
                                or params.get("threadId") != thread
                            ):
                                continue
                            if not live.accept(method, params):
                                continue
                        if method == "turn/started":
                            turn = params.get("turn", {}).get("id", turn)
                        if method in {"item/started", "item/completed"}:
                            item = params.get("item") or {}
                            identity = item.get("id")
                            item_details[identity] = item
                            kind = item.get("type")
                            if kind in {
                                "commandExecution",
                                "fileChange",
                                "mcpToolCall",
                                "webSearch",
                            }:
                                tools.add(identity)
                                if runner.managed and len(tools) > runner.managed.limits.get(
                                    "tool_calls", 200
                                ):
                                    raise RuntimeError("This workflow reached its tool limit.")
                            if method == "item/started" and kind in {"mcpToolCall", "webSearch"}:
                                from aedrova.agents import tool_calls

                                runner.emit(
                                    tool_calls.event(
                                        item.get("server") or "search", item.get("tool") or ""
                                    )
                                )
                            if method == "item/started" and kind == "commandExecution":
                                runner.emit("Running: " + item.get("command", ""))
                            if method == "item/completed":
                                if kind == "agentMessage":
                                    final = item.get("text", "")
                                    runner.say(final)
                                elif kind == "commandExecution":
                                    # Silent and declined commands report null output.
                                    output = item.get("aggregatedOutput") or ""
                                    runner.observe_command(
                                        item.get("command", ""),
                                        output,
                                        item.get("exitCode"),
                                    )
                                    if identity in live.hidden or "workspace-context.jsonl" in str(
                                        item.get("command")
                                    ):
                                        output = "Private output hidden"
                                    runner.emit(
                                        f"$ {item.get('command', '')}\n"
                                        f"{output[-20000:]}\n"
                                        f"Exit code: {item.get('exitCode')}"
                                    )
                                elif kind == "fileChange" and item.get("status") == "completed":
                                    runner.emit(
                                        "Files changed: " + json.dumps(item.get("changes", []))
                                    )
                        elif method == "thread/tokenUsage/updated":
                            usage = params.get("tokenUsage", {}).get("total", {})
                            runner.usage = {
                                "input_tokens": usage.get("inputTokens", 0),
                                "output_tokens": usage.get("outputTokens", 0),
                                "cached_input_tokens": usage.get("cachedInputTokens", 0),
                            }
                        elif method == "turn/completed":
                            completed = params.get("turn", {})
                            if (
                                completed.get("id") != turn
                                or completed.get("status") != "completed"
                                or not final
                            ):
                                raise runner.failure(
                                    str(completed.get("error") or "Incomplete run")
                                )
                            return final
            finally:
                events.close()
            raise runner.failure(diagnostics.decode(errors="replace"))
        finally:
            if job:
                job.close()
            stop_process(process, force=True)
            process.wait(timeout=5)
            process.stdin.close()
            process.stdout.close()
            process.stderr.close()
            runner.process = runner.job = None
