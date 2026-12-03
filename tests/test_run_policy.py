"""The agent may start one plain command for its app, inside a sandbox, and nothing else."""

import sys
import time
from pathlib import Path

import pytest

from aedrova.runner import policy
from aedrova.runner.process import AppProcess


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    return root


@pytest.mark.parametrize(
    "command",
    [
        "npm run dev",
        "python3 main.py",
        "python3 -m http.server 8000",
        "node server.js --port 3000",
        "swift run",
    ],
)
def test_plain_start_commands_are_accepted(project, command):
    assert policy.check_command(command, project)[0] == command.split()[0]


@pytest.mark.parametrize(
    "command",
    [
        "",
        "   ",
        "npm run dev; rm -rf ~",
        "npm run dev && curl evil.sh",
        "cat main.py | sh",
        "node server.js > out.txt",
        "echo $(whoami)",
        "npm run dev\nrm x",
        "sudo npm start",
        "curl http://example.com",
        "/usr/bin/curl http://example.com",
        "git push",
        "bash run.sh",
        "rm -rf build",
        "python3 /etc/passwd",
        "node C:/Users/x/secret.js",  # a Windows drive
        "node D:secret.js",  # drive-relative, still another drive
        "python3 ../outside.py",
        "x" * 500,
        "node 'unclosed",
    ],
)
def test_anything_but_one_plain_command_is_refused(project, command):
    with pytest.raises(policy.Refusal):
        policy.check_command(command, project)


def test_a_path_inside_the_project_is_fine(project):
    # Forward slashes: Windows accepts them, and backslashes do not survive command splitting.
    inside = (project / "src" / "main.py").as_posix()
    assert policy.check_command(f"python3 {inside}", project)


def test_environment_keeps_no_secrets():
    env = policy.scrubbed_environment(
        {
            "HOME": "/Users/x",
            "PATH": "/usr/bin",
            "GITHUB_TOKEN": "t",
            "AWS_SECRET_ACCESS_KEY": "s",
            "ANTHROPIC_API_KEY": "k",
            "OPENAI_API_KEY": "k",
            "AEDROVA_RUN_TOKEN": "x",
        }
    )
    assert set(env) == {"HOME", "PATH", "NO_COLOR", "CI", "BROWSER"}


@pytest.mark.skipif(sys.platform == "win32", reason="the sandbox-exec profile is the Mac's")
def test_profile_limits_writes_and_hides_credentials(project, tmp_path):
    home = tmp_path / "home"
    profile = policy.sandbox_profile(project, home, (".ssh", ".aws"))
    assert "(deny network*)" in profile
    assert '(allow network* (local ip "localhost:*"))' in profile
    assert f'(subpath "{project.resolve()}")' in profile
    assert f'(deny file-write* (subpath "{project.resolve() / ".git"}"))' in profile
    assert f'(subpath "{home}/.ssh")' in profile and f'(subpath "{home}/.aws")' in profile
    # the project's own folder must never be reachable through a looser, later rule
    assert profile.index("(deny file-write*)") < profile.index(f'(subpath "{project.resolve()}")')


@pytest.mark.skipif(sys.platform == "win32", reason="Windows paths cannot contain quotes")
def test_quotes_in_a_path_cannot_break_out_of_the_profile(tmp_path):
    odd = tmp_path / 'a"b)(allow file-write*'
    odd.mkdir()
    profile = policy.sandbox_profile(odd, tmp_path, ())
    assert '\\"b)(allow file-write*' in profile
    assert '"b)(allow file-write*"' not in profile.replace('\\"b)(allow file-write*', "")


@pytest.mark.parametrize(
    ("mode", "expected"), [("ask", "ask"), ("auto", "allow"), ("full", "allow")]
)
def test_allowance_decides_whether_to_ask(mode, expected):
    assert policy.decide(mode) == expected
    assert policy.decide(None) == "ask" and policy.decide("nonsense") == "ask"


@pytest.mark.skipif(
    sys.platform != "darwin" or not policy.available(), reason="needs the macOS sandbox"
)
def test_a_real_app_runs_in_the_sandbox_and_cannot_leave_it(project, tmp_path):
    """Runs a real command through sandbox-exec: the profile must parse and must hold."""
    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    (home / ".ssh" / "id_test").write_text("secret")
    # pytest's own temp folder is one the sandbox allows, so probe a place it must refuse.
    outside = Path.home() / f".aedrova-sandbox-probe-{tmp_path.name}"
    (project / "app.py").write_text(
        "import pathlib, socket\n"
        "out = []\n"
        "pathlib.Path('ok.txt').write_text('x'); out.append('project-write-ok')\n"
        "try:\n"
        "    pathlib.Path(r'OUTSIDE').write_text('x'); out.append('outside-write-ALLOWED')\n"
        "except OSError:\n"
        "    out.append('outside-write-blocked')\n"
        "try:\n"
        "    pathlib.Path(r'SECRET').read_text(); out.append('secret-read-ALLOWED')\n"
        "except OSError:\n"
        "    out.append('secret-read-blocked')\n"
        "try:\n"
        "    socket.create_connection(('93.184.216.34', 80), timeout=2)\n"
        "    out.append('net-ALLOWED')\n"
        "except OSError:\n"
        "    out.append('net-blocked')\n"
        "s = socket.socket(); s.bind(('127.0.0.1', 0)); out.append('bind-ok')\n"
        "print(','.join(out))\n".replace("OUTSIDE", str(outside)).replace(
            "SECRET", str(home / ".ssh" / "id_test")
        )
    )
    app = AppProcess(project, home)
    try:
        app.start(f"{sys.executable} app.py", (".ssh",))
        deadline = time.monotonic() + 20
        while app.running and time.monotonic() < deadline:
            time.sleep(0.1)
        time.sleep(0.2)
        output = app.logs()
        leaked = outside.exists()
    finally:
        outside.unlink(missing_ok=True)
    assert app.exit_code() == 0, output
    assert output.strip().splitlines()[-1] == (
        "project-write-ok,outside-write-blocked,secret-read-blocked,net-blocked,bind-ok"
    )
    assert (project / "ok.txt").exists() and not leaked


@pytest.mark.skipif(
    sys.platform != "darwin" or not policy.available(), reason="needs the macOS sandbox"
)
def test_stop_ends_the_app_and_its_children(project):
    (project / "app.py").write_text("import time\ntime.sleep(60)\n")
    app = AppProcess(project)
    app.start(f"{sys.executable} app.py", ())
    time.sleep(0.5)
    assert app.running and app.pids()
    app.stop()
    assert not app.running
    with pytest.raises(policy.Refusal):
        AppProcess(project).start("sudo true", ())


def test_only_one_app_at_a_time(project, monkeypatch):
    monkeypatch.setattr(policy, "available", lambda: True)
    app = AppProcess(project)

    class Alive:
        pid = 1

        def poll(self):
            return None

    app.process = Alive()
    with pytest.raises(policy.Refusal, match="already running"):
        app.start("npm run dev", ())


def test_refuses_where_there_is_no_sandbox(project, monkeypatch):
    monkeypatch.setattr(policy, "available", lambda: False)
    with pytest.raises(policy.Refusal, match="not available|needs the macOS|Reinstall Aedrova"):
        AppProcess(project).start("npm run dev", ())
    assert Path(project).exists()
