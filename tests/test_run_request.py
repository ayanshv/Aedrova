"""'Open forma': recognising it, and working out how to start the person's project."""

import json

import pytest

from aedrova.agents import run_request as rr

ALL = {"python3": "Python 3.9.6", "node": "v22.0.0", "npm": "10.0.0", "bun": None, "pnpm": None}


@pytest.fixture(autouse=True)
def on_a_mac(monkeypatch):
    """The wording and commands below are the Mac's; Windows has its own tests at the end."""
    monkeypatch.setattr(rr, "on_windows", lambda: False)


def project(tmp_path, files):
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content))
    return tmp_path


def test_a_node_project_runs_its_dev_script(tmp_path):
    folder = project(
        tmp_path,
        {
            "package.json": {"name": "forma", "scripts": {"dev": "vite", "build": "x"}},
            "node_modules/x": "",
        },
    )
    plan = rr.plan_run(folder, ALL, port=5555)
    assert plan.command == "npm run dev"
    assert plan.name == "forma" and plan.problem is None


def test_bun_is_used_when_it_is_all_there_is(tmp_path):
    folder = project(
        tmp_path,
        {"package.json": {"scripts": {"start": "serve"}}, "node_modules/x": ""},
    )
    plan = rr.plan_run(folder, {**ALL, "node": None, "npm": None, "bun": "1.4.0"}, port=1)
    assert plan.command == "bun run start"


def test_a_node_project_with_no_node_says_what_to_install(tmp_path):
    folder = project(tmp_path, {"package.json": {"name": "forma", "scripts": {"dev": "vite"}}})
    plan = rr.plan_run(folder, {**ALL, "node": None, "npm": None}, port=1)
    assert plan.command is None
    assert "Node.js" in plan.problem and "isn't installed" in plan.problem
    assert "forma" in plan.problem


def test_a_node_project_without_its_packages_says_the_exact_command(tmp_path):
    folder = project(tmp_path, {"package.json": {"name": "forma", "scripts": {"dev": "vite"}}})
    plan = rr.plan_run(folder, ALL, port=1)
    assert plan.command is None
    assert "npm install" in plan.problem and str(folder) in plan.problem


def test_a_project_with_no_dev_or_start_script_is_explained(tmp_path):
    folder = project(tmp_path, {"package.json": {"scripts": {"build": "x"}}, "node_modules/x": ""})
    assert "dev or start script" in rr.plan_run(folder, ALL, port=1).problem


def test_a_plain_web_page_is_served_with_python_on_the_chosen_port(tmp_path):
    folder = project(tmp_path, {"index.html": "<h1>hi</h1>"})
    plan = rr.plan_run(folder, ALL, port=4321)
    assert plan.command == "python3 -m http.server 4321 --bind 127.0.0.1"
    assert plan.port == 4321


def test_a_streamlit_app_runs_headless_on_the_chosen_port(tmp_path):
    folder = project(
        tmp_path, {"app.py": "import streamlit as st\n", "requirements.txt": "streamlit\n"}
    )
    plan = rr.plan_run(folder, ALL, port=8600, importable=lambda module: module == "streamlit")
    assert plan.command.startswith("python3 -m streamlit run app.py")
    assert "--server.port 8600" in plan.command and "--server.headless true" in plan.command


def test_a_streamlit_app_without_streamlit_installed_says_how_to_get_it(tmp_path):
    folder = project(
        tmp_path, {"app.py": "import streamlit as st\n", "requirements.txt": "streamlit\n"}
    )
    plan = rr.plan_run(folder, ALL, port=1, importable=lambda module: False)
    assert plan.command is None and "pip install" in plan.problem


def test_a_project_it_cannot_read_is_said_plainly(tmp_path):
    folder = project(tmp_path, {"notes.txt": "x"})
    plan = rr.plan_run(folder, ALL, port=1)
    assert plan.command is None and "couldn't tell how to start" in plan.problem
    assert rr.plan_run(tmp_path / "missing", ALL, port=1).problem


def test_a_broken_package_file_does_not_crash_it(tmp_path):
    folder = project(tmp_path, {"package.json": "{not json"})
    assert rr.plan_run(folder, ALL, port=1).problem


def test_the_name_comes_from_the_package_or_the_folder(tmp_path):
    named = project(tmp_path / "a", {"package.json": {"name": "forma"}})
    assert rr.project_name(named) == "forma"
    assert (
        rr.project_name(tmp_path / "empty-folder-connected-premium-2")
        == "empty folder connected premium 2"
    )


def test_a_free_port_is_a_real_unused_port():
    port = rr.free_port()
    assert 1024 < port < 65536


def test_an_empty_project_folder_says_the_build_was_not_applied_yet(tmp_path):
    folder = tmp_path / "empty-folder-connected-premium-2"
    folder.mkdir()
    plan = rr.plan_run(folder, ALL, port=1)
    assert plan.command is None
    assert "empty" in plan.problem
    assert "Apply to project" in plan.problem
    assert "run npm start" not in plan.problem  # it is not a question about commands


def test_a_folder_with_only_hidden_files_counts_as_empty(tmp_path):
    (tmp_path / ".DS_Store").write_text("x")
    assert "empty" in rr.plan_run(tmp_path, ALL, port=1).problem


# -- Windows -------------------------------------------------------------------------------

WINDOWS = {"python": "Python 3.12.0", "node": "v22.0.0", "npm": "10.0.0"}


@pytest.fixture
def on_windows(monkeypatch):
    monkeypatch.setattr(rr, "on_windows", lambda: True)


def test_on_windows_a_web_page_is_served_with_python_exe(tmp_path, on_windows):
    folder = project(tmp_path, {"index.html": "<h1>hi</h1>"})
    plan = rr.plan_run(folder, WINDOWS, port=4321)
    assert plan.command == "python -m http.server 4321 --bind 127.0.0.1"


def test_on_windows_a_streamlit_app_runs_with_python_exe(tmp_path, on_windows):
    folder = project(
        tmp_path, {"app.py": "import streamlit as st\n", "requirements.txt": "streamlit\n"}
    )
    plan = rr.plan_run(folder, WINDOWS, port=8501, importable=lambda _: True)
    assert plan.command.startswith("python -m streamlit run app.py")


def test_on_windows_missing_tools_are_explained_for_a_pc(tmp_path, on_windows):
    folder = project(tmp_path, {"package.json": {"name": "forma", "scripts": {"dev": "vite"}}})
    problem = rr.plan_run(folder, {"node": None, "npm": None}, port=1).problem
    assert "this PC" in problem and "nodejs.org" in problem
    assert "Mac" not in problem and "brew" not in problem
    problem = rr.plan_run(folder, WINDOWS, port=1).problem
    assert "PowerShell" in problem and "npm install" in problem and str(folder) in problem
    assert "Terminal" not in problem and "&&" not in problem
    page = project(tmp_path / "page", {"index.html": "<h1>hi</h1>"})
    assert "Python" in rr.plan_run(page, {"python": None}, port=1).problem
