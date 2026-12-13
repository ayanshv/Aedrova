"""The agent should build with what is installed on this computer, not guess."""

import os
import stat

from aedrova.agents import toolchain


def fake_tool(folder, name, version, *, exit_code=0):
    path = folder / (name + ".cmd" if os.name == "nt" else name)
    body = (
        f"@echo off\n@echo {version}\n@exit /b {exit_code}\n"
        if os.name == "nt"
        else f"#!/bin/sh\necho '{version}'\nexit {exit_code}\n"
    )
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_installed_tools_are_found_with_their_versions(tmp_path):
    fake_tool(tmp_path, "node", "v22.4.0")
    found = toolchain.detect([tmp_path], tools=("node", "npm"))
    assert found["node"] == "v22.4.0"
    assert found["npm"] is None  # not installed


def test_a_tool_that_hangs_or_fails_is_still_reported_as_present(tmp_path):
    fake_tool(tmp_path, "node", "", exit_code=3)
    assert toolchain.detect([tmp_path], tools=("node",))["node"] == "installed"


def test_version_managers_are_searched(tmp_path, monkeypatch):
    nvm = tmp_path / ".nvm" / "versions" / "node" / "v20.1.0" / "bin"
    nvm.mkdir(parents=True)
    fake_tool(nvm, "node", "v20.1.0")
    monkeypatch.setattr(toolchain.Path, "home", classmethod(lambda cls: tmp_path))
    dirs = toolchain.search_dirs()
    assert nvm in dirs


def test_the_brief_names_what_is_missing_and_steers_away_from_it(tmp_path):
    fake_tool(tmp_path, "python3", "Python 3.9.6")
    brief = toolchain.brief(toolchain.detect([tmp_path], tools=("python3", "node", "npm")))
    assert "python3 Python 3.9.6" in brief
    assert "node" in brief and "npm" in brief and "not installed" in brief.lower()
    assert "html" in brief.lower()  # a plain page runs anywhere
    assert "cannot install" in brief.lower()


def test_when_everything_is_here_the_brief_says_so_without_warnings(tmp_path):
    fake_tool(tmp_path, "node", "v22.4.0")
    fake_tool(tmp_path, "npm", "10.0.0")
    brief = toolchain.brief(toolchain.detect([tmp_path], tools=("node", "npm")))
    assert "node v22.4.0" in brief and "not installed" not in brief.lower()


def test_the_real_detection_runs_quickly_and_returns_every_tool():
    found = toolchain.detect()
    assert set(found) == set(toolchain.TOOLS)
    assert all(value is None or isinstance(value, str) for value in found.values())


def test_on_windows_tools_are_found_by_their_exe_or_cmd_names(tmp_path):
    (tmp_path / "node.exe").write_text("")
    (tmp_path / "npm.cmd").write_text("")
    found = toolchain.detect([tmp_path], tools=("node", "npm", "git"), windows=True)
    assert found["node"] is not None and found["npm"] is not None
    assert found["git"] is None


def test_off_windows_an_exe_name_does_not_count(tmp_path):
    (tmp_path / "node.exe").write_text("")
    assert toolchain.detect([tmp_path], tools=("node",), windows=False)["node"] is None


def test_build_shell_discovers_managed_node_without_inheriting_path(tmp_path, monkeypatch):
    monkeypatch.setattr(toolchain.Path, "home", lambda: tmp_path)
    managed = tmp_path / ".nvm" / "versions" / "node" / "v22" / "bin"
    managed.mkdir(parents=True)
    monkeypatch.setenv("PATH", str(tmp_path))
    paths = toolchain.build_shell_path().split(os.pathsep)
    assert str(managed) in paths
    assert str(tmp_path) not in paths
    assert paths[0] == "/usr/bin"
