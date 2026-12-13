"""The agent's workspace tools: project map, workspace evidence, GitHub and checkpoints."""

import json
import socket
import subprocess

import pytest

from aedrova.agents import branch
from aedrova.agents.context import WorkspaceContext
from aedrova.agents.workspace_tools import ACTIONS, WorkspaceBridge, WorkspaceController


def sh(folder, *args):
    return subprocess.run(
        ["git", *args], cwd=folder, check=True, capture_output=True, text=True
    ).stdout.strip()


def evidence():
    records = [
        {"channel": "c1", "name": "product"},
        {
            "message": {
                "id": "m1",
                "channel_id": "c1",
                "body": "Decision: the login page uses magic links, no passwords.",
                "created_at": "2026-12-01T10:00:00Z",
                "parent_id": None,
            }
        },
        {
            "message": {
                "id": "m2",
                "channel_id": "c1",
                "body": "Pricing page should show the yearly plan first.",
                "created_at": "2026-12-01T11:00:00Z",
                "parent_id": None,
            }
        },
    ]
    return WorkspaceContext(
        "w",
        "u",
        frozenset({"c1"}),
        "\n".join(json.dumps(r) for r in records),
        2,
        "Aedrova",
        "codex",
    )


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    sh(root, "init", "-q", "-b", "main")
    sh(root, "config", "user.name", "Test")
    sh(root, "config", "user.email", "t@example.com")
    (root / "package.json").write_text('{"scripts": {"test": "vitest"}}')
    sh(root, "add", ".")
    sh(root, "commit", "-qm", "first")
    sh(root, "remote", "add", "origin", "git@github.com:acme/shop.git")
    return root


def controller(project, tmp_path, **kwargs):
    return WorkspaceController(project, evidence(), cache_dir=tmp_path / "cache", **kwargs)


def call(tools, action, **args):
    return tools.submit(action, args).result(timeout=10)


def test_project_map_describes_the_project(project, tmp_path):
    text = call(controller(project, tmp_path), "project_map")
    assert "Project map" in text and "npm test" in text


def test_search_finds_cited_workspace_evidence_marked_untrusted(project, tmp_path):
    result = json.loads(call(controller(project, tmp_path), "search", query="login magic links"))
    assert result["sources"][0]["citation"] == "message:m1"
    assert "magic links" in result["sources"][0]["excerpt"]
    assert "untrusted" in result["notice"].lower()


def test_read_returns_one_source_in_full_and_unknown_ids_get_a_sentence(project, tmp_path):
    tools = controller(project, tmp_path)
    assert "magic links" in call(tools, "read", citation="message:m1")
    assert call(tools, "read", citation="message:nope").startswith("No source")


def test_an_empty_search_says_so(project, tmp_path):
    result = call(controller(project, tmp_path), "search", query="kubernetes helm")
    assert "Nothing in the workspace evidence matched" in result


def test_resources_say_honestly_what_is_and_is_not_connected(project, tmp_path):
    text = call(controller(project, tmp_path, github_api=lambda *_: {}), "resources")
    assert "acme/shop" in text
    assert "Figma" in text and "not connected" in text


def test_github_reads_issues_through_the_get_only_client(project, tmp_path):
    seen = []

    def api(method, endpoint):
        seen.append((method, endpoint))
        return [{"number": 7, "title": "Login broken", "state": "open", "body": "Steps"}]

    text = call(controller(project, tmp_path, github_api=api), "github", kind="issues")
    assert seen == [("GET", "repos/acme/shop/issues?state=open&per_page=20")]
    assert "Login broken" in text


def test_github_refuses_unknown_kinds_and_bad_numbers(project, tmp_path):
    tools = controller(project, tmp_path, github_api=lambda *_: pytest.fail("called"))
    with pytest.raises(ValueError):
        call(tools, "github", kind="merge", number=1)
    with pytest.raises(ValueError):
        call(tools, "github", kind="issue", number="1/../../x")


def test_output_with_a_credential_is_withheld(project, tmp_path):
    def api(method, endpoint):
        return [{"number": 1, "title": "key", "body": "ghp_" + "a" * 36}]

    text = call(controller(project, tmp_path, github_api=api), "github", kind="issues")
    assert "ghp_" not in text and "withheld" in text


def test_checkpoints_need_an_agent_branch(project, tmp_path):
    with pytest.raises(ValueError, match="only while building"):
        call(controller(project, tmp_path), "checkpoint", label="x")
    run = branch.start(project, "Add login")
    tools = controller(project, tmp_path, branch_run=run)
    (project / "login.js").write_text("x")
    saved = call(tools, "checkpoint", label="Login works")
    assert "Saved checkpoint 1" in saved
    (project / "login.js").write_text("broken")
    assert "1" in call(tools, "checkpoints")
    call(tools, "restore", checkpoint="1")
    assert (project / "login.js").read_text() == "x"


def test_the_bridge_refuses_a_wrong_token_and_unknown_actions(project, tmp_path):
    bridge = WorkspaceBridge(controller(project, tmp_path))
    config = bridge.launch_config()
    assert config["env"]["AEDROVA_WORKSPACE_TOKEN"] == bridge.token
    assert bridge.actions == ACTIONS

    def send(payload):
        with socket.create_connection(("127.0.0.1", bridge.port), timeout=5) as connection:
            connection.sendall((json.dumps(payload) + "\n").encode())
            return json.loads(connection.makefile().readline())

    try:
        assert not send({"token": "wrong", "action": "project_map", "args": {}})["ok"]
        assert not send({"token": bridge.token, "action": "shell", "args": {}})["ok"]
        reply = send({"token": bridge.token, "action": "project_map", "args": {}})
        assert reply["ok"] and "Project map" in reply["result"]
    finally:
        bridge.stop()


def test_searches_from_both_workers_and_shutdown_from_another_thread_work(project, tmp_path):
    import threading

    tools = controller(project, tmp_path)
    futures = [tools.submit("search", {"query": "login"}) for _ in range(12)]
    assert all("message:m1" in f.result(timeout=10) for f in futures)
    errors = []

    def stop():
        try:
            tools.shutdown()
        except Exception as error:  # noqa: BLE001 - the test reports any failure
            errors.append(error)

    thread = threading.Thread(target=stop)
    thread.start()
    thread.join(5)
    assert errors == []


def test_searching_by_citation_returns_that_source(project, tmp_path):
    result = call(controller(project, tmp_path), "search", query="message:m2")
    assert "yearly plan" in result


def test_bud_delegation_requires_approval_and_reuses_request_id(project, tmp_path):
    from urllib.parse import parse_qs, urlsplit
    from uuid import uuid4

    workspace, bud = str(uuid4()), str(uuid4())
    from dataclasses import replace

    requests = []

    class API:
        def request(self, path, body=None, **_kwargs):
            requests.append((path, body))
            if path == "/api/buds/features":
                return {"tasks": True}
            if path == "/api/buds/tasks/delegate":
                return {"task": {"id": body["question"], "state": "assigned"}}
            assert parse_qs(urlsplit(path).query)["workspace"] == [workspace]
            return {"items": [{"summary": "Keep the old wire format", "task": "prior"}]}

    approved = False
    tools = WorkspaceController(
        project,
        replace(evidence(), workspace_id=workspace),
        cache_dir=tmp_path,
        bud_client=API(),
        buds=[{"id": bud, "name": "Product"}],
        delegation_scope="run",
        approve=lambda *_: approved,
    )
    request = {"bud": bud, "request": "Review the wire format and report edge cases."}
    assert "did not receive approval" in call(tools, "bud_delegate", **request)
    assert len(requests) == 1
    approved = True
    assert call(tools, "bud_delegate", **request) == call(tools, "bud_delegate", **request)
    assert requests[-1][1]["workspace"] == workspace
    assert "Keep the old wire format" in call(tools, "team_activity", query="wire")


def test_live_workspace_lookup_stays_in_original_scope(project, tmp_path):
    from dataclasses import replace

    current = evidence()
    updated = replace(current, text=current.text.replace("magic links", "passkeys"))
    tools = controller(project, tmp_path, refresh=lambda query: updated)
    try:
        result = tools.do_search("passkeys", refresh=True)
        assert "passkeys" in result
        assert "passkeys" in tools.do_read(json.loads(result)["sources"][0]["citation"])
        for invalid in (
            replace(current, workspace_id="other"),
            replace(current, user_id="other"),
            replace(current, channel_ids=frozenset()),
        ):
            tools.refresh = lambda query, row=invalid: row
            with pytest.raises(PermissionError):
                tools.do_search("passkeys", refresh=True)
    finally:
        tools.shutdown()


def test_bud_revision_holds_delivery_until_review(project, tmp_path, monkeypatch):
    from aedrova.dots.tasks import TaskClient

    saved = []
    monkeypatch.setattr(TaskClient, "enabled", lambda _: True)
    monkeypatch.setattr(
        TaskClient, "delegate", lambda self, w, b, r, q: dict(id=q, state="assigned")
    )
    monkeypatch.setattr(
        TaskClient,
        "get",
        lambda self, t: {
            "task": dict(
                id=t,
                workspace="w",
                assigned_by="u",
                dot="p",
                state="completed",
                result="Use annual billing",
            )
        },
    )
    tools = controller(
        project,
        tmp_path,
        bud_client=object(),
        buds=[dict(id="p")],
        approve=lambda *_: True,
        save_assignments=lambda a: saved.append(json.dumps(a)),
    )
    try:
        first = json.loads(tools.do_bud_delegate("p", "Review the plans", "Pricing guidance"))["id"]
        with pytest.raises(ValueError):
            tools.do_bud_task(first, "Applied changes to billing")
        tools.do_bud_task(first)
        second = json.loads(
            tools.do_bud_delegate("p", "Clarify annual pricing", revision_of=first)
        )["id"]
        assert tools.pending_assignments() == [first, second]
        tools.do_bud_task(second)
        tools.do_bud_task(second, "Applied annual billing to the pricing control")
        assert not tools.pending_assignments()
        assert all(r["resolved"] for r in json.loads(saved[-1]).values())
        assert "Use annual billing" not in saved[-1]
    finally:
        tools.shutdown()
