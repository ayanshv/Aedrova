"""A quick, deterministic map of a project: stack, entry points and its own checks.

It is read from the files, never guessed by a model, and cached by the Git tree so it is
rebuilt only when the project changes. It orients the agent; the source code stays the truth.
"""

import hashlib
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

MAX_ENTRIES = 5000
CACHE_LIMIT = 200  # saved maps across all projects; the oldest go first
SKIP = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "target",
    "vendor",
    ".turbo",
    "coverage",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "Pods",
    "DerivedData",
    ".gradle",
    ".idea",
    ".vscode",
}
EXTENSIONS = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".rs": "Rust",
    ".go": "Go",
    ".rb": "Ruby",
    ".java": "Java",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".cs": "C#",
    ".php": "PHP",
    ".dart": "Dart",
    ".c": "C",
    ".cpp": "C++",
    ".sql": "SQL",
    ".vue": "Vue",
    ".svelte": "Svelte",
}
MANIFEST_LANGUAGES = {
    "Cargo.toml": "Rust",
    "go.mod": "Go",
    "Gemfile": "Ruby",
    "pyproject.toml": "Python",
    "requirements.txt": "Python",
    "package.json": "JavaScript",
    "Package.swift": "Swift",
    "pubspec.yaml": "Dart",
    "composer.json": "PHP",
    "pom.xml": "Java",
    "build.gradle": "Java",
}
NODE_FRAMEWORKS = {
    "next": "Next.js",
    "react": "React",
    "vue": "Vue",
    "nuxt": "Nuxt",
    "svelte": "Svelte",
    "@sveltejs/kit": "SvelteKit",
    "astro": "Astro",
    "express": "Express",
    "fastify": "Fastify",
    "@nestjs/core": "NestJS",
    "vite": "Vite",
    "electron": "Electron",
    "react-native": "React Native",
    "expo": "Expo",
    "tailwindcss": "Tailwind CSS",
    "prisma": "Prisma",
    "drizzle-orm": "Drizzle",
    "@supabase/supabase-js": "Supabase",
    "firebase": "Firebase",
    "stripe": "Stripe",
}
PYTHON_FRAMEWORKS = {
    "django": "Django",
    "flask": "Flask",
    "fastapi": "FastAPI",
    "pyside6": "PySide6",
    "pyqt6": "PyQt6",
    "sqlalchemy": "SQLAlchemy",
    "supabase": "Supabase",
    "streamlit": "Streamlit",
    "pydantic": "Pydantic",
}
CONFIG_NAMES = {
    ".env.example",
    ".env.sample",
    ".env.template",
    "docker-compose.yml",
    "docker-compose.yaml",
    "Dockerfile",
    "Makefile",
    "justfile",
    "vercel.json",
    "netlify.toml",
    "render.yaml",
    "fly.toml",
    "supabase/config.toml",
    "tsconfig.json",
    "vite.config.ts",
    "next.config.js",
    "next.config.mjs",
    "next.config.ts",
    "tailwind.config.js",
    "tailwind.config.ts",
    "playwright.config.ts",
    "vitest.config.ts",
    "jest.config.js",
    "pytest.ini",
    ".github/workflows",
}
ENTRY_NAMES = {
    "main.py",
    "__main__.py",
    "app.py",
    "manage.py",
    "wsgi.py",
    "asgi.py",
    "main.go",
    "main.rs",
    "index.ts",
    "index.js",
    "server.ts",
    "server.js",
    "main.ts",
    "main.tsx",
    "App.tsx",
    "page.tsx",
    "layout.tsx",
    "main.swift",
    "Program.cs",
}


def _walk(root):
    files, truncated = [], False
    for current, folders, names in os.walk(root):
        folders[:] = sorted(f for f in folders if f not in SKIP and not f.startswith(".git"))
        base = Path(current).relative_to(root)
        for name in sorted(names):
            if len(files) >= MAX_ENTRIES:
                return files, True
            files.append((base / name).as_posix())
    return files, truncated


def _json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _toml(path):
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return {}


def _node(root, data):
    package = _json(root / "package.json")
    if not package:
        return
    scripts = package.get("scripts") if isinstance(package.get("scripts"), dict) else {}
    data["scripts"].update({k: str(v)[:200] for k, v in list(scripts.items())[:30]})
    names = {}
    for key in ("dependencies", "devDependencies"):
        if isinstance(package.get(key), dict):
            names.update(package[key])
    for name, label in NODE_FRAMEWORKS.items():
        if name in names and label not in data["frameworks"]:
            data["frameworks"].append(label)
    if (root / "pnpm-lock.yaml").is_file():
        manager, run = "pnpm", "pnpm"
    elif (root / "yarn.lock").is_file():
        manager, run = "yarn", "yarn"
    elif (root / "bun.lockb").is_file() or (root / "bun.lock").is_file():
        manager, run = "bun", "bun run"
    else:
        manager, run = "npm", "npm run"
    data["package_managers"].append(manager)
    for check, keys in (
        ("test", ("test",)),
        ("lint", ("lint",)),
        ("typecheck", ("typecheck", "type-check", "check-types", "tsc")),
        ("build", ("build",)),
        ("format", ("format:check", "format")),
    ):
        key = next((k for k in keys if k in scripts), None)
        if key:
            command = "npm test" if manager == "npm" and key == "test" else f"{run} {key}"
            data["checks"].setdefault(check, []).append(command)
    if "typecheck" not in data["checks"] and (
        (root / "tsconfig.json").is_file() and "typescript" in names
    ):
        runner = {"npm": "npx", "pnpm": "pnpm exec", "yarn": "yarn", "bun": "bunx"}[manager]
        data["checks"]["typecheck"] = [f"{runner} tsc --noEmit"]


def _python(root, data):
    project = _toml(root / "pyproject.toml")
    requirements = ""
    for name in ("requirements.txt", "requirements-dev.txt"):
        try:
            requirements += (root / name).read_text(encoding="utf-8").lower()
        except (OSError, UnicodeDecodeError):
            pass
    if not project and not requirements:
        return
    section = project.get("project") if isinstance(project.get("project"), dict) else {}
    declared = [str(d) for d in section.get("dependencies") or []]
    for group in (section.get("optional-dependencies") or {}).values():
        declared += [str(d) for d in group or []]
    for group in (project.get("dependency-groups") or {}).values():
        declared += [str(d) for d in group or [] if isinstance(d, str)]
    text = (
        " ".join(declared).lower()
        + " "
        + requirements
        + " "
        + json.dumps(project.get("tool", {}), default=str).lower()
    )
    for name, label in PYTHON_FRAMEWORKS.items():
        if name in text and label not in data["frameworks"]:
            data["frameworks"].append(label)
    if (root / "uv.lock").is_file():
        manager, prefix = "uv", "uv run "
    elif (root / "poetry.lock").is_file():
        manager, prefix = "poetry", "poetry run "
    else:
        manager, prefix = "pip", "python -m "
    data["package_managers"].append(manager)
    tools = project.get("tool", {}) if isinstance(project.get("tool"), dict) else {}
    if "pytest" in text or (root / "pytest.ini").is_file() or (root / "tests").is_dir():
        data["checks"].setdefault("test", []).append(prefix + "pytest")
    if "ruff" in text or "ruff" in tools:
        data["checks"].setdefault("lint", []).append(prefix + "ruff check .")
        data["checks"].setdefault("format", []).append(prefix + "ruff format --check .")
    if "mypy" in text or "mypy" in tools:
        data["checks"].setdefault("typecheck", []).append(prefix + "mypy .")


def _make(root, data):
    """Targets in a Makefile or justfile, used when no other tool named that check."""
    for name, tool in (("Makefile", "make"), ("justfile", "just")):
        try:
            text = (root / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        targets = set(re.findall(r"^([A-Za-z][\w-]*)\s*:(?!=)", text, re.M))
        for check, names in (
            ("test", ("test", "tests", "check")),
            ("lint", ("lint",)),
            ("typecheck", ("typecheck", "types")),
            ("build", ("build",)),
        ):
            target = next((t for t in names if t in targets), None)
            if target and check not in data["checks"]:
                data["checks"][check] = [f"{tool} {target}"]


def _other(root, data):
    if (root / "Cargo.toml").is_file():
        data["package_managers"].append("cargo")
        data["checks"].setdefault("build", []).append("cargo build")
        data["checks"].setdefault("test", []).append("cargo test")
        data["checks"].setdefault("lint", []).append("cargo clippy")
    if (root / "go.mod").is_file():
        data["package_managers"].append("go")
        data["checks"].setdefault("build", []).append("go build ./...")
        data["checks"].setdefault("test", []).append("go test ./...")
        data["checks"].setdefault("lint", []).append("go vet ./...")
    if (root / "Gemfile").is_file():
        data["package_managers"].append("bundler")
    if (root / "supabase" / "migrations").is_dir():
        data["frameworks"].append("Supabase migrations")


def scan(root):
    root = Path(root).resolve()
    files, truncated = _walk(root)
    data = {
        "languages": [],
        "frameworks": [],
        "package_managers": [],
        "entry_points": [],
        "scripts": {},
        "checks": {},
        "folders": [],
        "config": [],
        "docs": [],
        "truncated": truncated,
    }
    counts = {}
    for path in files:
        language = EXTENSIONS.get(Path(path).suffix)
        if language:
            counts[language] = counts.get(language, 0) + 1
    for name, language in MANIFEST_LANGUAGES.items():
        if (root / name).is_file() and language not in counts:
            counts[language] = 0
    if "TypeScript" in counts and counts.get("JavaScript", 0) == 0:
        counts.pop("JavaScript", None)
    data["languages"] = sorted(counts, key=lambda k: -counts[k])
    _node(root, data)
    _python(root, data)
    _other(root, data)
    _make(root, data)
    data["entry_points"] = [p for p in files if Path(p).name in ENTRY_NAMES][:20]
    data["config"] = sorted(
        {p for p in files if p in CONFIG_NAMES or Path(p).name in CONFIG_NAMES}
        | {name for name in CONFIG_NAMES if (root / name).is_dir()}
    )[:30]
    data["docs"] = [
        p for p in files if Path(p).suffix.lower() in {".md", ".mdx"} and p.count("/") <= 1
    ][:20]
    data["folders"] = sorted(
        entry.name
        for entry in root.iterdir()
        if entry.is_dir() and entry.name not in SKIP and not entry.name.startswith(".")
    )[:40]
    return data


def summary(data):
    if not data["languages"] and not data["checks"]:
        return (
            "Project map: No familiar stack was recognised from the files. Read the folder "
            "before choosing tools. The source code wins over this map."
        )
    lines = [
        "Project map (read from the files; the source code wins if they disagree):",
        "- Languages: " + (", ".join(data["languages"]) or "none recognised"),
    ]
    if data["frameworks"]:
        lines.append("- Frameworks and services: " + ", ".join(data["frameworks"]))
    if data["package_managers"]:
        lines.append("- Package managers: " + ", ".join(data["package_managers"]))
    if data["folders"]:
        lines.append("- Top-level folders: " + ", ".join(data["folders"]))
    if data["entry_points"]:
        lines.append("- Likely entry points: " + ", ".join(data["entry_points"][:10]))
    if data["config"]:
        lines.append("- Configuration: " + ", ".join(data["config"][:15]))
    if data["scripts"]:
        lines.append(
            "- Scripts: " + "; ".join(f"{k}: {v}" for k, v in list(data["scripts"].items())[:12])
        )
    if data["checks"]:
        lines.append(
            "- The project's own checks: "
            + "; ".join(f"{k}: {', '.join(v)}" for k, v in data["checks"].items())
        )
    if data["truncated"]:
        lines.append(f"- Only the first {MAX_ENTRIES} files were mapped; search for the rest.")
    return "\n".join(lines)[:4000]


def _key(root):
    try:
        tree = subprocess.run(
            ["git", "rev-parse", "HEAD^{tree}"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not tree and not status:
        return None
    return hashlib.sha256((str(root) + "\0" + tree + "\0" + status).encode()).hexdigest()


def cached(root, cache_dir):
    """The map for this exact state of the project, built once and reused until it changes."""
    root = Path(root).resolve()
    key = _key(root)
    folder = Path(cache_dir)
    path = folder / ((key or "") + ".json")
    if key:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    data = scan(root)
    if key:
        try:
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.write_text(json.dumps(data), encoding="utf-8")
            kept = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in kept[CACHE_LIMIT:]:
                old.unlink(missing_ok=True)
        except OSError:
            pass
    return data
