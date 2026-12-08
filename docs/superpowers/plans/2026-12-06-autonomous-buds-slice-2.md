# Autonomous Buds, Slice 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Bud judges whether a task fits it. When it doesn't, the Bud hands off to a better Bud or to the main agent with the context carried over. When a task needs several Buds, it splits the work after one approval, waits for the parts and consolidates them. Two Buds never unknowingly do the same work.

**Architecture:** This extends the slice 1 backend (`bud_tasks/`) and desktop Bud chat. Fit assessment is a required first built-in call in the agent loop. Handoffs run as desktop actions: an "Ask <Bud>" button reposts the request with its context into the target Bud's chat, reusing the slice 1 question → task → reply path. "Build with Aedrova" opens the existing build dialog prefilled. Delegation creates child tasks (origin `delegation`, `parent_id`) after a single approval. The parent waits in a new `waiting_for_children` state and resumes with the children's results. Topic claims stop duplicate work.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy (SQLite tests / Supabase Postgres), httpx, PySide6, pytest, Supabase SQL migrations.

**Spec:** `docs/superpowers/specs/2026-12-05-autonomous-buds-design.md`, section 5 (desktop repo). The slice 1 decision log is in `docs/superpowers/plans/2026-12-05-autonomous-buds-slice-1-ledger.md`.

## Global Constraints

- **Owner decisions (2026-12-06):**
  - **Delegation asks once.** The Bud shows the planned parts and one Approve starts them all. Rejecting means the Bud continues alone.
  - **Main-agent handoff is a "Build with Aedrova" button.** It never auto-starts a build.
- **Where to work:**
  - Backend: worktree `/Users/ayanshvarma/Documents/Aedrova_site_buds`, new branch `codex/bud-tasks-2` from `codex/bud-tasks`.
  - Desktop: worktree `/Users/ayanshvarma/Documents/Aedrova-wt-buds`, new branch `codex/autonomous-buds-2` from `codex/autonomous-buds`.
  - Never touch the owner's dirty checkouts.
- **Rules carried over from slice 1:**
  - No attribution lines in commits.
  - Desktop tests always run with `QT_QPA_PLATFORM=offscreen`.
  - SQL works on SQLite and Postgres.
  - Worker-side store mutators always pass `worker_id`.
  - Tokens never reach prompts, rows or logs.
  - Untrusted text goes in the instructions inside the framed `<activity>` section with `<` and `>` made inert.
  - Plain product copy (`.cursor/rules/product-writing.mdc`).
- Fit is a model judgement over the Bud's profile, its available and blocked tools, and the team roster. It is never a keyword filter.
- A redirect never just refuses. It says why, names the better Bud or the main agent, and says what this Bud is good for.
- Child tasks never post chat replies. Only the parent replies, to the original question.
- Delegation depth is 1: a child can't delegate. At most 4 parts. Each part costs at most the per-task budget.
- Everything stays behind `AEDROVA_BUD_TASKS_ENABLED`.

## Review Focus

1. **A child fails, is blocked or is cancelled.** The parent still resumes. Its reply names the missing part, and it never waits forever.
2. **The parent is cancelled while children run.** The children are cancelled. No child result revives the parent.
3. **Two Buds claim the same topic at the same moment.** Exactly one owns it. The other says who is on it and doesn't start.
4. **The model skips or malforms the fit call.** The loop asks once more, then treats the task as `best_fit` and records it. It never crashes or stalls.
5. **A handoff target Bud was deleted, or the user can't reach it.** The button doesn't appear, or explains plainly that the Bud is gone.

---

### Task 1: Team roster and richer profiles

**Files:**
- Create: `supabase/migrations/202612060001_bud_team_backend.sql` (desktop worktree), with a SQL test in `supabase/tests/`. Build credential-looking text at runtime.
- Modify: `aedrova_site/bud_tasks/profiles.py`, `aedrova_site/bud_tasks/authority.py`
- Test: `tests/test_bud_profiles.py`, `tests/test_bud_authority.py`

**Interfaces:**
- **SQL.** Security definer, `search_path=''`. Callable only by `aedrova_website`, with the grant guarded by the role check (the pattern in migration 202612050001).
  - `public.bud_team_for_backend(p_workspace uuid) returns jsonb` returns the workspace's non-deleted Buds as `[{id, name, role}]`, with no secret columns.
- **Python.**
  - `Authority.team(workspace) -> list[dict]`.
  - `profiles.ROLES[role]` gains `best_for: tuple[str, ...]` (task kinds in plain words) and `hand_to: dict[str, str]` (task kind → role key, or `"main"`). Example: finance `{"build an app or website": "main", "market research": "research"}`. Cover all six roles: builder, designer, marketing, finance, research, product.
  - `profiles.roster_text(team, me) -> str` gives one line per other Bud: "<name> (<label>): <best_for joined>", plus "Aedrova (main agent): builds and changes the project's code".

- [ ] **Step 1:** Write failing tests:
  - `test_every_role_has_best_for_and_hand_to`
  - `test_roster_excludes_self_and_lists_main_agent`
  - `test_team_uses_backend_function_and_hides_deleted` (fake functions on SQLite; bound SQL on Postgres, as in slice 1 `test_bud_authority.py`)
  - the SQL test: deleted Bud hidden, other workspace hidden, grant only to `aedrova_website`
- [ ] **Step 2:** Run `uv run pytest -q tests/test_bud_profiles.py tests/test_bud_authority.py` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full backend suite, and the desktop `tests/test_database_coverage.py` and `tests/test_repository_snapshot_safe.py` → PASS.
- [ ] **Step 5:** Commit in each repo: `Add the Bud team roster and hand-off profiles`.

### Task 2: Store support: fit, topic, waiting for children

**Files:**
- Modify: `aedrova_site/bud_tasks/store.py`
- Test: `tests/test_bud_task_store.py`

**Interfaces:**
- New state `waiting_for_children`. It is not leasable and not terminal. Allowed moves: `running → waiting_for_children → running`, and `→ cancelled`.
- New task columns, added idempotently:
  - `fit` TEXT: one of `best_fit`, `capable`, `not_suitable`, `collaborative`, or NULL.
  - `topic` TEXT: normalised as lowercase words joined by `-`, at most 80 characters.
  - `handoff` TEXT: JSON `{"target": "<dot id>" | "main", "request": str ≤ 4000, "context": str ≤ 2000}`.
  - `children_done` INTEGER.
- `TaskStore` methods:
  - `set_fit(task_id, fit, *, worker_id)`, `set_handoff(task_id, handoff, *, worker_id)`.
  - `claim_topic(task_id, topic, *, worker_id) -> dict | None`: returns the open task (state not terminal) in the same workspace that already holds the topic, or None after claiming. Atomic: a unique partial index on `(workspace, topic)` for non-terminal tasks on Postgres, and a transaction check on SQLite.
  - `create_children(parent_id, parts: list[dict(dot, request, title)], *, worker_id) -> list[dict]`: origin `delegation`, `parent_id` set, `reply_to` NULL, `billing_workspace` and `assigned_by` copied from the parent. The parent moves to `waiting_for_children`, all in one transaction.
  - `children(parent_id) -> list[dict]`.
  - `wake_parents() -> int`: moves every `waiting_for_children` parent whose children are all terminal back to `running`, so it becomes leasable. Returns the count. The worker calls it each loop iteration.
- `cancel(parent)` also cancels the parent's non-terminal children. A child result never moves a cancelled parent.
- `TASK_COLUMNS` and the API fields add `fit`, `topic`, `handoff` and `parent_id`.

- [ ] **Step 1:** Write failing tests:
  - `test_children_created_and_parent_waits`
  - `test_wake_parents_after_all_children_terminal`
  - `test_parent_not_woken_while_a_child_runs`
  - `test_cancel_parent_cancels_children`
  - `test_cancelled_parent_never_woken`
  - `test_claim_topic_is_exclusive_and_released_on_terminal`
  - `test_child_cannot_create_children` (depth 1 → ValueError)
  - `test_more_than_four_parts_refused`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full backend suite → no new failures.
- [ ] **Step 5:** Commit `Let Bud tasks record fit and topics and wait for delegated parts`.

### Task 3: Fit assessment in the loop

**Files:**
- Modify: `aedrova_site/bud_tasks/loop.py`
- Test: `tests/test_bud_loop_fit.py`

**Interfaces:**
- **Built-in function `assess`**, required first:
  - Input `{fit: enum, reason: str ≤ 400, topic: str ≤ 80, better: str?, handoff_request: str?, handoff_context: str?}`.
  - `better` is a Bud id from the roster or `"main"`. The schema gives it an enum of roster ids plus `"main"`.
  - The loop offers only `assess` until it is called. If the model answers without calling it, the loop asks once more. After a second miss it records `fit=best_fit` with the activity note "Fit not assessed".
- **Instructions add:**
  - this Bud's profile (strengths, limitations, `best_for`)
  - the roster from `profiles.roster_text`
  - this text: "Decide first whether you are the right one for this. Say plainly and kindly when another Bud or Aedrova is better, and what you are best used for."
- **Outcomes:**
  - `best_fit`: continue as in slice 1.
  - `capable`: continue. The final reply starts with one line from `reason` naming the better option.
  - `not_suitable`:
    - `set_handoff` with the target, `handoff_request` (defaults to the original request) and `handoff_context` (the findings so far, ≤ 2000 characters).
    - Finish with a reply that gives the reason, names the target and says what this Bud is best for. This is posted through the normal `post_reply`.
    - Record activity `handoff_offered`.
    - No app tools run.
  - `collaborative`: unlock the `delegate` built-in (Task 4).
- **Topic claim:** right after `assess`, `claim_topic`.
  - If another open task holds the topic: finish with a reply naming the Bud that holds it and what that task is, then record activity `duplicate_avoided`. The new task completes. It never starts duplicate work.
  - Also mark it as the task's handoff `{target: <that Bud>}` so the user can follow up there.
- Activity `KINDS` add `handoff_offered`, `duplicate_avoided`, `delegated` and `part_done`.

- [ ] **Step 1:** Write failing tests, using a scripted model as in slice 1:
  - `test_not_suitable_replies_with_reason_target_and_strengths_and_sets_handoff`
  - `test_capable_continues_and_reply_names_better_option`
  - `test_best_fit_runs_tools_as_before`
  - `test_missing_assess_retried_then_defaults_to_best_fit`
  - `test_better_must_be_roster_or_main` (an unknown id fails validation; the model is asked again)
  - `test_duplicate_topic_points_to_existing_task_without_tools`
  - `test_roster_and_profile_in_instructions_as_data`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full backend suite → no new failures. The slice 1 loop tests still pass: scripts that start with an app tool now first get the `assess` prompt, so update those scripts to call `assess(best_fit)` first. Call this out in the report.
- [ ] **Step 5:** Commit `Let a Bud judge its fit and hand off with reasons`.

### Task 4: Delegation with one approval, then consolidation

**Files:**
- Modify: `aedrova_site/bud_tasks/loop.py`, `aedrova_site/bud_worker.py`
- Test: `tests/test_bud_loop_delegation.py`, `tests/test_bud_worker.py`

**Interfaces:**
- **Built-in `delegate`**, offered only after `assess(collaborative)` and only for top-level tasks:
  - Input `{parts: [{bud: <roster id>, request: str ≤ 2000}] (1–4), plan: str ≤ 600}`.
  - The loop creates an approval with id key `delegate` and the preview "I'll ask " + "; ".join(f"{name} to {request}") + ". Approve to start them." It then moves to `awaiting_approval`, closing the model run as in slice 1.
  - Approval is decided by the assigner or an owner/admin (slice 1 rule).
  - **Approved:** `create_children` (title = first 80 characters of the request; the request includes the parent's relevant context). Record activity `delegated` with each part. The parent moves to `waiting_for_children` and the model run closes.
  - **Rejected:** the model is told "The team asked you to continue alone." and the loop continues.
- **Children** run as normal tasks. Their fit assessment runs too, but `collaborative` is treated as `capable` for children (depth 1).
  - On finish, a child stores its report in `result` and records activity `part_done`, visible to `user:<assigned_by>`. It posts no reply, as in slice 1 (no `reply_to`).
- **Parent resume** (woken by `wake_parents`):
  - The loop adds to the input "Results from the team:", with each child's Bud name, final state and report (framed as data, inert), and failed or blocked parts named as such.
  - The model consolidates and calls `finish`. The parent's reply names any part that failed or was blocked.
- **Worker:** `run_once` calls `tasks.wake_parents()` before leasing.

- [ ] **Step 1:** Write failing tests:
  - `test_collaborative_proposes_parts_and_waits_for_one_approval`
  - `test_approved_delegation_creates_children_and_parent_waits`
  - `test_rejected_delegation_continues_alone`
  - `test_parent_resumes_with_child_reports_and_posts_one_reply`
  - `test_failed_child_is_named_in_parent_reply`
  - `test_child_cannot_delegate`
  - `test_children_post_no_replies`
  - worker: `test_run_once_wakes_parents_before_leasing`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full backend suite → no new failures.
- [ ] **Step 5:** Commit `Let a Bud split work across Buds after one approval and consolidate`.

### Task 5: API exposure

**Files:**
- Modify: `aedrova_site/bud_tasks/api.py`
- Test: `tests/test_bud_task_api.py`

**Interfaces:**
- **Task fields** add `fit`, `topic`, `handoff`, `parent_id`, and on detail `children: [{id, dot, title, state}]`.
- **`handoff.target`** is returned only when it is `"main"` or a Bud that `Authority.team` still lists. Otherwise it is null, with `handoff_note: "That Bud is no longer in this workspace."`.
- **Listing** hides children by default (`parent_id` null). Detail includes them.
- **Visibility:** children follow their parent's visibility (assigner, or owner/admin).

- [ ] **Step 1:** Write failing tests:
  - `test_detail_includes_children_and_fit`
  - `test_handoff_to_deleted_bud_is_nulled_with_note`
  - `test_listing_hides_children`
  - `test_member_cannot_read_others_children`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full backend suite → no new failures.
- [ ] **Step 5:** Commit `Show fit, hand-offs and delegated parts in the Bud task API`.

### Task 6: Desktop: hand-off buttons, delegation view

**Files:**
- Modify: `src/aedrova/desktop/bud_task_view.py`, `src/aedrova/desktop/bud_chat.py`, `src/aedrova/dots/tasks.py`
- Test: `tests/test_bud_chat_handoff.py`

**Interfaces:**
- **When a completed task has `handoff`:**
  - **`target == "main"`:** show the button "Build with Aedrova". It calls `builds.open_build(window, task=<handoff.request + "\n\nContext:\n" + handoff.context>)`, which prefills the existing build dialog. It never starts a build by itself.
  - **`target` is a Bud:** show "Ask <Bud name>".
    1. It opens that Bud's chat (`open_bud_chat(window, bud_id)`).
    2. It sends the request with a short "From <this Bud>:" context block through the normal send path. This saves the question and creates the task in the target Bud's chat.
    3. The person sees the message before it sends: the text is put in the composer, and they press send.
  - **`handoff_note` present:** show the note as plain text, with no button.
- **Delegation approval card:**
  - It shows the preview with Approve / Not now, reusing the slice 1 approval card.
  - While the state is `waiting_for_children`, the state line reads "Waiting for <names>", followed by one row per child showing its state. These are updated by polling.
- **Copy** stays plain and short. No new windows besides the existing Bud chat and build dialog.

- [ ] **Step 1:** Write failing tests:
  - `test_main_handoff_button_prefills_build_dialog_without_starting`
  - `test_bud_handoff_button_opens_target_chat_with_prefilled_request`
  - `test_handoff_note_shows_text_without_button`
  - `test_delegation_card_and_waiting_line_with_child_rows`
  - `test_buttons_absent_without_handoff`
- [ ] **Step 2:** Run `QT_QPA_PLATFORM=offscreen uv run pytest -q tests/test_bud_chat_handoff.py` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full desktop suite offscreen → no new failures.
- [ ] **Step 5:** Commit `Offer hand-offs to the right Bud or Aedrova and show delegated parts`.

### Task 7: Scenarios B and D

**Files:**
- Create: `tests/test_bud_scenarios_slice2.py` (backend)

**Interfaces:**
- Consumes everything above, the same way slice 1 `tests/test_bud_scenarios.py` does: the real worker `run_once`, the real store, activity and registry, MockTransport providers, and a scripted model whose choices depend on the instructions it receives.

- [ ] **Step 1: Write the scenarios.**
  - **B:** Marketing is asked "build a complete web app for our launch".
    - The scripted model calls `assess(not_suitable, better="main", ...)` only if its instructions contain the roster line for Aedrova and Marketing's `hand_to` mapping.
    - Assert:
      - no app tool calls
      - the reply contains the reason, "Aedrova" and Marketing's strengths
      - the task's `handoff` is `{target: "main", request, context}`
      - a `handoff_offered` activity row
  - **D:** Product is asked "plan our launch: competitor research and a campaign".
    - `assess(collaborative)` and `delegate` give two parts, Research and Marketing.
    - Approve.
    - The children run with their own scripted tool calls: Research uses search or Notion reads; Marketing creates a Buffer draft with the flag on.
    - `wake_parents`, then the parent consolidates.
    - Assert:
      - one approval
      - two children with `parent_id`
      - no child replies
      - `delegated` and 2 `part_done` activity rows
      - the parent's single reply cites both parts' results
    - Variant: Marketing's part fails, and the parent's reply names it.
  - **Duplicate:** a second Finance task with the same topic while the first is running replies "already being handled" and makes no tool calls.
- [ ] **Step 2: Mutation check.** For each scenario, break the matching guard (the roster missing from instructions, `wake_parents` not called, child replies allowed) and watch the scenario fail. Restore the guard and record the result in the report. Don't commit the breakage.
- [ ] **Step 3:** Fix any gaps in the owning module, failing test first.
- [ ] **Step 4:** Run the full backend and desktop suites → PASS (except known flakes).
- [ ] **Step 5:** Commit `Add autonomous Bud scenarios B and D`.

---

## After the last task

1. Whole-branch review of both repos on the most capable model.
2. One fix wave, then one scoped re-review.
3. Write the decision log to `docs/superpowers/plans/2026-12-06-autonomous-buds-slice-2-ledger.md`.
4. Owner actions:
   - Apply migration `202612060001` after `202612050001`.
   - No new provider permissions are needed.
