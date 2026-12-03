"""The agent should build with what is installed on this computer, not guess."""

import stat

from aedrova.agents import toolchain


def fake_tool(folder, name, version):
    path = folder / name
    path.write_text(f"#!/bin/sh\necho '{version}'\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_installed_tools_are_found_with_their_versions(tmp_path):
    fake_tool(tmp_path, "node", "v22.4.0")
    found = toolchain.detect([tmp_path], tools=("node", "npm"))
    assert found["node"] == "v22.4.0"
    assert found["npm"] is None  # not installed


def test_a_tool_that_hangs_or_fails_is_still_reported_as_present(tmp_path):
    path = tmp_path / "node"
    path.write_text("#!/bin/sh\nexit 3\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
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
