"""The one app process the agent started, its output, its ports and its windows."""

import collections
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from aedrova.runner import policy

NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW; these are used on Windows only
NEW_GROUP = 0x00000200  # CREATE_NEW_PROCESS_GROUP


def windows_processes():
    """(pid, parent pid) for every process, from the Windows process snapshot."""
    return [(pid, parent) for pid, parent, _name in windows_process_table()]


def windows_process_table():
    """(pid, parent pid, program name) for every process, from the Windows process snapshot."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD),
            ("usage", wintypes.DWORD),
            ("pid", wintypes.DWORD),
            ("heap", ctypes.c_size_t),
            ("module", wintypes.DWORD),
            ("threads", wintypes.DWORD),
            ("parent", wintypes.DWORD),
            ("priority", ctypes.c_long),
            ("flags", wintypes.DWORD),
            ("name", ctypes.c_wchar * 260),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return []
    pairs, entry = [], Entry()
    entry.size = ctypes.sizeof(Entry)
    try:
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            pairs.append((int(entry.pid), int(entry.parent), entry.name))
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    return pairs


def process_pairs():
    """(pid, parent pid) for every process, from `ps` (macOS and Linux)."""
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
        return []
    pairs = []
    for line in listing.splitlines():
        parts = line.split()
        if len(parts) == 2 and all(part.isdigit() for part in parts):
            pairs.append((int(parts[0]), int(parts[1])))
    return pairs


def process_tree(root_pid):
    """The process and every descendant."""
    if sys.platform == "win32":
        try:
            pairs = windows_processes()
        except OSError:
            pairs = []
    else:
        pairs = process_pairs()
    children = collections.defaultdict(list)
    for pid, parent in pairs:
        if pid != parent:
            children[parent].append(pid)
    found, queue = {root_pid}, [root_pid]
    while queue:
        for child in children.get(queue.pop(), ()):
            if child not in found:
                found.add(child)
                queue.append(child)
    return found


def windows_listening_ports(pids):
    """Ports from `netstat -ano`, which names the owning process of every socket."""
    try:
        listing = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=NO_WINDOW,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    ports = set()
    for line in listing.splitlines():
        parts = line.split()
        if len(parts) == 5 and parts[0] == "TCP" and parts[3] == "LISTENING":
            match = re.search(r":(\d+)$", parts[1])
            if match and parts[4].isdigit() and int(parts[4]) in pids:
                ports.add(int(match.group(1)))
    return sorted(ports)


def listening_ports(pids):
    """TCP ports on this computer that the given processes are listening on."""
    if sys.platform == "win32":
        return windows_listening_ports(pids)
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
        self.job = None  # Windows: holds the app and its children, so Stop ends them all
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
        # A fresh buffer, so a previous run's reader cannot write into this run's log.
        self.lines = collections.deque(maxlen=policy.MAX_LOG_LINES)
        self.command = command
        if sys.platform == "win32":
            self.process = self.start_windows(args, private_paths)
        else:
            profile = policy.sandbox_profile(self.project, self.home, private_paths)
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
        threading.Thread(
            target=self.read_output, args=(self.process.stdout, self.lines), daemon=True
        ).start()

    def start_windows(self, args, private_paths=()):
        """Start the app in Codex's elevated Windows sandbox, inside a job Aedrova owns."""
        from aedrova.agents import windows_sandbox

        codex = policy.windows_runtime()
        if codex is None:
            raise policy.Refusal(policy.unavailable_reason())
        scratch = windows_sandbox.app_scratch_folder(self.project)
        scratch.mkdir(parents=True, exist_ok=True)
        env = policy.windows_environment(
            os.environ, scratch=scratch, codex_home=windows_sandbox.state_folder()
        )
        # The app's own program (Node.js, Python) must be readable inside the sandbox.
        program = shutil.which(args[0], path=env.get("PATH"))
        readable = [Path(program).resolve().parent] if program else []
        process = subprocess.Popen(
            policy.windows_command(
                codex,
                self.project,
                args,
                scratch,
                readable,
                home=self.home,
                private_paths=private_paths,
            ),
            cwd=self.project,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=NO_WINDOW | NEW_GROUP,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        try:
            self.job = WindowsJob(process)
        except OSError:
            self.job = None  # taskkill still ends the tree on Stop
        return process

    @staticmethod
    def read_output(stream, lines):
        """Keep the last output lines, read in bounded chunks so one huge line cannot stall."""
        try:
            with stream:
                while chunk := stream.readline(4096):
                    lines.append(chunk.rstrip()[:400])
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
        if sys.platform == "win32":
            self.stop_windows(process)
        elif process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except OSError:
                    pass
        self.process = None

    def stop_windows(self, process):
        """End the sandbox and everything under it: taskkill for the tree, then the job."""
        if process.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=10,
                    creationflags=NO_WINDOW,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
        if self.job is not None:
            self.job.close()  # the job kills whatever is left when its handle closes
            self.job = None
        try:
            process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def exit_code(self):
        return None if self.process is None else self.process.poll()

    def logs(self, count=60):
        return "\n".join(list(self.lines)[-count:])


def platform_ok():
    return sys.platform in {"darwin", "win32"}


def WindowsJob(process):  # noqa: N802 - stands in for the class, imported only on Windows
    from aedrova.agents.windows_job import WindowsJob as Job

    return Job(process)
