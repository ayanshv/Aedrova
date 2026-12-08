"""Running the agent's app on Windows: Codex's elevated sandbox, Windows process and window APIs.

These run on any computer with the platform simulated. The real sandbox check is at the end
and only runs on Windows with the coding runtime installed.
"""

import io
import json
import os
import struct
import sys
import time
import zlib
from pathlib import Path

import pytest

from aedrova.runner import capture, policy, process


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    return root


@pytest.fixture
def on_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")


def runtime_found(monkeypatch, path="C:/Aedrova/codex.exe"):
    from aedrova.agents import runtime

    monkeypatch.setattr(runtime, "executable", lambda name: path)


def runtime_missing(monkeypatch):
    from aedrova.agents import runtime

    def missing(name):
        raise ValueError("The bundled coding runtime is missing. Reinstall Aedrova.")

    monkeypatch.setattr(runtime, "executable", missing)


# -- whether the sandbox exists ------------------------------------------------------------


def test_windows_runs_the_app_when_the_coding_runtime_is_there(on_windows, monkeypatch):
    runtime_found(monkeypatch)
    assert policy.available()


def test_windows_without_the_coding_runtime_refuses_and_says_why(on_windows, monkeypatch):
    runtime_missing(monkeypatch)
    assert not policy.available()
    assert "Reinstall Aedrova" in policy.unavailable_reason()


# -- the sandbox command -------------------------------------------------------------------


def filesystem(command):
    """The permission table the command gives Codex, as {path: access}."""
    setting = next(a for a in command if a.startswith("permissions.aedrova_run.filesystem="))
    table = setting.split("=", 1)[1]
    assert table[0] == "{" and table[-1] == "}"
    decoder, text, paths = json.JSONDecoder(), table[1:-1], {}
    while text:
        key, end = decoder.raw_decode(text)
        assert text[end] == "="
        value, after = decoder.raw_decode(text, end + 1)
        paths[key] = value
        text = text[after:].removeprefix(",")
    return paths


def test_the_app_runs_in_the_elevated_sandbox_with_writes_only_in_the_project(project, tmp_path):
    scratch = tmp_path / "scratch"
    tool = tmp_path / "nodejs"
    home = tmp_path / "home"
    command = policy.windows_command(
        "C:/Aedrova/codex.exe",
        project,
        ["npm", "run", "dev"],
        scratch,
        [tool],
        home=home,
        private_paths=(".ssh", "AppData/Roaming/gh", "*.pem"),
    )
    assert command[:2] == ["C:/Aedrova/codex.exe", "sandbox"]
    assert 'windows.sandbox="elevated"' in command
    assert command[command.index("-P") + 1] == "aedrova_run"
    assert "permissions.aedrova_run.network.enabled=false" in command
    assert command[command.index("-C") + 1] == str(project.resolve())
    assert command[command.index("--") + 1 :] == ["npm", "run", "dev"]
    paths = filesystem(command)
    # Codex's elevated Windows sandbox refuses to start without reading the whole disk.
    assert paths[":root"] == "read" and ":minimal" not in paths
    assert paths[str(home / ".ssh")] == "deny"
    assert paths[str(home / "AppData/Roaming/gh")] == "deny"
    assert str(home / "*.pem") not in paths
    assert paths[str(project.resolve())] == "write"
    assert paths[str(project.resolve() / ".git")] == "read"
    assert paths[str(scratch.resolve())] == "write"
    assert paths[str(tool.resolve())] == "read"
    assert paths[str(project.resolve() / "**/.env*")] == "deny"
    writable = {path for path, access in paths.items() if access == "write"}
    assert writable == {str(project.resolve()), str(scratch.resolve())}


def test_odd_characters_in_a_path_stay_inside_the_permission_table(tmp_path):
    odd = tmp_path / "a=b,c}d"  # characters that would end a TOML table entry
    odd.mkdir()
    command = policy.windows_command("codex", odd, ["node", "x.js"], tmp_path / "s", [])
    assert str(odd.resolve()) in filesystem(command)


def test_the_windows_environment_keeps_no_secrets(tmp_path):
    env = policy.windows_environment(
        {
            "SystemRoot": "C:\\Windows",
            "Path": "C:\\Windows\\System32",
            "PATHEXT": ".EXE;.CMD",
            "USERPROFILE": "C:\\Users\\x",
            "GITHUB_TOKEN": "t",
            "OPENAI_API_KEY": "k",
            "AEDROVA_RUN_TOKEN": "x",
        },
        scratch=tmp_path / "scratch",
        codex_home=tmp_path / "codex-home",
    )
    assert env["SYSTEMROOT"] == "C:\\Windows" and env["PATH"] == "C:\\Windows\\System32"
    assert env["TEMP"] == env["TMP"] == str(tmp_path / "scratch")
    assert env["CODEX_HOME"] == str(tmp_path / "codex-home")
    assert env["CI"] == "1" and env["BROWSER"] == "none"
    assert not {"GITHUB_TOKEN", "OPENAI_API_KEY", "AEDROVA_RUN_TOKEN", "USERPROFILE"} & set(env)


def test_starting_on_windows_goes_through_the_sandbox_and_a_job(
    project, on_windows, monkeypatch, tmp_path
):
    runtime_found(monkeypatch)
    started, jobs = [], []

    class Popen:
        pid = 4321
        stdout = io.StringIO("listening on 5173\n")

        def __init__(self, args, **kwargs):
            started.append((args, kwargs))

        def poll(self):
            return None

    class Job:
        def __init__(self, process):
            jobs.append(process)

        def close(self):
            jobs.append("closed")

    monkeypatch.setattr(process.subprocess, "Popen", Popen)
    monkeypatch.setattr(process, "WindowsJob", Job, raising=False)
    monkeypatch.setattr(process.shutil, "which", lambda name, path=None: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    app = process.AppProcess(project)
    app.start("npm run dev", (".ssh",))
    args, kwargs = started[0]
    assert args[:2] == ["C:/Aedrova/codex.exe", "sandbox"]
    assert args[args.index("--") + 1 :] == ["npm", "run", "dev"]
    assert kwargs["cwd"] == project.resolve()
    assert "start_new_session" not in kwargs
    assert kwargs["creationflags"]
    assert filesystem(args)[str(app.home / ".ssh")] == "deny"
    assert kwargs["env"]["CODEX_HOME"].startswith(str(tmp_path / "local"))
    # Temporary files go to Aedrova's own folder, never beside the person's project.
    assert kwargs["env"]["TEMP"].startswith(str(tmp_path / "local" / "Aedrova" / "app-runs"))
    assert sorted(p.name for p in project.parent.iterdir()) == ["app", "local"]
    assert len(jobs) == 1


def test_stopping_on_windows_closes_the_job_that_holds_the_app(project, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    closed, killed = [], []

    class Alive:
        pid = 10

        def poll(self):
            return None if not closed else 1

        def wait(self, timeout=None):
            return 1

    class Job:
        def close(self):
            closed.append(True)

    monkeypatch.setattr(
        process.subprocess, "run", lambda args, **kwargs: killed.append(args), raising=True
    )
    app = process.AppProcess(project)
    app.process, app.job = Alive(), Job()
    app.stop()
    assert closed == [True] and app.process is None and app.job is None
    assert killed and killed[0][:2] == ["taskkill", "/PID"] and "/T" in killed[0]


# -- processes and ports -------------------------------------------------------------------


def test_the_process_tree_on_windows_comes_from_the_process_snapshot(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        process, "windows_processes", lambda: [(1, 0), (10, 1), (11, 10), (12, 11), (99, 2)]
    )
    assert process.process_tree(10) == {10, 11, 12}


def test_listening_ports_on_windows_come_from_netstat(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    listing = (
        "\r\nActive Connections\r\n\r\n  Proto  Local Address          Foreign Address        "
        "State           PID\r\n"
        "  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       900\r\n"
        "  TCP    127.0.0.1:5173         0.0.0.0:0              LISTENING       11\r\n"
        "  TCP    [::1]:5173             [::]:0                 LISTENING       11\r\n"
        "  TCP    127.0.0.1:3000         127.0.0.1:50000        ESTABLISHED     12\r\n"
        "  TCP    0.0.0.0:8080           0.0.0.0:0              LISTENING       12\r\n"
    )
    calls = []

    class Done:
        stdout = listing

    def run(args, **kwargs):
        calls.append(args)
        return Done()

    monkeypatch.setattr(process.subprocess, "run", run)
    assert process.listening_ports({11, 12}) == [5173, 8080]
    assert calls[0][:2] == ["netstat", "-ano"]


# -- windows and pictures ------------------------------------------------------------------


def test_capture_needs_no_permission_on_windows(on_windows):
    assert capture.has_permission()


def test_windows_of_on_windows_keeps_the_apps_own_visible_windows_largest_first(
    on_windows, monkeypatch
):
    from aedrova.runner import win_capture

    listing = [
        {"id": 1, "pid": 50, "width": 400, "height": 300, "title": "small"},
        {"id": 2, "pid": 50, "width": 1200, "height": 800, "title": "main"},
        {"id": 4, "pid": 99, "width": 1500, "height": 900, "title": "other app"},
        {"id": 5, "pid": 50, "width": 20, "height": 20, "title": "tiny"},
    ]
    monkeypatch.setattr(win_capture, "top_level_windows", lambda: listing)
    assert [w["id"] for w in capture.windows_of({50})] == [2, 1]


def test_capture_on_windows_saves_the_window_as_a_png(on_windows, monkeypatch, tmp_path):
    from aedrova.runner import win_capture

    pixels = bytes([0, 0, 255, 255]) * 6  # 3x2 red, as Windows hands it back (BGRA)
    monkeypatch.setattr(win_capture, "window_pixels", lambda window: (3, 2, pixels))
    saved = capture.capture(7, tmp_path / "shot.png")
    data = saved.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (3, 2)


def test_the_png_encoder_writes_the_right_pixels():
    from aedrova.runner import win_capture

    png = win_capture.png(2, 1, bytes([255, 0, 0, 255, 0, 255, 0, 128]))
    chunks, offset = {}, 8
    while offset < len(png):
        length = struct.unpack(">I", png[offset : offset + 4])[0]
        kind = png[offset + 4 : offset + 8]
        chunks.setdefault(kind, b"")
        chunks[kind] += png[offset + 8 : offset + 8 + length]
        offset += 12 + length
    rows = zlib.decompress(chunks[b"IDAT"])
    assert rows == b"\x00" + bytes([0, 0, 255, 255, 0, 255, 0, 128])  # BGRA becomes RGBA


def test_a_blank_capture_is_an_error(on_windows, monkeypatch, tmp_path):
    from aedrova.runner import win_capture

    def fail(window):
        raise ValueError("The window could not be captured.")

    monkeypatch.setattr(win_capture, "window_pixels", fail)
    with pytest.raises(ValueError, match="could not be captured"):
        capture.capture(7, tmp_path / "shot.png")


# -- a real run, only on Windows with the runtime ------------------------------------------


def real_windows_sandbox():
    if sys.platform != "win32" or not os.environ.get("AEDROVA_REAL_WINDOWS_SANDBOX"):
        return False
    return policy.available()


@pytest.mark.skipif(not real_windows_sandbox(), reason="needs Windows and the coding runtime")
def test_a_real_app_runs_in_the_windows_sandbox_and_cannot_leave_it(project, tmp_path):
    outside = Path.home() / f".aedrova-sandbox-probe-{tmp_path.name}"
    private = f".aedrova-secret-probe-{tmp_path.name}"
    (Path.home() / private).mkdir()
    secret = Path.home() / private / "token"
    secret.write_text("secret")
    (project / ".env").write_text("KEY=secret")
    (project / "app.py").write_text(
        "import pathlib, socket\n"
        "out = []\n"
        "pathlib.Path('ok.txt').write_text('x'); out.append('project-write-ok')\n"
        "for name, path in (('secret', r'SECRET'), ('env', '.env')):\n"
        "    try:\n"
        "        pathlib.Path(path).read_text(); out.append(name + '-read-ALLOWED')\n"
        "    except OSError:\n"
        "        out.append(name + '-read-blocked')\n"
        "try:\n"
        "    pathlib.Path(r'OUTSIDE').write_text('x'); out.append('outside-write-ALLOWED')\n"
        "except OSError:\n"
        "    out.append('outside-write-blocked')\n"
        "try:\n"
        "    socket.create_connection(('93.184.216.34', 80), timeout=3)\n"
        "    out.append('net-ALLOWED')\n"
        "except OSError:\n"
        "    out.append('net-blocked')\n"
        "s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen()\n"
        "try:\n"
        "    socket.create_connection(s.getsockname(), timeout=3); out.append('localhost-ok')\n"
        "except OSError:\n"
        "    out.append('localhost-BLOCKED')\n"
        "print(','.join(out), flush=True)\n".replace("OUTSIDE", str(outside)).replace(
            "SECRET", str(secret)
        )
    )
    app = process.AppProcess(project)
    try:
        from aedrova.agents.runtime import PRIVATE_HOME_PATHS

        # The production list too: Codex must accept denials of folders that do not exist.
        app.start(f"{Path(sys.executable).name} app.py", (private, *PRIVATE_HOME_PATHS))
        deadline = time.monotonic() + 120  # the first run sets the sandbox up
        while app.running and time.monotonic() < deadline:
            time.sleep(0.2)
        time.sleep(0.5)
        output = app.logs()
        leaked = outside.exists()
    finally:
        app.stop()
        outside.unlink(missing_ok=True)
        secret.unlink(missing_ok=True)
        (Path.home() / private).rmdir()
    print(output)
    assert app.exit_code() is None  # stop() forgets the process; the output is the evidence
    assert output.strip().splitlines()[-1] == (
        "project-write-ok,secret-read-blocked,env-read-blocked,outside-write-blocked,"
        "net-blocked,localhost-ok"
    ), output
    assert (project / "ok.txt").exists() and not leaked


@pytest.mark.skipif(not real_windows_sandbox(), reason="needs Windows and the coding runtime")
def test_a_real_sandboxed_app_is_found_among_aedrovas_processes(project):
    """The app runs under codex.exe and Codex's command runner, inside Aedrova's job, so its
    ports can be found and Stop ends it (seen on a GitHub Windows runner, run 235)."""
    (project / "wait.py").write_text("import time\ntime.sleep(60)\n")
    app = process.AppProcess(project)
    try:
        app.start(f"{Path(sys.executable).name} wait.py", ())
        deadline, found = time.monotonic() + 60, set()
        names = {}
        while app.running and time.monotonic() < deadline:
            time.sleep(0.5)
            names = {pid: name for pid, _parent, name in process.windows_process_table()}
            found = {pid for pid in app.pids() if names.get(pid, "").lower() == "python.exe"}
            if found:
                break
        print("app processes", {pid: names.get(pid) for pid in app.pids()})
        assert found, app.logs()
    finally:
        app.stop()
    time.sleep(1)
    left = {pid for pid, _parent, name in process.windows_process_table() if pid in found}
    assert not left, "Stop left the app running"


@pytest.mark.skipif(not real_windows_sandbox(), reason="needs Windows and the coding runtime")
@pytest.mark.xfail(
    reason="On a GitHub Windows runner no window from the sandboxed app reaches the desktop "
    "Aedrova sees (run 235). Unverified on a real PC.",
    strict=False,
)
def test_a_real_sandboxed_window_is_found_and_captured(project, tmp_path):
    (project / "window.py").write_text(
        "import tkinter as tk\n"
        "root = tk.Tk(); root.title('Aedrova probe'); root.geometry('420x300+40+40')\n"
        "tk.Frame(root, bg='#d0021b', width=420, height=300).pack()\n"
        "root.after(60000, root.destroy); root.mainloop()\n"
    )
    app = process.AppProcess(project)
    try:
        app.start(f"{Path(sys.executable).name} window.py", ())
        deadline, windows, shown = time.monotonic() + 120, [], False
        started = time.monotonic()
        while app.running and not windows and time.monotonic() < deadline:
            time.sleep(0.5)
            windows = capture.windows_of(app.pids())
            if not windows and not shown and time.monotonic() - started > 10:
                shown = True
                show_where_the_app_is(app)
        print("pids", app.pids(), "windows", windows, "output", app.logs())
        assert windows, app.logs()
        time.sleep(1)
        shot = capture.capture(windows[0]["id"], tmp_path / "shot.png")
        data = shot.read_bytes()
        assert data.startswith(b"\x89PNG")
        print("captured", struct.unpack(">II", data[16:24]), len(data), "bytes")
    finally:
        app.stop()
    assert not app.running


def show_where_the_app_is(app):
    """Diagnostics for the CI log: the processes in Aedrova's job, python and codex processes
    with their parents, and every titled window."""
    import ctypes
    from ctypes import wintypes

    if app.job is not None and app.job.handle:

        class Pids(ctypes.Structure):
            _fields_ = [
                ("assigned", wintypes.DWORD),
                ("listed", wintypes.DWORD),
                ("ids", ctypes.c_size_t * 256),
            ]

        found = Pids()
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        ok = kernel.QueryInformationJobObject(
            wintypes.HANDLE(app.job.handle), 3, ctypes.byref(found), ctypes.sizeof(found), None
        )
        print("job", ok, found.assigned, list(found.ids[: found.listed]))
    table = process.windows_process_table()
    names = {pid: (parent, name) for pid, parent, name in table}
    for pid, parent, name in table:
        lowered = name.lower()
        if lowered.startswith(("python", "codex", "node", "cmd")) or "sandbox" in lowered:
            chain, step = [], parent
            while step in names and len(chain) < 6:
                chain.append(f"{step}:{names[step][1]}")
                step = names[step][0]
            print("process", pid, name, "parents", " <- ".join(chain))
    from aedrova.runner import win_capture

    for window in win_capture.top_level_windows():
        if window["title"]:
            print("window", window)
