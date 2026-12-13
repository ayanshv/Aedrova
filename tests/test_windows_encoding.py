"""Windows defaults text to cp1252, not UTF-8. These tests force that default anywhere."""

import ast
import io
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_connected import snapshot

from aedrova.agents.context import WorkspaceContext
from aedrova.agents.project_context import project_evidence
from aedrova.agents.runtime import LocalRunner
from aedrova.desktop.dot_analysis import QueryJob

SOURCE = Path(__file__).parents[1] / "src/aedrova"


@pytest.fixture
def windows_default_encoding(monkeypatch):
    """What an English Windows machine does when code does not name an encoding."""
    monkeypatch.setattr(io, "text_encoding", lambda encoding, stacklevel=2: encoding or "cp1252")
    monkeypatch.setattr(subprocess, "_text_encoding", lambda: "cp1252")


def rundown(tmp_path, monkeypatch, answer):
    context = WorkspaceContext("w", "u", frozenset({"c"}), "", 0, "Studio", "codex")
    monkeypatch.setattr("aedrova.desktop.dot_analysis.gather", lambda *a, **kw: context)
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.application_ai_origin", lambda: "https://ai.example"
    )
    monkeypatch.setattr(
        "aedrova.desktop.dot_analysis.ManagedClient",
        lambda *a: SimpleNamespace(
            begin=lambda *a, **kw: SimpleNamespace(model="m", provider="codex"),
            close=lambda: None,
        ),
    )
    monkeypatch.setattr(LocalRunner, "answer", answer)
    service = SimpleNamespace(
        user=SimpleNamespace(id="u"),
        context_snapshot=lambda _: snapshot(),
        realtime_credentials=lambda: (None, None, "token", None),
        close_context=lambda: None,
    )
    job = QueryJob(
        service,
        "w",
        "c",
        "give a rundown on the local connected project",
        "codex",
        project_folder=str(tmp_path),
    )
    results = []
    job.signals.finished.connect(results.append)
    job.run()
    return results[0]


def test_project_rundown_handles_characters_outside_cp1252(
    qapp, tmp_path, monkeypatch, windows_default_encoding
):
    (tmp_path / "README.md").write_text("Draft → review → ship ✅ 日本語\n", encoding="utf-8")
    seen = []

    def answer(self, provider, project, prompt, **kw):
        seen.append((project / "context.jsonl").read_text(encoding="utf-8"))
        rows = [json.loads(line) for line in kw["context"].splitlines() if line]
        return (
            "Rundown ["
            + next(r["project_file"]["citation"] for r in rows if "project_file" in r)
            + "]"
        )

    result = rundown(tmp_path, monkeypatch, answer)

    assert not result.get("error"), result["text"]
    assert "Draft → review → ship ✅ 日本語" in seen[0]


def test_project_with_accented_file_names_is_read(tmp_path, windows_default_encoding):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name in ("Álvaro.md", "résumé.md"):
        (tmp_path / name).write_text("notes\n", encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(tmp_path), "config", "core.precomposeunicode", "true"], check=True
    )

    rows = [json.loads(line) for line in project_evidence(tmp_path, "notes").splitlines()]

    assert {r["project_file"]["path"] for r in rows[1:]} == {"Álvaro.md", "résumé.md"}


@pytest.mark.parametrize(
    "failure",
    [
        UnicodeEncodeError("charmap", "→", 0, 1, "character maps to <undefined>"),
        json.JSONDecodeError("Expecting value", "", 0),
        PermissionError(13, "Permission denied", "C:\\Users\\someone\\secret.txt"),
    ],
)
def test_internal_exceptions_are_not_shown_as_replies(qapp, tmp_path, monkeypatch, failure):
    def answer(self, provider, project, prompt, **kw):
        raise failure

    result = rundown(tmp_path, monkeypatch, answer)

    assert result["error"]
    assert str(failure) not in result["text"]
    assert type(failure).__name__ in result["text"]


def test_messages_written_for_people_are_still_shown(qapp, tmp_path, monkeypatch):
    def answer(self, provider, project, prompt, **kw):
        raise RuntimeError("AI is taking too long to respond. Please retry in a moment.")

    result = rundown(tmp_path, monkeypatch, answer)

    assert result["text"] == "AI is taking too long to respond. Please retry in a moment."


def unnamed_encodings(path):
    """Calls that read or write text and leave the encoding to the operating system."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        keywords = {k.arg for k in node.keywords}
        if "encoding" in keywords:
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if name in {"read_text", "write_text"} or keywords & {"text", "universal_newlines"}:
            # `text=` is also an ordinary argument elsewhere; only subprocess matters here.
            if name in {"read_text", "write_text", "run", "Popen", "check_output"}:
                yield f"{path.relative_to(SOURCE)}:{node.lineno}"


def test_app_code_always_names_its_text_encoding():
    assert [hit for path in sorted(SOURCE.rglob("*.py")) for hit in unnamed_encodings(path)] == []
