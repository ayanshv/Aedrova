"""The agent starts oriented: stack, entry points and the project's own checks, from the files."""

import json
import subprocess

from aedrova.agents import project_map


def node_project(root):
    (root / "package.json").write_text(
        json.dumps(
            {
                "name": "shop",
                "scripts": {
                    "dev": "next dev",
                    "test": "vitest",
                    "lint": "eslint .",
                    "build": "next build",
                },
                "dependencies": {"next": "15.0.0", "react": "19.0.0"},
                "devDependencies": {"typescript": "5.6.0", "@supabase/supabase-js": "2"},
            }
        )
    )
    (root / "tsconfig.json").write_text("{}")
    (root / "package-lock.json").write_text("{}")
    (root / "app").mkdir()
    (root / "app" / "page.tsx").write_text("export default function Page() {}")
    (root / "node_modules" / "left-pad").mkdir(parents=True)
    (root / "node_modules" / "left-pad" / "index.js").write_text("")
    (root / ".env.example").write_text("SUPABASE_URL=\n")


def python_project(root):
    (root / "pyproject.toml").write_text(
        '[project]\nname = "tool"\ndependencies = ["fastapi"]\n'
        '[project.optional-dependencies]\ndev = ["pytest", "ruff", "mypy"]\n'
        "[tool.ruff]\nline-length = 100\n"
    )
    (root / "uv.lock").write_text("")
    package = root / "src" / "tool"
    package.mkdir(parents=True)
    (package / "__main__.py").write_text("print('hi')")
    (root / "tests").mkdir()
    (root / "tests" / "test_tool.py").write_text("def test(): pass")


def test_a_node_project_maps_its_framework_and_checks(tmp_path):
    node_project(tmp_path)
    data = project_map.scan(tmp_path)
    assert "TypeScript" in data["languages"]
    assert "Next.js" in data["frameworks"] and "React" in data["frameworks"]
    assert "Supabase" in data["frameworks"]
    assert data["package_managers"] == ["npm"]
    assert data["checks"]["test"] == ["npm test"]
    assert data["checks"]["lint"] == ["npm run lint"]
    assert data["checks"]["build"] == ["npm run build"]
    assert data["checks"]["typecheck"] == ["npx tsc --noEmit"]
    assert data["scripts"]["dev"] == "next dev"
    assert ".env.example" in data["config"]
    assert not any("node_modules" in path for path in data["entry_points"] + data["config"])


def test_a_python_project_maps_its_tools(tmp_path):
    python_project(tmp_path)
    data = project_map.scan(tmp_path)
    assert "Python" in data["languages"]
    assert "FastAPI" in data["frameworks"]
    assert data["package_managers"] == ["uv"]
    assert data["checks"]["test"] == ["uv run pytest"]
    assert data["checks"]["lint"] == ["uv run ruff check ."]
    assert data["checks"]["typecheck"] == ["uv run mypy ."]
    assert "src/tool/__main__.py" in data["entry_points"]
    assert "tests" in data["folders"]


def test_an_empty_folder_says_no_stack_was_recognised(tmp_path):
    data = project_map.scan(tmp_path)
    assert data["languages"] == [] and data["checks"] == {}
    assert "No familiar stack" in project_map.summary(data)


def test_the_walk_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(project_map, "MAX_ENTRIES", 50)
    for index in range(200):
        (tmp_path / f"file{index}.py").write_text("")
    data = project_map.scan(tmp_path)
    assert data["truncated"] is True


def test_the_summary_is_short_and_says_the_source_wins(tmp_path):
    node_project(tmp_path)
    text = project_map.summary(project_map.scan(tmp_path))
    assert len(text) <= 4000
    assert "npm run build" in text
    assert "source code" in text.lower()


def test_the_map_is_cached_by_the_git_tree_and_refreshed_on_change(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    node_project(root)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    cache = tmp_path / "cache"
    first = project_map.cached(root, cache)
    assert len(list(cache.iterdir())) == 1
    assert project_map.cached(root, cache) == first
    (root / "Cargo.toml").write_text('[package]\nname = "x"\n')
    assert "Rust" in project_map.cached(root, cache)["languages"]


def test_makefile_targets_count_as_the_projects_checks(tmp_path):
    (tmp_path / "app.py").write_text("print(1)")
    (tmp_path / "Makefile").write_text("test:\n\tpython3 -m unittest\nlint:\n\truff check .\n")
    data = project_map.scan(tmp_path)
    assert data["checks"]["test"] == ["make test"]
    assert data["checks"]["lint"] == ["make lint"]


def test_odd_but_valid_manifests_never_break_the_map(tmp_path):
    (tmp_path / "package.json").write_text('{"dependencies": ["react"], "scripts": []}')
    (tmp_path / "pyproject.toml").write_text("[tool.release]\nday = 2026-12-03\n")
    data = project_map.scan(tmp_path)
    assert "Python" in data["languages"]
