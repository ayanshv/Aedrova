# Autonomous Buds, Slice 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Buds run assigned tasks on a backend worker, using any connected app through one tool registry with real, verified, idempotent write actions, and record everything in a shared workspace activity log that the main agent also writes to.

**Architecture:** New backend packages `aedrova_site/bud_tools/` (registry and provider actions) and `aedrova_site/bud_tasks/` (task store, activity, model client, agent loop, API) plus a `bud_worker.py` process deployed as a Render background worker. The worker calls the model through the gateway's accounting (create run, reserve, settle) with an `openai|azure` provider switch. Authority checks and posting into the app's Supabase tables go through security-definer SQL functions granted to the `aedrova_website` role. The desktop Bud chat hands messages to the backend as tasks and renders live state and approval cards. Builds post activity events.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy (SQLite in tests, Supabase Postgres in production), httpx, PySide6, pytest, Supabase SQL migrations.

**Spec:** `docs/superpowers/specs/2026-12-05-autonomous-buds-design.md` (desktop repo).

## Global Constraints

- Two repos, each in its own new worktree. Never touch the owner's dirty checkouts:
  - backend: `git -C /Users/ayanshvarma/Documents/Aedrova_site worktree add ../Aedrova_site_buds -b codex/autonomous-buds main`
  - desktop: `git -C /Users/ayanshvarma/Documents/Aedrova-wt-winbuilds worktree add ../Aedrova-wt-buds -b codex/autonomous-buds codex/agent-builds`
- Commits: no Co-Authored-By or other Claude attribution lines (owner rule).
- Desktop tests always run with `QT_QPA_PLATFORM=offscreen`.
- Backend tests: `uv run pytest -q` from the backend worktree. SQL must work on SQLite and Postgres; use a dialect branch where Postgres needs `FOR UPDATE SKIP LOCKED` (pattern: `bud_connections.py` advisory lock).
- Tokens never enter prompts, activity, task rows or logs. Host and resource come from the connection row, never from the model.
- Consequential actions (send, publish, delete, money, access changes) pause in `awaiting_approval`. Only the assigner or a workspace owner/admin can approve (owner decision).
- A Bud never reports an action it did not `verify`. A write step is never retried blindly.
- Product copy follows `.cursor/rules/product-writing.mdc`: plain, short, no jargon.
- Nothing is deployed, migrated or configured on Render/Supabase/provider dashboards by the agent. Those are owner actions, listed in the final report.
- Feature flag: `AEDROVA_BUD_TASKS_ENABLED` (backend, default false). The desktop falls back to the existing `QueryJob` path when the server reports it off.

## Review Focus

1. Worker dies between a provider write and recording `done`: the resumed task must check by marker/idempotency key and not write again.
2. The assigner loses membership, or the Bud is deleted, mid-task: the next step stops with `blocked` and a plain reason.
3. A connection expires or lacks the write scope: the tool appears as blocked with the fix, and the model is never offered it as available.
4. Two workers lease the same task (Postgres): only one runs it; an expired lease is taken over cleanly.
5. Activity from a private Bud chat must not appear in another user's activity search.

---

### Task 1: Task store

**Files:**
- Create: `aedrova_site/bud_tasks/__init__.py`, `aedrova_site/bud_tasks/store.py`
- Test: `tests/test_bud_task_store.py`

**Interfaces:**
- Produces: `STATES = ("assigned","planning","running","awaiting_approval","blocked","completed","failed","cancelled")`; `class TaskStore(store)` with
  `create(workspace, dot, assigned_by, request, *, title, origin="chat", parent_id=None, billing_workspace) -> dict`,
  `get(task_id) -> dict`, `listing(workspace, user, *, dot=None, limit=50) -> list[dict]`,
  `lease(worker_id, seconds=120) -> dict | None`, `renew(task_id, worker_id, seconds=120)`, `release(task_id, worker_id)`,
  `transition(task_id, state, *, result=None, error=None)` (rejects illegal transitions with `ValueError`),
  `start_step(task_id, tool, input) -> dict` (stores `input_hash`, generates `idempotency_key = f"{task_id}:{seq}"`, state `started`),
  `finish_step(step_id, state, *, external_ref=None, summary="")`, `steps(task_id) -> list[dict]`,
  `open_step(task_id) -> dict | None` (latest `started` step),
  `request_approval(task_id, step_seq, preview) -> dict`, `decide(approval_id, user, approve: bool)`, `pending_approval(task_id) -> dict | None`,
  `cancel(task_id, user)`.
- Tables: `bud_tasks`, `bud_task_steps`, `bud_approvals` as in the spec, created through a `SCHEMA` list applied in `TaskStore.__init__` like `dots.py`.

- [ ] **Step 1: Write failing tests** (`tests/test_bud_task_store.py`, SQLite store like `tests/test_dots.py::system`):
  `test_create_starts_assigned_and_lists_for_assigner`, `test_illegal_transition_rejected` (`completed -> running` raises `ValueError`),
  `test_lease_is_exclusive_and_expires` (second lease returns `None`; after `seconds` pass via a patched clock, another worker gets it),
  `test_step_idempotency_key_is_stable` (`start_step` twice gives `:1`, `:2`; `open_step` returns the unfinished one),
  `test_approval_round_trip` (task goes `awaiting_approval`; `decide(..., True)` sets it back to `running`; `decide` twice raises),
  `test_cancel_only_by_assigner_or_admin_flag` (`cancel` takes a `user` and an `is_admin` bool; anyone else raises `Denied`).
- [ ] **Step 2: Run** `uv run pytest -q tests/test_bud_task_store.py` → FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `TaskStore`.** Lease: SQLite uses a conditional `UPDATE ... WHERE id=:id AND (lease_until IS NULL OR lease_until<:now)` with rowcount check; Postgres uses `SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1` inside `store.tx()`. Leasable states: `assigned`, `planning`, `running` (decided approvals return the task to `running`).
- [ ] **Step 4: Run** the tests → PASS. Run `uv run pytest -q` → no new failures.
- [ ] **Step 5: Commit** `Add Bud task store with leases, steps and approvals`.

### Task 2: Shared activity log

**Files:**
- Create: `aedrova_site/bud_tasks/activity.py`
- Test: `tests/test_workspace_activity.py`

**Interfaces:**
- Produces: `KINDS = ("task_assigned","task_started","plan","action","finding","deliverable","task_completed","task_failed","task_blocked","decision","build_started","build_completed","build_failed","monitor_update")`;
  `class Activity(store)` with `record(workspace, actor_kind, actor, kind, summary, *, task=None, details=None, refs=(), visible_to="workspace" | f"user:{id}" | f"channel:{id}") -> dict`,
  `search(workspace, user, query, *, days=30, limit=8, channels=()) -> list[dict]`,
  `recent(workspace, user, *, limit=20, channels=()) -> list[dict]`.
- Visibility: rows are returned only when `visible_to` is `workspace`, `user:<the caller>`, or `channel:<id>` with the id in `channels` (the caller's readable channels, passed in by the API layer).
- Search: Postgres `to_tsvector('simple', summary||' '||details)` with `plainto_tsquery`; SQLite falls back to `LIKE` over each query word. Ranked newest first among matches.

- [ ] **Step 1: Failing tests:** `test_record_and_search_by_words`, `test_private_rows_hidden_from_other_users`, `test_channel_rows_need_channel_access`, `test_search_window_days` (row 31 days old not returned), `test_summary_rejects_credentials` (a summary containing `sk_live_` + 24 characters raises `Denied`; reuse `aedrova_site/credential_patterns.py`).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement `Activity`.**
- [ ] **Step 4: Run** → PASS; full suite no new failures.
- [ ] **Step 5: Commit** `Add shared workspace activity log`.

### Task 3: Tool registry and availability

**Files:**
- Create: `aedrova_site/bud_tools/__init__.py`, `aedrova_site/bud_tools/registry.py`, `aedrova_site/bud_tools/reads.py`
- Test: `tests/test_bud_tool_registry.py`

**Interfaces:**
- Consumes: `BudConnections.rows(dot, user)`, `BudConnections.access(grant, force=False)`, `BudConnections.read(provider, access, resource, tool, oauth=...)`, `bud_providers.CATALOG`.
- Produces:
  ```python
  @dataclass(frozen=True)
  class Tool:
      name: str            # "notion.create_page"
      provider: str
      title: str
      description: str
      schema: dict         # JSON schema for input
      effect: str          # "read" | "write"
      risk: str            # "low" | "consequential"
      scopes: frozenset[str]
      run: Callable        # run(client, token, resource, input, key) -> dict
      verify: Callable | None  # verify(client, token, resource, result) -> bool
      find: Callable | None    # find(client, token, resource, key) -> dict | None  (marker lookup on resume)
  ```
  `register(tool)`, `tools() -> list[Tool]`, `toolset(connections, dot, user) -> Toolset`, where
  `Toolset.available: list[tuple[Tool, connection_row]]`, `Toolset.blocked: list[dict(name, provider, reason, fix)]`,
  `Toolset.functions() -> list[dict]` (Responses API function definitions, names with `.` replaced by `__`),
  `Toolset.resolve(function_name) -> (Tool, row)`, `validate(tool, input) -> dict` (raises `Denied` on schema mismatch; minimal JSON-schema subset: type, required, properties, enum, maxLength, maximum).
- Reasons: `not connected` (no row for the provider), `expired` (`expires` passed, fix "Reconnect <Provider> in this Bud's apps"), `missing permission` (row's stored scopes lack `tool.scopes`; fix "Reconnect <Provider> to allow actions").
- `reads.py` registers one `read` tool per existing `CATALOG[provider][4]` entry (`<provider>.read_<tool>`) by wrapping `BudConnections.read`, so every current read capability is available through the registry with no per-Bud wiring.
- Stored scopes: add a `scopes TEXT NOT NULL DEFAULT ''` column to `bud_connections` (idempotent `ALTER` in its schema setup) and save the granted scopes in `bud_oauth.py` where `scope` is already parsed. Existing rows have empty scopes, so their write tools show `missing permission` until reconnected. `BudConnections.listing` adds `actions: "ready" | "reconnect" | "none"` per row (`reconnect` when the provider has write tools whose scopes the row lacks), for the desktop connector screen. Add `test_listing_reports_reconnect_for_missing_write_scopes`.

- [ ] **Step 1: Failing tests:** `test_every_catalog_read_is_registered`, `test_unconnected_provider_tools_are_blocked_with_fix`, `test_expired_connection_blocks`, `test_write_tool_needs_scope` (row without scope → blocked "missing permission"; with scope → available), `test_functions_use_safe_names_and_resolve_back`, `test_validate_rejects_extra_and_wrong_types`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** registry, reads and the scopes column.
- [ ] **Step 4: Run** → PASS; full suite (incl. `tests/test_bud_connections.py`, `tests/test_bud_oauth.py`) no new failures.
- [ ] **Step 5: Commit** `Add Bud tool registry with availability and blocked reasons`.

### Task 4: Write actions for Notion and GitHub

**Files:**
- Create: `aedrova_site/bud_tools/notion.py`, `aedrova_site/bud_tools/github.py`
- Modify: `aedrova_site/bud_oauth.py` (GitHub scope list gains what issue writes need; Notion needs no scope string, but the integration's capabilities are an owner action)
- Test: `tests/test_bud_write_tools.py`

**Interfaces:**
- Consumes: `Tool`, `register`.
- Produces tools (all `effect="write"`):
  - `notion.create_page(parent_id, title, markdown)` low; `notion.append(page_id, markdown)` low; `notion.update_properties(page_id, properties)` low; `notion.create_row(database_id, properties)` low.
  - `github.create_issue(title, body, labels?)` low; `github.comment(issue, body)` low; `github.label(issue, labels)` low; `github.close_issue(issue, reason)` consequential.
- Idempotency marker: Notion pages carry the key in a hidden-text block `aedrova:<key>`; GitHub issue/comment bodies end with `<!-- aedrova:<key> -->`. `find` searches for the marker (Notion search API on the parent; GitHub issue search in the repository) and returns the existing object.
- `verify` re-reads the created/updated object and checks the title/body/state matches.
- Notion's `markdown` is converted to paragraph, heading, bulleted-list and code blocks only, each block at most 2000 characters.

- [ ] **Step 1: Failing tests** with `httpx.MockTransport` asserting exact method, host, path and body: `test_notion_create_page_sends_marker_and_verifies`, `test_notion_find_returns_existing_page_for_key`, `test_github_create_issue_marker_and_verify`, `test_github_close_is_consequential`, `test_provider_403_maps_to_missing_permission` (raises `Denied` with "Reconnect GitHub to allow actions").
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; full suite no new failures.
- [ ] **Step 5: Commit** `Add Notion and GitHub write actions with markers and verification`.

### Task 5: Write actions for Buffer, Stripe, Figma and Vercel

**Files:**
- Create: `aedrova_site/bud_tools/buffer.py`, `aedrova_site/bud_tools/stripe.py`, `aedrova_site/bud_tools/figma.py`, `aedrova_site/bud_tools/vercel.py`
- Modify: `aedrova_site/bud_oauth.py` (Figma scope gains `file_comments:write`; the read-only scope check at `bud_oauth.py` around line 353 allows it), `integrations/stripe-buds/stripe-app.json` (add `coupon_write`, `invoice_write`, `refund_write` permissions with purposes)
- Test: `tests/test_bud_write_tools_more.py`

**Interfaces:**
- Produces tools:
  - `buffer.create_draft(channel, text)` low (reuse `aedrova_site/social/providers.py:BufferAdapter`); `buffer.publish(draft_id)` consequential.
  - `stripe.create_coupon(percent_off|amount_off, duration)`, `stripe.create_invoice_draft(customer, items)`, `stripe.refund(payment_intent, amount?)`: all consequential. Every request sends `Idempotency-Key: <key>`; `find` uses Stripe metadata `aedrova_key`.
  - `figma.comment(file_key, message)` low; marker in the message suffix.
  - `vercel.redeploy(deployment_id)` consequential.
- Instagram and TikTok publishing are registered with `scopes` that no connection can hold until provider review, so they show as blocked with fix "Publishing needs <Provider> app review (in progress)".

- [ ] **Step 1: Failing tests:** `test_stripe_sends_idempotency_key_and_metadata`, `test_stripe_actions_are_consequential`, `test_buffer_publish_consequential_draft_low`, `test_figma_comment_marker_and_verify`, `test_instagram_publish_blocked_pending_review`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; full suite no new failures.
- [ ] **Step 5: Commit** `Add Buffer, Stripe, Figma and Vercel actions`.

### Task 6: Authority and posting functions (Supabase migration)

**Files (desktop repo worktree):**
- Create: `supabase/migrations/202612050001_bud_tasks_backend.sql`
- Test: `supabase/tests/` SQL test in the existing style (CI runs it; Node 20+ is not installed locally, so note it in the ledger)

**Files (backend worktree):**
- Create: `aedrova_site/bud_tasks/authority.py`
- Test: `tests/test_bud_authority.py`

**Interfaces:**
- SQL (security definer, `search_path=''`, `revoke all ... from public, anon, authenticated`, `grant execute ... to aedrova_website`):
  - `public.bud_task_authority(p_workspace uuid, p_user uuid, p_dot uuid) returns jsonb`: `{"role": <member role or null>, "bud": <workspace_dots row minus secrets or null>}`.
  - `public.post_bud_task_reply(p_id uuid, p_workspace uuid, p_dot uuid, p_user uuid, p_body text) returns uuid`: inserts the Bud's answer into the assigner's private Bud conversation (`public.bud_messages`, same columns the desktop writes today; read `202610140001_bud_conversations.sql` first), with the credential filter from `post_bud_introduction`, a 1–8000 character body, and an idempotent `p_id`.
  - `public.workspace_member_role_for_backend(p_workspace uuid, p_user uuid) returns text` if `bud_task_authority` does not already cover the approver check.
- Python: `class Authority(store)` with `check(workspace, user, dot) -> dict` (raises `Denied("This Bud is no longer available.")` or `Denied("You are no longer a member of this workspace.")`), `can_approve(workspace, user, assigned_by) -> bool` (assigner, owner or admin), `post_reply(task) -> str`. On SQLite (tests) it calls an injectable `functions` object; on Postgres it executes the SQL functions.

- [ ] **Step 1: Failing tests:** `test_check_blocks_removed_member`, `test_check_blocks_deleted_bud`, `test_can_approve_assigner_owner_admin_not_member`, `test_post_reply_is_idempotent`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the migration and `authority.py`.
- [ ] **Step 4: Run** backend tests → PASS. Desktop repo: `QT_QPA_PLATFORM=offscreen uv run pytest -q tests/test_migrations*.py` if such tests exist; otherwise ledger that the SQL test runs in CI only.
- [ ] **Step 5: Commit** in each repo: `Add backend authority and Bud task reply functions`.

### Task 7: Model client with provider switch and accounting

**Files:**
- Create: `aedrova_site/bud_tasks/model.py`
- Modify: `aedrova_site/config.py` (fields `bud_tasks_enabled: bool = False`, `bud_model_provider: str = "openai"`, `azure_openai_endpoint: str = ""`, `azure_openai_deployment: str = ""`, `azure_openai_key: str = ""`, `bud_task_budget_microusd: int = 200000`, `bud_task_max_steps: int = 24`; env names `AEDROVA_<FIELD>` like the others; `azure` requires all three Azure fields)
- Test: `tests/test_bud_model.py`

**Interfaces:**
- Consumes: `store.create_run(user, workspace, "codex", request_id, billing_workspace=...)`, `store.reserve(run, request_hash, amount, metadata)`, `store.settle(identifier, actual, usage=...)`, `gateway.cost(usage, model)`, `config.models["codex"]` (model id and rates), the OpenAI key the gateway already uses for the `codex` provider.
- Produces: `class BudModel(config, store, *, transport=None)` with `respond(task, instructions, input_items, functions) -> dict(output_items, text, usage)`. One run per task (`request_id = task_id`), reused across turns. Each call reserves the worst case from `max_output_tokens=4000` and settles the actual cost. `Denied` from `reserve` (budget out) propagates.
  - openai: `POST https://api.openai.com/v1/responses`.
  - azure: `POST {azure_openai_endpoint}/openai/v1/responses` with header `api-key`, and `model = azure_openai_deployment`.

- [ ] **Step 1: Failing tests:** `test_openai_request_shape_and_settles_cost`, `test_azure_switch_uses_endpoint_key_and_deployment`, `test_budget_denied_propagates_without_call`, `test_azure_requires_all_settings` (Config raises `ValueError`).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; `tests/test_config.py` and `tests/test_access_gateway.py` still pass.
- [ ] **Step 5: Commit** `Add Bud model client with OpenAI/Azure switch and budget accounting`.

### Task 8: Agent loop

**Files:**
- Create: `aedrova_site/bud_tasks/loop.py`, `aedrova_site/bud_tasks/profiles.py`
- Test: `tests/test_bud_loop.py`

**Interfaces:**
- Consumes: `TaskStore`, `Activity`, `Toolset`/`validate`, `BudModel`, `Authority`, `BudConnections.access`.
- Produces: `profiles.profile(bud_row) -> dict(specialization, strengths, limitations)`, built from the Bud's stored role and purpose (`dots/roles.py` values: product, research, engineering, design, marketing, finance) with a generic fallback. `run_task(task, deps, worker_id) -> str` returns the final state. One call advances a task until it is completed, failed, blocked, awaiting approval or out of steps. `deps` is a dataclass bundling the services above.
- Built-in functions given to the model: `activity_search(query)`, `record_finding(summary)`, `finish(report)`.
- Order per call:
  1. `Authority.check`.
  2. Transition to `planning`; record `task_started`.
  3. Search activity and open tasks for the request text; put the top matches in the instructions under "Already done or in progress in this workspace".
  4. Build the toolset; list blocked tools with reasons in the instructions ("You cannot use these; tell the user how to fix them").
  5. Resume check: if `open_step` exists, call `find` (or `verify` with the stored ref). If found, mark it `done`; otherwise mark it `failed` and tell the model "the previous attempt did not complete".
  6. Loop: model → for each function call: validate; consequential and not yet approved → `request_approval` with a plain preview, transition `awaiting_approval`, return; otherwise `start_step` → `run` → `verify` → `finish_step` → record `action` activity with refs; feed results back.
  7. `finish(report)` → `post_reply`, record `task_completed`, transition `completed`. Any `Denied` from the provider → `blocked` with the message. Unexpected exception → `failed` with "Something went wrong while running this task." and a server log. Step limit → `failed` with "Stopped after N steps".
- Instructions include: "Only state results returned by tools. Say plainly when something failed or could not be checked."

- [ ] **Step 1: Failing tests** with a scripted fake `BudModel` and fake tools:
  `test_happy_path_runs_tool_verifies_posts_and_records`,
  `test_consequential_call_pauses_for_approval_then_resumes_after_decide`,
  `test_crash_after_write_resumes_without_second_write` (fake tool counts calls; simulate an exception after `run` before `finish_step`; second `run_task` calls `find` and the write count stays 1),
  `test_revoked_member_blocks_before_any_tool`,
  `test_blocked_tools_listed_in_instructions_not_functions`,
  `test_prior_activity_injected_into_instructions`,
  `test_unverified_write_is_reported_failed_not_done`,
  `test_step_limit_fails_task`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; full suite no new failures.
- [ ] **Step 5: Commit** `Add Bud agent loop with approvals, idempotent resume and shared context`.

### Task 9: Task and activity API

**Files:**
- Create: `aedrova_site/bud_tasks/api.py`
- Modify: `aedrova_site/app.py` (call `bud_tasks.api.install(app, config, store, identity, auth)` beside the dots install), `tests/test_endpoint_inventory.py` and `tests/test_endpoint_boundaries.py` expectations
- Test: `tests/test_bud_task_api.py`

**Interfaces:**
- Endpoints (all require auth, workspace membership via `identity.require`; 404-style `Denied` when disabled):
  - `POST /api/buds/tasks` `{workspace, dot, request (1–4000), title?}` → task. Also records the assigner's billing workspace (`identity.billing_context`) and a `task_assigned` activity row visible to `user:<assigner>`.
  - `GET /api/buds/tasks?workspace&dot?` → the caller's tasks (admins see all in the workspace).
  - `GET /api/buds/tasks/{id}` → task, steps (tool, state, summary, external_ref link), pending approval.
  - `POST /api/buds/tasks/{id}/cancel`.
  - `POST /api/buds/approvals/{id}` `{approve: bool}` → only `Authority.can_approve`.
  - `GET /api/activity?workspace&q?` and `POST /api/activity` `{workspace, kind ∈ build_*, summary, refs, visible_to}` (for the desktop main agent).
  - `GET /api/buds/features` → `{"tasks": config.bud_tasks_enabled}`.
- Rate limits via `store.rate_limit` (`"bud-tasks:"+user`, 30/hour).

- [ ] **Step 1: Failing tests** (FastAPI `TestClient` with the existing app factory and a mocked identity): `test_create_and_read_own_task`, `test_other_member_cannot_read_private_task`, `test_admin_sees_workspace_tasks`, `test_approve_by_admin_ok_by_member_denied`, `test_disabled_flag_hides_endpoints`, `test_activity_post_only_build_kinds`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement**; update the inventory tests with the new routes.
- [ ] **Step 4: Run** → PASS; full suite no new failures.
- [ ] **Step 5: Commit** `Add Bud task, approval and activity API`.

### Task 10: Worker process and Render entry

**Files:**
- Create: `aedrova_site/bud_worker.py`
- Modify: `render.yaml` (new `type: worker`, `name: aedrova-bud-worker`, same Docker image, `dockerCommand: python -m aedrova_site.bud_worker`, plan `starter`, same env keys as the web service plus `AEDROVA_BUD_TASKS_ENABLED`), `tests/test_website_deployment.py` expectations
- Test: `tests/test_bud_worker.py`

**Interfaces:**
- Produces: `main()` loop: lease → `run_task` → release; renew the lease every 30 seconds in a thread while running; sleep 2 seconds when idle; exit cleanly on SIGTERM after the current step; log one line per transition without request text or tokens. `run_once(deps, worker_id) -> bool` for tests.

- [ ] **Step 1: Failing tests:** `test_run_once_processes_one_task`, `test_idle_returns_false`, `test_sigterm_flag_stops_after_current_task`, `test_render_has_worker_with_same_env_keys`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; full suite no new failures.
- [ ] **Step 5: Commit** `Add Bud worker process and Render worker entry`.

### Task 11: Desktop task client and Bud chat on the worker

**Files (desktop worktree):**
- Create: `src/aedrova/dots/tasks.py`, `src/aedrova/desktop/bud_task_view.py`
- Modify: `src/aedrova/desktop/bud_chat.py`
- Test: `tests/test_bud_tasks_client.py`, `tests/test_bud_chat_tasks.py`

**Interfaces:**
- Consumes: `dots/client.py:BudClient.request(path, body=None, timeout=90)`.
- Produces: `class TaskClient(bud_client)` with `enabled() -> bool` (cached `GET /api/buds/features`), `create(workspace, dot, request) -> dict`, `get(task_id) -> dict`, `cancel(task_id)`, `decide(approval_id, approve)`.
  `BudTaskView(QWidget)`: shows the state as one line in the Bud's voice ("Working on it", "Waiting for your approval", "Blocked: <reason>", "Done"), each finished step as an `ActivityRow` with its link, and an approval card (the preview text plus **Approve** and **Not now** buttons, which call `decide`). Polls `get` every 2 seconds while not terminal, and stops polling when the dialog closes.
- `BudChat.answer`: if `TaskClient.enabled()`, create a task and show a `BudTaskView` instead of `QueryJob`. The final reply arrives through the existing `bud_messages` load path (written by `post_bud_task_reply`). Otherwise keep the current path unchanged. The **Stop** button calls `cancel`.
- Copy rules: no spinner without a real state; the state line changes only when the server state changes.
- `src/aedrova/desktop/bud_connectors.py` / `bud_connect_row.py`: a row whose listing says `actions == "reconnect"` shows "Reconnect to allow actions" as its in-row state, and the row's existing connect action starts the OAuth flow again. Add `test_connector_row_shows_reconnect_for_actions` to `tests/test_bud_chat_tasks.py`.

- [ ] **Step 1: Failing tests:** `test_client_paths_and_bodies` (fake `BudClient`), `test_chat_uses_tasks_when_enabled`, `test_chat_falls_back_when_disabled`, `test_view_shows_approval_and_decide_calls_client`, `test_view_stops_polling_when_terminal_and_on_close`.
- [ ] **Step 2: Run** `QT_QPA_PLATFORM=offscreen uv run pytest -q tests/test_bud_tasks_client.py tests/test_bud_chat_tasks.py` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; `QT_QPA_PLATFORM=offscreen uv run pytest -q` no new failures (known flakes: `tests/test_build_motion.py`, `tests/test_open_result.py::test_open_it_never_opens_unapplied_work_and_says_so`).
- [ ] **Step 5: Commit** `Run Bud chat requests as server tasks with live state and approvals`.

### Task 12: Main agent writes to shared activity

**Files (desktop worktree):**
- Modify: `src/aedrova/desktop/builds.py`
- Test: `tests/test_build_activity.py`

**Interfaces:**
- Consumes: `TaskClient` transport (`BudClient.request`), `POST /api/activity`.
- Produces: `post_build_activity(service, workspace, kind, summary, refs=(), visible_to="workspace")`, called fire-and-forget on a background thread at build start (`build_started`, the request's first line), on finish (`build_completed`, branch and PR link, observed checks), and on failure (`build_failed`, the reason shown to the user). Failures to post are logged and never affect the build. Builds started from a private context use `visible_to="user:<id>"`.

- [ ] **Step 1: Failing tests:** `test_build_start_finish_post_activity`, `test_activity_failure_does_not_break_build`, `test_private_build_activity_is_private`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; desktop suite no new failures.
- [ ] **Step 5: Commit** `Record main agent builds in shared workspace activity`.

### Task 13: Scenario tests A, C and F (backend, fakes)

**Files:**
- Create: `tests/test_bud_scenarios.py`

**Interfaces:**
- Consumes: everything above, with `httpx.MockTransport` providers and a scripted model that makes the calls a real model would make for each scenario.

- [ ] **Step 1: Write the scenarios:**
  - A: a Finance task "review last 30 days of Stripe and report revenue change" reads Stripe through the registry; the report posted through `post_reply` quotes only figures from the fake responses; a `task_completed` activity row exists and another Bud's `activity_search("revenue")` finds it.
  - C: an activity row `build_completed` "pricing page with annual plan" exists; a Finance task about pricing gets it in its instructions, and the scripted model's report references it instead of starting new work.
  - F: a Product task creates a Notion page and two GitHub issues linked from that page, across 3 steps. A crash is injected after the second write; resume finishes without duplicates. Every step is verified, and the final summary lists the 3 links.
- [ ] **Step 2: Run** → each scenario first fails on its last assertion while the expected behaviour is being wired (or passes immediately if Tasks 1–12 already cover it; if so, check the test would fail by breaking the matching `verify`, then restore it).
- [ ] **Step 3: Fix any gaps they reveal** in the owning module (with its own failing unit test first).
- [ ] **Step 4: Run** the full backend suite and the full desktop suite → PASS (except the known flakes).
- [ ] **Step 5: Commit** `Add autonomous Bud scenarios A, C and F`.

---

## After the last task

- Whole-branch review (both repos) on the most capable model.
- Report to the owner, in this order:
  1. What works, with test evidence.
  2. What is unverified live: scenarios need included AI back.
  3. Owner actions with exact steps:
     - Render worker.
     - The `AEDROVA_BUD_TASKS_ENABLED` flag.
     - Apply migration `202612050001`.
     - Notion integration capabilities.
     - GitHub App issue permission.
     - Stripe App new version and review.
     - Figma app comment scope.
     - Meta and TikTok reviews.
  4. The reminder that users must reconnect apps to grant write access.
