"""The one app process the agent started, its output, its ports and its windows."""

import collections
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from aedrova.runner import policy


def process_tree(root_pid):
    """The process and every descendant, found with `ps` (macOS and Linux)."""
    try:
        listing = subprocess.run(
            ["ps", "-axo", "pid=,ppid="],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {root_pid}
    children = collections.defaultdict(list)
    for line in listing.splitlines():
        parts = line.split()
        if len(parts) == 2 and all(part.isdigit() for part in parts):
            children[int(parts[1])].append(int(parts[0]))
    found, queue = {root_pid}, [root_pid]
    while queue:
        for child in children.get(queue.pop(), ()):
            if child not in found:
                found.add(child)
                queue.append(child)
    return found


def listening_ports(pids):
    """TCP ports on this computer that the given processes are listening on."""
    try:
        listing = subprocess.run(
            ["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpn"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    ports, owner = set(), None
    for line in listing.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            owner = int(line[1:])
        elif line.startswith("n") and owner in pids:
            match = re.search(r":(\d+)$", line)
            if match:
                ports.add(int(match.group(1)))
    return sorted(ports)


class AppProcess:
    """Starts one command in the sandbox and keeps the last lines of its output."""

    def __init__(self, project, home=None):
        self.project = Path(project).resolve()
        self.home = Path(home or Path.home())
        self.process = None
        self.command = ""
        self.lines = collections.deque(maxlen=policy.MAX_LOG_LINES)
        self.started = 0.0

    @property
    def running(self):
        return self.process is not None and self.process.poll() is None

    def start(self, command, private_paths):
        if not policy.available():
            raise policy.Refusal(policy.unavailable_reason())
        args = policy.check_command(command, self.project)
        if self.running:
            raise policy.Refusal("An app is already running. Stop it before starting another.")
        profile = policy.sandbox_profile(self.project, self.home, private_paths)
        self.lines.clear()
        self.command = command
        self.process = subprocess.Popen(
            [policy.SANDBOX, "-p", profile, *args],
            cwd=self.project,
            env=policy.scrubbed_environment(os.environ),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # one process group, so Stop ends it and its children
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.started = time.monotonic()
        threading.Thread(target=self.read_output, daemon=True).start()

    def read_output(self):
        try:
            for line in self.process.stdout:
                self.lines.append(line.rstrip()[:400])
        except (OSError, ValueError):
            pass

    def pids(self):
        return process_tree(self.process.pid) if self.process else set()

    def ports(self):
        return listening_ports(self.pids()) if self.running else []

    def stop(self):
        process = self.process
        if process is None:
            return
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except OSError:
                    pass
        self.process = None

    def exit_code(self):
        return None if self.process is None else self.process.poll()

    def logs(self, count=60):
        return "\n".join(list(self.lines)[-count:])


def platform_ok():
    return sys.platform == "darwin"
