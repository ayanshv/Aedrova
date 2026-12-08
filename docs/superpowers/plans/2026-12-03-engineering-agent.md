# Engineering agent implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the limits that stop the Codex-based build agent from finishing real engineering work, and give it Aedrova-owned tools for project understanding, workspace context, checkpoints and verified reports.

**Architecture:** Codex stays the single engine. Aedrova changes how it is started (network policy, durable sessions, time limits), adds a third loopback tool server (`aedrova_workspace`) on the existing bridge pattern, and adds deterministic helpers (project map, checkpoints, observed checks).

**Tech Stack:** Python 3.12, PySide6, `codex` 0.155.1 CLI, `mcp` SDK, SQLite, git.

**Spec:** `docs/superpowers/specs/2026-12-03-engineering-agent-design.md`

## Global Constraints

- Tests run as `QT_QPA_PLATFORM=offscreen uv run pytest`.
- No new third-party dependencies.
- Codex network: `-c features.network_proxy=true` plus `permissions.aedrova.network={enabled=true,allow_local_binding=true,domains={...="allow"}}`. Verified on this Mac 2026-12-03: allowed hosts 200, other hosts CONNECT 403, `--noproxy` and raw sockets refused, loopback dev server reachable.
- Windows keeps `network.enabled=false` (the proxy has not been verified in Codex's Windows sandbox).
- Secrets (connector tokens, GitHub token, build token) never appear in tool output or prompts; every tool output passes `credential_rules`.
- Checkpoints never move or commit to the person's branch; they are hidden refs under `refs/aedrova/checkpoints/`.
- Product copy follows `.cursor/rules/product-writing.mdc`: plain, short sentences, no em dashes.

## Review Focus

- A repository with no recognisable stack: the project map says so instead of inventing one.
- A workspace search with no matches or an unknown id: a plain sentence, not an error.
- A checkpoint restore with files added after the checkpoint: those files are removed, ignored and excluded (secret) files untouched.
- A Codex stream that goes quiet for longer than the idle limit: the run stops with a plain reason and keeps its session for resume.
- A resumed run whose branch is no longer checked out: refused with a plain reason, nothing changed.

---

### Task 1: Network allowlist

**Files:** Create `src/aedrova/agents/network.py`; modify `src/aedrova/agents/runtime.py` (`codex_permissions`, `instructions`); test `tests/test_agent_network.py`.

**Interfaces:** Produces `ALLOWED_DOMAINS: tuple[str, ...]`, `codex_network(windows: bool) -> list[str]` (Codex `-c` arguments).

- [ ] Tests: `codex_network(False)` contains `features.network_proxy=true`, a `permissions.aedrova.network=` table with `enabled=true`, `allow_local_binding=true`, `"registry.npmjs.org"="allow"`, `"pypi.org"="allow"`, `"*.pythonhosted.org"="allow"`, and no `"*"` entry; `codex_network(True)` is `["-c","permissions.aedrova.network.enabled=false"]`; `codex_permissions` output contains the allowlist on macOS.
- [ ] Implement; instructions say registries and docs are reachable, other hosts are blocked.
- [ ] Live check with `codex sandbox` (allowed 200, example.com refused).

### Task 2: Durable Codex sessions and time limits

**Files:** modify `runtime.py`, `agents/ledger.py`, `desktop/builds.py`, `desktop/execution.py`; test `tests/test_durable_sessions.py`.

**Interfaces:** `LocalRunner.thread_id: str | None`, `LocalRunner.resume_thread: str | None`, `LocalRunner.idle_timeout: int` (600), `LocalRunner.on_session(thread_id)` callback; `RunLedger.set_session(run_id, data: dict)`, `RunLedger.session(run_id) -> dict`, `RunLedger.enqueue(..., resume: dict | None = None)`; `MAX_CONTINUES = 3`.

- [ ] Tests: `--ephemeral` absent; a fake `thread.started` event sets `thread_id` and calls `on_session`; with `resume_thread` set the command is `codex exec resume <id> -` with the same `-c` options; a fake stream silent past `idle_timeout` raises `TimeoutError` naming the idle limit; `Incomplete` is continued up to 3 times while the project fingerprint or tool count changes and stops when an attempt changes nothing; ledger session round trip and `resume` copied to the new row.
- [ ] Implement. Included-AI Codex homes live under the run's data folder while the run is resumable, and are deleted when the run completes.
- [ ] Execution page Retry on an interrupted or failed run with a session enqueues a resume; the build job then skips planning, adopts the existing `aedrova/*` branch if it is checked out, and resumes the thread with a continue prompt.

### Task 3: Project map

**Files:** create `src/aedrova/agents/project_map.py`; test `tests/test_project_map.py`.

**Interfaces:** `scan(root: Path) -> dict` with keys `languages`, `frameworks`, `package_managers`, `entry_points`, `scripts`, `checks` (`{"test"|"lint"|"typecheck"|"build"|"format": [command]}`), `folders`, `config`, `docs`, `truncated`; `summary(data: dict) -> str` (at most 4,000 characters); `cached(root: Path, cache_dir: Path) -> dict` keyed by `git rev-parse HEAD^{tree}` plus a hash of `git status --porcelain`.

- [ ] Tests: a Node fixture (`package.json` with `next`, scripts `test`, `lint`, `build`, `tsconfig.json`) maps to frameworks `Next.js`, checks `npm test`, `npm run lint`, `npm run build`, `npx tsc --noEmit`; a Python fixture (`pyproject.toml` with pytest and ruff, `src/pkg/__main__.py`) maps to `pytest`, `ruff check .`; an empty folder says no stack was recognised; walk is bounded (5,000 entries) and skips `node_modules`, `.git`, `dist`, `.venv`.
- [ ] Implement; the build prompt gets `summary(...)` under "Project map (from the files, source code wins)".

### Task 4: Checkpoints

**Files:** create `src/aedrova/agents/checkpoints.py`; test `tests/test_checkpoints.py`.

**Interfaces:** `create(run: BranchRun, label: str) -> dict` (`{"id","label","files"}`), `listing(run) -> list[dict]`, `restore(run, checkpoint_id: str) -> dict` (`{"restored","removed"}`). Uses a temporary `GIT_INDEX_FILE`, `commit-tree` on `HEAD`, refs `refs/aedrova/checkpoints/<branch>/<n>`.

- [ ] Tests: create, edit and add a file, restore puts content back and removes the added file; `.env` and ignored files are untouched; the branch head and the person's index do not move; restore of an id from another branch is refused; a non-`aedrova/` branch is refused.
- [ ] Implement.

### Task 5: Workspace tool server

**Files:** create `src/aedrova/agents/workspace_tools.py` (controller), `src/aedrova/agents/workspace_mcp.py` (MCP server), modify `src/aedrova/desktop/app.py` (`--workspace-mcp`), `runtime.py` (start it), `desktop/builds.py` (wire), `scripts/windows_runtime.py`; test `tests/test_workspace_tools.py`.

**Interfaces:** `ACTIONS = {"project_map","search","read","resources","read_resource","github","checkpoint","checkpoints","restore"}`; `WorkspaceController(project, context, *, branch_run=None, teammate=None, user="", workspace="", cache_dir, emit)` with `submit(action, args) -> Future` and `shutdown()`; `WorkspaceBridge(BrowserBridge)` with prefix `WORKSPACE`, flag `--workspace-mcp`; `LocalRunner.workspace_tools` launch config.

- [ ] Tests: search returns cited sources with untrusted labels; read by citation; unknown id is a sentence; checkpoint actions refused when there is no branch run (planning); GitHub action uses an injected runner and refuses a write subcommand; output containing a credential is withheld; bridge refuses a wrong token and an unknown action.
- [ ] Implement; both plan and build phases get the read tools, only build gets checkpoints.

### Task 6: Observed checks in the report

**Files:** create `src/aedrova/agents/checks.py`; modify `desktop/builds.py`, `runtime.py` instructions; test `tests/test_observed_checks.py`.

**Interfaces:** `kind(command: str) -> str | None` (`test`, `lint`, `typecheck`, `build`), `report(results: list[dict]) -> str` (empty when none).

- [ ] Tests: `pytest -q` with exit 0 is a passed test; `npm run build` exit 1 is a failed build; `ls` is ignored; the last result per command wins; the report says "No project checks ran" when a build changed files but ran none.
- [ ] Implement; the build reply ends with the report.

### Task 7: Live scenarios A to G and full suite

- [ ] Full suite offscreen, `ruff check`, `ruff format --check`.
- [ ] Live runs against throwaway repositories with the owner's Codex sign-in; record results in `docs/engineering-agent-verification-2026-12-03.md`.
