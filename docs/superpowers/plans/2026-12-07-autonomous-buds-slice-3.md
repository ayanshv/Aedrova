# Autonomous Buds, Slice 3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Bud can be set to monitor connected apps. On a schedule the user picks on a clock, the backend gathers real data, compares it with the previous report and posts a grounded update in #general as that Bud. It runs without any app open, never posts twice, and says plainly when a source failed or the AI budget ran out.

**Architecture:** This extends slices 1 and 2. A `bud_monitors` table holds each monitor's goals, sources, days, local time and timezone. The worker's scheduler computes due runs with `zoneinfo`, creates one task per (monitor, local date) with origin `monitor`, and the existing agent loop runs it in a read-only mode with a per-report cost cap. A backend-only Supabase function posts the finished report into the workspace's `general` channel. The desktop gets an interactive clock time picker and a "Daily update" dialog. Everything saves on the server, so it persists across sessions and devices.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy (SQLite tests / Supabase Postgres), zoneinfo, httpx, PySide6 (QPainter), pytest, Supabase SQL migrations.

**Spec:** `docs/superpowers/specs/2026-12-05-autonomous-buds-design.md`, section 7 (desktop repo). Earlier decision logs are in `docs/superpowers/plans/2026-12-05-autonomous-buds-slice-1-ledger.md` and `...-2026-12-06-autonomous-buds-slice-2-ledger.md`.

## Global Constraints

- **Owner decisions (2026-12-07):**
  - Each daily report may spend at most **$0.10**. If it needs more, it posts a shorter report that names what it could not check.
  - When the team's AI budget is used up on the day a report is due, the Bud posts a short notice in #general: "<Bud> couldn't run today's update: the team's AI limit is reached. It will try again tomorrow." It spends nothing else.
- **Where to work:**
  - Backend: worktree `/Users/ayanshvarma/Documents/Aedrova_site_buds`, new branch `codex/bud-tasks-3` from `codex/bud-tasks-2`.
  - Desktop: worktree `/Users/ayanshvarma/Documents/Aedrova-wt-buds`, new branch `codex/autonomous-buds-3` from `codex/autonomous-buds-2`.
  - Never touch the owner's dirty checkouts.
- **Rules carried over:**
  - No attribution lines in commits.
  - Desktop tests always run with `QT_QPA_PLATFORM=offscreen`.
  - SQL works on SQLite and Postgres.
  - Worker-side store mutators always pass `worker_id`.
  - Tokens never reach prompts, rows or logs.
  - Untrusted text goes inside the framed data section with `<` and `>` made inert.
  - Plain product copy (`.cursor/rules/product-writing.mdc`).
  - Everything stays behind `AEDROVA_BUD_TASKS_ENABLED`.
- **Monitor runs are read-only.** They never offer write tools, never delegate and never ask for approval. A report needs no consequential action.
- **Facts are separated from interpretation.** Every report states the period covered, uses only figures returned by tools, and names every source that failed. If nothing changed it says so in a short status line instead of inventing insight.
- **Schedule rules:**
  - The local time and timezone are stored together (IANA name; default is the creator's timezone).
  - Daylight-saving gaps (the local time doesn't exist that day) run at the first valid minute after the gap. Repeated hours (the time happens twice) run at the first occurrence.
  - A run missed by up to 6 hours still runs. A longer miss is skipped and noted in the next report.
  - There is at most one run per (monitor, local date), enforced by a unique key.
  - Disabling a monitor stops future runs. Deleting it cancels its waiting tasks.
- **Authority:** a monitor acts as the person who created it, using their connections. Before every run the worker checks they are still a member and the Bud still exists (slice 1 rule). If not, the monitor pauses with a plain reason.
- The report is posted in the workspace's `general` channel (`public.channels` where `name='general'`).

## Review Focus

1. **Two workers tick in the same minute.** Exactly one task is created for a (monitor, local date), and exactly one report is posted.
2. **A crash after the report is posted but before the task completes.** On resume no second report appears.
3. **The timezone or time is changed after a run.** Today's run isn't repeated, and the next run time is right (including across a daylight-saving change).
4. **A source is disconnected or fails.** The report is still posted and names the source that could not be checked. It never implies the source was checked.
5. **The creator leaves the workspace, or the Bud is deleted.** The monitor pauses with a clear reason and posts nothing.

---

### Task 1: Monitor store and schedule math

**Files:**
- Create: `aedrova_site/bud_tasks/monitors.py`, `aedrova_site/bud_tasks/schedule.py`
- Test: `tests/test_bud_schedule.py`, `tests/test_bud_monitors.py`

**Interfaces:**
- `schedule.next_run(local_time: str "HH:MM", tz: str, days: "daily" | "weekdays", after: datetime(UTC)) -> datetime(UTC)`: the first scheduled instant strictly after `after`. It handles daylight-saving gaps and repeated hours as stated in the Global Constraints. An unknown timezone raises `ValueError`.
- `schedule.local_date(instant, tz) -> "YYYY-MM-DD"`.
- `schedule.missed(scheduled, now, window_hours=6) -> bool`.
- `class MonitorStore(store, *, clock=time.time)`, SCHEMA applied at init (same pattern as `TaskStore`):
  - `create(workspace, dot, owner, goals, sources, local_time, tz, days="daily") -> dict` (validates: goals 1–500 chars with the credential filter; sources a list of up to 8 `{provider, resource}` pairs; time and tz valid)
  - `get(id)`, `listing(workspace, user, *, everyone=False)`
  - `update(id, user, **fields)`, `set_enabled(id, user, enabled)`, `delete(id, user)`
  - `due(now, limit=20) -> list[dict]`
  - `claim_run(monitor_id, local_date, scheduled_utc) -> bool`: an atomic insert into `bud_monitor_runs(monitor_id, local_date)` with a unique key. It returns False if another worker already claimed it.
  - `advance(monitor_id, after)`, `pause(monitor_id, reason)`
- Columns: id, workspace, dot, owner, goals, sources (JSON), days, local_time, tz, enabled, next_run (UTC int), last_local_date, last_task, last_status, paused_reason, created, updated.
- Only the owner or a workspace owner/admin may change or delete a monitor (the API enforces it with `Authority.can_approve`-style checks; the store takes an `is_admin` flag like `TaskStore.cancel`).

- [ ] **Step 1: Write failing tests:**
  - `test_next_run_daily_and_weekdays`
  - `test_dst_gap_runs_at_first_valid_minute` (US/Pacific, 02:30 on spring-forward day)
  - `test_dst_repeat_runs_once_at_first_occurrence` (fall-back day)
  - `test_changing_timezone_recomputes_next_run`
  - `test_unknown_timezone_rejected`
  - `test_missed_window`
  - `test_claim_run_is_exclusive_per_local_date`
  - `test_due_returns_only_enabled_unpaused_monitors`
  - `test_goals_reject_credentials`
  - `test_only_owner_or_admin_can_change`
- [ ] **Step 2:** Run `uv run pytest -q tests/test_bud_schedule.py tests/test_bud_monitors.py` → FAIL.
- [ ] **Step 3:** Implement. Postgres claim uses `INSERT ... ON CONFLICT DO NOTHING` and checks the row count; SQLite does the same.
- [ ] **Step 4:** Run → PASS. Run the full backend suite → no new failures.
- [ ] **Step 5:** Commit `Add Bud monitors and a timezone-safe schedule`.

### Task 2: Scheduler in the worker

**Files:**
- Create: `aedrova_site/bud_tasks/scheduler.py`
- Modify: `aedrova_site/bud_worker.py`, `aedrova_site/bud_tasks/store.py` (task origin `monitor`, `run_key` column unique when set)
- Test: `tests/test_bud_scheduler.py`, `tests/test_bud_worker.py`

**Interfaces:**
- `class Scheduler(monitors, tasks, authority, activity, *, clock)` with `tick(now) -> int` (the number of tasks created). For each due monitor:
  1. `Authority.check(workspace, owner, dot)`. On failure, `pause(monitor, reason)` with the plain message and create no task.
  2. If the scheduled time was missed by more than 6 hours, skip: `advance`, and record `last_status = "skipped"` plus an activity note (kind `monitor_update`) for the next report.
  3. `claim_run(monitor, local_date, scheduled)`. If False, `advance` only.
  4. Create the task: origin `monitor`, `reply_to=None`, request text built from the goals ("Daily update: <goals>"), title `"<Bud> daily update"`, `billing_workspace` taken from the monitor (stored at creation from the creator's billing context), `run_key = f"{monitor_id}:{local_date}"`. `TaskStore.create` returns the existing task if `run_key` already exists (idempotent).
  5. `advance(monitor, now)`.
- `TaskStore` origins add `monitor`. `create(..., run_key=None)`: a unique index on `run_key` where it is not null.
- `bud_worker.run_once` calls `scheduler.tick(now)` after `wake_parents()` and before leasing. The tick is skipped when the flag is off.
- Monitor tasks are cancelled when their monitor is deleted (the store method for deletion cancels tasks with `origin='monitor'` and that monitor's `run_key` prefix).

- [ ] **Step 1:** Write failing tests:
  - `test_due_monitor_creates_one_task`
  - `test_two_workers_same_minute_one_task` (two Scheduler instances, one DB)
  - `test_creator_left_workspace_pauses_with_reason`
  - `test_deleted_bud_pauses`
  - `test_missed_over_window_skips_and_notes`
  - `test_task_creation_is_idempotent_by_run_key`
  - `test_delete_monitor_cancels_waiting_task`
  - worker: `test_run_once_ticks_scheduler_before_leasing`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full backend suite → no new failures.
- [ ] **Step 5:** Commit `Run due Bud monitors from the worker without duplicates`.

### Task 3: Grounded report generation in the loop

**Files:**
- Modify: `aedrova_site/bud_tasks/loop.py`, `aedrova_site/bud_tasks/model.py`, `aedrova_site/bud_tasks/profiles.py`
- Test: `tests/test_bud_loop_monitor.py`

**Interfaces:**
- **Monitor tasks (origin `monitor`) skip the fit check.** They are best-fit by construction, and this exemption is explicit and tested. They never delegate.
- **Toolset:** read tools only. The monitor's `sources` limit which connections are used. A source with no live connection goes into the instructions as unavailable with its fix.
- **Cost cap:** `model.respond` limits a monitor task to $0.10 (`bud_monitor_report_budget_microusd`, new config field, default 100000, bounds 1..1,000,000). When the cap is near, the loop tells the model to write the report with what it has and name what it could not check.
- **Instructions** add: the monitor's goals, the sources and their availability, the period covered (the 24 hours or since the previous report), the previous report (the latest `monitor_update` activity from this monitor, framed as inert data), and this required shape:
  - title line "<Bud name> — Daily update (<date>)"
  - "Covered: <period>"
  - "Confirmed" (figures and changes with comparisons, only from tool results)
  - "Interpretation" (clearly labelled)
  - "Needs attention"
  - "Next steps"
  - "Sources checked: … Could not check: …"
  - If nothing changed: a short status line instead.
- **Finish:** `finish(report)` is validated: it must name every unavailable or failed source under "Could not check". A code backstop appends any missing line (as in slice 2's `_with_missing_parts`, matched by source label). The report is saved as activity `monitor_update` (visible `workspace`) with the source refs. It does not post a chat reply, because it has no `reply_to` (Task 4 posts it to #general).
- **Out of budget:** if `model.respond` refuses because the team's budget is used up, the task completes with the notice text from the Global Constraints, posted by Task 4 the same way. No further spend.

- [ ] **Step 1:** Write failing tests with the scripted model:
  - `test_monitor_task_skips_fit_and_gets_only_read_tools`
  - `test_report_has_required_sections_and_only_tool_figures`
  - `test_unavailable_source_is_named_under_could_not_check`
  - `test_previous_report_is_in_instructions_as_inert_data`
  - `test_nothing_changed_gives_short_status`
  - `test_report_cost_cap_is_applied_and_report_still_finishes`
  - `test_out_of_budget_completes_with_notice`
  - `test_monitor_records_monitor_update_activity_once_on_resume`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full backend suite → no new failures.
- [ ] **Step 5:** Commit `Write grounded daily reports with a cost cap`.

### Task 4: Posting the report into #general

**Files (desktop worktree):**
- Create: `supabase/migrations/202612070001_bud_monitor_reports.sql`, SQL test in `supabase/tests/`. Build credential-looking text at runtime. Wire it like the earlier SQL tests.

**Files (backend worktree):**
- Modify: `aedrova_site/bud_tasks/authority.py`, `aedrova_site/bud_tasks/loop.py`
- Test: `tests/test_bud_authority.py`, `tests/test_bud_loop_monitor.py`

**Interfaces:**
- **SQL.** Security definer, `search_path=''`, revoked from public/anon/authenticated, granted only to `aedrova_website` (guarded by the pg_roles check, as in 202612050001).
  - Table `public.bud_monitor_reports(reply_id uuid primary key references agent_reply_history, dot_id, created_at)` with RLS on, no grants.
  - A function `aedrova_private.is_bud_monitor_report(p_reply uuid)` and an altered `agent_reply_history_read` policy so a shared reply with no prompt is readable by channel members when it is a monitor report (follow exactly how `202612040001_bud_introductions.sql` did it for introductions; read it first).
  - `public.post_bud_monitor_report(p_id uuid, p_workspace uuid, p_dot uuid, p_owner uuid, p_body text, p_avatar jsonb) returns uuid`:
    - Checks the owner's membership and that the Bud belongs to the workspace and isn't deleted.
    - Finds the workspace's `general` channel (error code if missing).
    - Inserts the shared `agent_reply_history` row. Its author is the owner, the agent name is the Bud's name, and it has no prompt.
    - Records the `bud_monitor_reports` row and wakes channel peers like `post_bud_introduction`.
    - Idempotent by `p_id`. A reuse with a different body is refused (23505, as in `post_bud_task_reply`).
    - The body is 1–8000 characters, with the credential filter.
- **Python.** `Authority.post_monitor_report(task, body) -> str` uses `reply_id = uuid5(monitor-report namespace, task id)`, so a crash and resume reposts to the same id. It maps the refusals to plain messages (not a member, Bud missing, no general channel, already posted differently).
- **Loop.** A monitor task's finish calls `post_monitor_report`. A repeat after a crash is a no-op. `ALREADY_POSTED` with the same body completes. A "no general channel" refusal fails the task with a plain message.

- [ ] **Step 1:** Write failing tests:
  - SQL: member and Bud checks, `general` channel lookup, idempotent id, different body refused, credential refused, wrong workspace refused, grant only to `aedrova_website`.
  - Python:
    - `test_post_monitor_report_is_idempotent`
    - `test_monitor_finish_posts_to_general_once_after_crash`
    - `test_missing_general_channel_fails_plainly`
- [ ] **Step 2:** Run → FAIL (Python tests; the SQL test runs in CI only if Node 20+ is missing, and the report says so).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run backend tests and the desktop `tests/test_database_coverage.py` and `tests/test_repository_snapshot_safe.py` → PASS.
- [ ] **Step 5:** Commit in each repo: `Post Bud daily reports into #general`.

### Task 5: Monitor API

**Files:**
- Create: `aedrova_site/bud_tasks/monitor_api.py`; install it from `aedrova_site/bud_tasks/api.py`.
- Test: `tests/test_bud_monitor_api.py`

**Interfaces:**
- All routes require auth and membership, are rate-limited, return the same 404 as an unknown route when the flag is off, and take strict Pydantic bodies:
  - `POST /api/buds/monitors` `{workspace, dot, goals, sources: [{provider, resource}], local_time, tz, days}`. It validates the sources against the caller's current connections for that Bud. It stores the caller's billing workspace.
  - `GET /api/buds/monitors?workspace&dot?`: the caller's own monitors; owners and admins see all.
  - `PATCH /api/buds/monitors/{id}`: any of goals, sources, local_time, tz, days, enabled. Recomputes `next_run`. Re-enabling clears `paused_reason`.
  - `DELETE /api/buds/monitors/{id}`: cancels its waiting task.
  - `POST /api/buds/monitors/{id}/run`: "Run it now", 3 per hour. It creates a task with `run_key = f"{id}:manual:{timestamp}"`. It doesn't consume the day's scheduled run.
- Response fields: id, dot, goals, sources (with each source's availability), days, local_time, tz, enabled, next_run (ISO UTC), last_status, last_task_state, paused_reason.
- Visibility: owner, or workspace owner/admin. Others get 404.

- [ ] **Step 1:** Write failing tests:
  - `test_create_validates_time_tz_sources`
  - `test_member_cannot_see_others_monitors`
  - `test_admin_sees_and_disables`
  - `test_patch_recomputes_next_run_for_new_tz`
  - `test_delete_cancels_waiting_task`
  - `test_run_now_is_rate_limited_and_keeps_daily_slot`
  - `test_flag_off_404`
  - `test_goals_credentials_rejected`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full backend suite → no new failures.
- [ ] **Step 5:** Commit `Add the Bud monitor API`.

### Task 6: Interactive clock time picker (desktop)

**Files:**
- Create: `src/aedrova/desktop/clock_picker.py`
- Test: `tests/test_clock_picker.py`

**Interfaces:**
- `class ClockPicker(QWidget)` with:
  - `time() -> QTime`, `setTime(QTime)`, signal `timeChanged(QTime)`
  - `timezone() -> str`, `setTimezone(str)`, signal `timezoneChanged(str)`
- **Look:** an analog face painted with QPainter in the Aedrova design language (use the existing theme colours and fonts, light and dark). The hour and minute hands are draggable, and clicking a point on the face sets the hand nearest to it. A visible digital preview ("9:30 AM"), an AM/PM toggle, and a small timezone selector (defaulting to the system timezone, with a searchable list of IANA names).
- **Interaction:**
  - Dragging is smooth, with clear visual feedback: the active hand highlights while it's held, and the minute snaps to 5 by default and to 1 while Shift is held.
  - The hour hand moves with the minutes as it does on a real clock.
  - Moving the minute hand past 12 does not change the hour.
- **Accessible alternatives:**
  - Arrow keys change the focused part (hour or minute).
  - Typing digits sets the time in the digital field.
  - Accessible names and a live description ("Daily update time: 9:30 AM, Pacific Time").
  - The widget never relies on pointer input alone.
- **Motion:** no decorative animation. The hands follow the pointer directly, and releasing doesn't bounce.

- [ ] **Step 1:** Write failing tests (offscreen):
  - `test_click_sets_nearest_hand`
  - `test_drag_minute_snaps_to_five_and_shift_to_one`
  - `test_hour_hand_follows_minutes`
  - `test_am_pm_toggle_changes_time_not_clock_position`
  - `test_keyboard_arrows_and_typed_digits`
  - `test_digital_preview_and_accessible_description`
  - `test_default_timezone_is_system_and_can_change`
  - `test_paints_in_light_and_dark_without_error`
- [ ] **Step 2:** Run `QT_QPA_PLATFORM=offscreen uv run pytest -q tests/test_clock_picker.py` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full desktop suite offscreen → no new failures.
- [ ] **Step 5:** Commit `Add an interactive clock time picker`.

### Task 7: "Daily update" dialog and client (desktop)

**Files:**
- Create: `src/aedrova/dots/monitors.py`, `src/aedrova/desktop/bud_monitor_dialog.py`
- Modify: `src/aedrova/desktop/bud_chat.py` (an entry point)
- Test: `tests/test_bud_monitor_dialog.py`, `tests/test_bud_monitors_client.py`

**Interfaces:**
- `MonitorClient(bud_client)`: `listing(workspace, dot)`, `create(...)`, `update(id, **fields)`, `delete(id)`, `run_now(id)`, with the same error handling as `TaskClient`.
- **Entry point:** a "Daily update" action in the Bud chat header (existing header action pattern). It's only shown when `TaskClient.enabled()` is true.
- **Dialog (`BudMonitorDialog`):** progressive and simple.
  - A switch: "Post a daily update in #general".
  - A line "What should <Bud> watch?" (goals, up to 500 characters).
  - The Bud's connected apps as checkable rows, with any blocked ones greyed out and a plain reason ("Reconnect to include it").
  - The `ClockPicker` for the time, with weekdays or daily.
  - A status block: next run (in local time), last update (state and when), and any paused reason with a "Turn back on" button.
  - Buttons: Save, "Run it now" (shows "Running…" until the server says done, then "Posted in #general" or the reason), and "Stop updates".
- The dialog reads and writes only through the server, so changes persist across sessions and devices. It never keeps its own schedule.
- Copy per `.cursor/rules/product-writing.mdc`. No decorative indicators. Every button works.

- [ ] **Step 1:** Write failing tests:
  - client: paths and bodies
  - dialog:
    - `test_dialog_loads_existing_monitor_into_controls`
    - `test_save_sends_goals_sources_time_tz_days`
    - `test_blocked_source_row_is_disabled_with_reason`
    - `test_paused_monitor_shows_reason_and_turn_back_on`
    - `test_run_now_shows_state_until_done`
    - `test_stop_updates_disables`
    - `test_entry_hidden_when_tasks_off`
    - `test_server_error_shown_plainly`
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the full desktop suite offscreen → no new failures.
- [ ] **Step 5:** Commit `Add the Daily update dialog for Buds`.

### Task 8: Scenario E and failure paths

**Files:**
- Create: `tests/test_bud_scenarios_slice3.py` (backend)

**Interfaces:**
- Same style as slice 1 and 2 scenarios: the real worker `run_once`, scheduler, store, activity and registry with MockTransport providers, a scripted model, and the authority fake whose `post_monitor_report` records posts.

- [ ] **Step 1: Write the scenarios.**
  - **E (Finance daily update):**
    - A monitor is created through the API (Stripe source, 09:00 America/Los_Angeles, weekdays) and persists.
    - Advance the clock to the scheduled time. No client or desktop object exists.
    - `run_once` creates one task, the loop calls `stripe.revenue` over MockTransport, and the report is posted once to #general.
    - Assert the exact report text contains only fixture-derived figures, the period covered, "Confirmed" and "Interpretation" sections, and a `monitor_update` activity row.
    - A second worker ticking in the same minute creates no second task and no second post.
    - The next day's report compares with the previous one (instructions contain it).
  - **Failure variants:**
    - Stripe returns 403 → the report is still posted and names Stripe under "Could not check".
    - A disconnected source → named as unavailable with its fix.
    - The AI budget is out → the short notice is posted and nothing else is spent.
    - The creator is removed from the workspace → the monitor pauses with the reason and posts nothing.
    - A crash after posting → resume doesn't post again.
    - The timezone is changed after the run → today's run isn't repeated and the next run time is right.
    - A daylight-saving gap day runs once.
- [ ] **Step 2: Mutation check.** Break each matching guard (claim_run exclusivity, the idempotent post id, the `Could not check` backstop, the pause on lost membership) and watch its scenario fail. Restore the guard and record the result. Don't commit the breakage.
- [ ] **Step 3:** Fix any gaps in the owning module, failing test first.
- [ ] **Step 4:** Run the full backend and desktop suites → PASS (except known flakes).
- [ ] **Step 5:** Commit `Add autonomous Bud scenario E`.

---

## After the last task

1. Whole-branch review of both repos on the most capable model.
2. One fix wave, then one scoped re-review.
3. Write the decision log to `docs/superpowers/plans/2026-12-07-autonomous-buds-slice-3-ledger.md`.
4. Owner actions:
   - Apply migration `202612070001` after `202612060001`.
   - No new provider permissions are needed.
