# Slice 1: branch workspace and git by mode: implementation plan

> **For agentic workers:** execute task by task with test-driven development. Steps use checkboxes.

**Goal:** A build edits the person's real project folder on an `aedrova/<task>` branch, and
Aedrova (not the agent) commits, and pushes or opens a pull request according to the agent
allowance mode.

**Architecture:** A new `agents/branch.py` owns every git operation and the per-mode policy.
`LocalRunner` and `BuildJob` stop assuming `project.parent` is a private run folder, and use an
explicit `run_dir`. Where the real folder cannot be used safely (not a git repo, uncommitted
changes, detached head, home or disk root), the build falls back to today's isolated copy.

**Tech Stack:** Python 3, PySide6, pytest, system `git`, bundled `gh` for pull requests.

**Spec:** `docs/superpowers/specs/2026-12-01-agent-builds-for-real-design.md`

## Global Constraints

- Branch name is `aedrova/<short-task>`, made from the current commit.
- Never force push, never push to the default branch, never read credential stores.
- The agent keeps `.git` read-only; only Aedrova code commits and pushes.
- Modes are `ask`, `auto`, `full` from `agents/permissions.py`.
- Product copy follows `.cursor/rules/product-writing.mdc`.
- Existing uncommitted work (review screen, loader, `open_result.py`) is not touched.

## Review Focus

- Dirty tree: the person's uncommitted edits must never be committed onto the agent branch.
- Detached head, no commits yet, or a bare folder: fall back to the copy, never crash.
- Branch name collision (same task twice): a new unique name, never reuse or reset.
- Task text with slashes, unicode, or only symbols produces a valid branch name.
- Agent edits a file then the run is cancelled: partial work stays on the branch, tree restored to the person's branch on Undo.

---

### Task 1: branch module

**Files:**
- Create: `src/aedrova/agents/branch.py`
- Test: `tests/test_branch_workspace.py`

**Interfaces:**
- Produces: `branch_name(task: str, existing: set[str]) -> str`;
  `preflight(folder) -> str | None` (None means usable, else a plain reason);
  `start(folder, task) -> BranchRun`; `BranchRun` dataclass with `folder: Path`, `branch: str`,
  `base_branch: str`, `base_commit: str`;
  `commit(run, message) -> str | None` (new commit hash, None when nothing changed);
  `undo(run) -> None` (checkout base branch, delete agent branch);
  `authority(mode: str) -> Authority` with fields `commit: bool`, `push: str`, `pull_request: str`,
  where `push` and `pull_request` are `"never"`, `"ask"` or `"auto"`;
  `push(run) -> None`; `open_pull_request(run, title, body) -> str` (url).

- [ ] **Step 1: Write failing tests** in `tests/test_branch_workspace.py` using a real git repo in `tmp_path`:
  `test_preflight_accepts_clean_repo`, `test_preflight_rejects_dirty_tree`,
  `test_preflight_rejects_non_repo`, `test_preflight_rejects_detached_head`,
  `test_preflight_rejects_home_folder`, `test_start_creates_branch_from_current_commit`,
  `test_branch_name_is_unique_and_valid_for_odd_text` (slashes, unicode, symbols only, 500 chars,
  existing collision gives `-2`), `test_commit_records_agent_edits_only_and_returns_none_when_unchanged`,
  `test_undo_returns_to_base_branch_and_deletes_agent_branch`,
  `test_authority_per_mode` asserting ask = (commit True via approval, push ask, pr ask)
  precisely: `ask` -> `Authority(commit=False, push="ask", pull_request="ask")`,
  `auto` -> `Authority(commit=True, push="ask", pull_request="ask")`,
  `full` -> `Authority(commit=True, push="auto", pull_request="auto")`,
  `test_push_refuses_default_branch_and_force` (a run whose branch equals the default branch raises ValueError).
- [ ] **Step 2: Run** `python -m pytest tests/test_branch_workspace.py -q`. Expected: fails, module missing.
- [ ] **Step 3: Implement** `branch.py`. Use a git helper like `checkout.git` but keep the person's own
  global config for `push` only (credential helper), and set `GIT_TERMINAL_PROMPT=0`. Commit with
  `-c user.name=Aedrova -c user.email=build@aedrova.local -c commit.gpgsign=false`, hooks disabled.
  `ask` mode: Aedrova still commits after the person approves, so `commit=False` means "needs approval".
- [ ] **Step 4: Run** the same command. Expected: all pass.
- [ ] **Step 5: Commit** `git add src/aedrova/agents/branch.py tests/test_branch_workspace.py`.

### Task 2: run_dir decoupling

**Files:**
- Modify: `src/aedrova/agents/runtime.py` (lines 211, 1005, 1092), `src/aedrova/agents/windows_sandbox.py:62`,
  `src/aedrova/agents/retention.py:61`, `src/aedrova/desktop/builds.py` (lines 240, 373, 421)
- Test: `tests/test_branch_workspace.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `LocalRunner.run_dir: Path | None` (None means `project.parent`, today's behavior);
  `codex_permissions(project, *, plan, run_dir=None)`; `scratch_folder(project, run_dir=None)`;
  `protect(project, run_dir=None)`.

- [ ] **Step 1: Write failing tests**: `test_permissions_read_context_from_run_dir_not_project_parent`
  (the table has `run_dir/workspace-context.jsonl` read and no entry under the project's parent),
  `test_copy_mode_permissions_unchanged` (run_dir None gives the old table, compared to a literal).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** by replacing each `project.parent` use with `run_dir or project.parent`.
- [ ] **Step 4: Run** `python -m pytest tests/test_branch_workspace.py tests/test_agent_permissions.py tests/test_agent_really_builds.py tests/test_builds.py -q`. Expected: pass.
- [ ] **Step 5: Commit.**

### Task 3: branch workspace in BuildJob

**Files:**
- Modify: `src/aedrova/desktop/builds.py` (`BuildJob.run`, around lines 188-345)
- Test: `tests/test_branch_workspace.py`

**Interfaces:**
- Consumes: Task 1 and Task 2 interfaces.
- Produces: outcome keys `workspace: "branch" | "copy"`, `branch: str`, `base_branch: str`,
  `commit: str | None`, `needs_approval: list[str]` (any of `"commit"`, `"push"`, `"pull_request"`),
  `git_note: str` (one plain sentence for the chat).

- [ ] **Step 1: Write failing tests** with the fake Codex protocol from `tests/test_agent_really_builds.py`:
  `test_build_edits_real_folder_on_agent_branch` (file lands in the real folder, current branch is
  `aedrova/...`, base branch untouched), `test_dirty_folder_falls_back_to_copy_with_a_plain_note`,
  `test_full_mode_commits_automatically`, `test_ask_mode_leaves_changes_uncommitted_and_asks`,
  `test_cancelled_build_keeps_partial_work_on_branch`, `test_context_file_is_not_written_beside_the_project`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** In `BuildJob.run`: when `self.project is None`, call `branch.preflight`;
  if usable call `branch.start` and set `self.project = run.folder`, `self.runner.run_dir` to a private
  folder under `Application Support/Aedrova/runs/<uuid>`; otherwise keep `prepare()`. Skip
  `hoist_misplaced_project` and `make_review` in branch mode. After a build, per `authority(mode)`:
  commit when allowed, else list it in `needs_approval`. Plan phase must not create a branch.
- [ ] **Step 4: Run** the new tests, then the whole suite offscreen (see memory: tests run offscreen).
  Expected: all pass.
- [ ] **Step 5: Commit.**

### Task 4: push and pull request by mode

**Files:**
- Modify: `src/aedrova/desktop/builds.py` (post-build step), `src/aedrova/agents/branch.py`
- Test: `tests/test_branch_workspace.py`

**Interfaces:**
- Consumes: `branch.push`, `branch.open_pull_request`, `authority`.
- Produces: outcome keys `pushed: bool`, `pull_request_url: str | None`.

- [ ] **Step 1: Write failing tests** against a local bare repo as `origin` (no network):
  `test_full_mode_pushes_agent_branch_only`, `test_auto_mode_does_not_push_and_lists_push_as_needed`,
  `test_push_failure_is_reported_and_keeps_the_commit`, with `gh` replaced by a fake executable for
  `test_full_mode_opens_pull_request_when_gh_is_available_and_skips_quietly_when_not`.
- [ ] **Step 2: Run, expect FAIL.** **Step 3: Implement.** **Step 4: Run, expect pass.** **Step 5: Commit.**

## Owner actions slice 1 will create

- A live push and pull request from a mention needs a GitHub-connected test repository. Until
  then the push path is verified only against a local bare repository.
- The step card with Push and Undo buttons is slice 2. Until it ships, `ask` and `auto` modes
  report what still needs approval in the build summary text, and Undo is `branch.undo`.

## Self-review

Spec coverage: workspace on a branch (T1, T3), git by mode (T1, T3, T4), clean-tree preflight (T1),
never default branch (T1 test), fallback (T3). The chat card, Push and Undo buttons are slice 2.
