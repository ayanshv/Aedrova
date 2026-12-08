# Autonomous Buds slice 3: decisions and deferred items

Record of the execution of `2026-12-07-autonomous-buds-slice-3.md`.
Backend branch `codex/bud-tasks-3` (f7ceb3e..c4eb0b5, stacked on `codex/bud-tasks-2`); desktop branch `codex/autonomous-buds-3` (stacked on `codex/autonomous-buds-2`).

## Owner decisions (2026-12-07)

- Each daily report may spend at most $0.10; if it needs more it posts a shorter report naming what it could not check.
- Out of AI budget on the day: post a short notice in #general and spend nothing else.
- Clock review: hands off the numerals, same zone field in both themes, "9:30" spacing fixed before the dialog.

## Decisions made during execution

- | T3 vs slice 2 | slice 2 ruled "every task must assess" | Ruling: monitor tasks are explicitly exempt (plan says so) — cost: none |
- | T2 self | task_assigned activity visibility for monitor tasks | Ruling: monitor tasks record activity visible to workspace only for monitor_update; task lifecycle rows stay private to the creator |
- | T4 | RLS change for prompt-less shared replies | Ruling: follow 202612040001 pattern exactly; only monitor reports, via bud_monitor_reports |
- Task 1: Ruling: create requires billing_workspace; advance has optional status/local_date/task_id — accepted
- Task 1: Ruling: a day swallowed whole by a DST gap (Samoa 2011) has no run — accepted, rare
- Task 2: Ruling: a brief DB/authority error while handling a due run drops that day's update (last_status "failed") because advance always runs — avoids a stuck queue; the user can use "Run it now" — cost: one missed report on a transient error
- Task 3: Ruling: $0.10 cap is tight because each call reserves ~$0.06–0.08 worst case (4000 output tokens) → monitor tasks use max_output_tokens 1500 (reports are short) so ~3–4 calls fit — fix in review round
- Task 3: Ruling: hitting max_steps on a monitor task writes the code-built partial report instead of failing — fix in review round
- Task 3: Ruling: budget-out detection by message prefix is brittle → expose a typed BudgetExhausted(Denied) from store/budgets and match on the class — fix in review round
- Task 3: Ruling: "Not enough included AI remains for this request" (one big request, allowance remains) is NOT a limit-reached notice — treat as near-cap → write partial report; BudgetExhausted only for team/period limits
- Task 3: fix 19fea18 (1412 passed). Ruling: figure check is approximate (derived figures ≤10 or equal to a tool figure/difference can slip through) — accepted for beta, instructions + check cover the main risk; revisit with live reports
- Task 3: Ruling: never edit the report body — after one send-back, leave unconfirmed figures in place and append "Note: could not be confirmed against your apps: <figures>"; check only money/percent/magnitude-suffix figures (not dates, times, small integers); derived figures only from pairs within the same tool output; add "copy figures exactly as the tool returned them" — cost: some invented small numbers are not checked
- Task 3: Ruling: the figure check verifies amounts, not direction (a $20 loss written as a gain still passes) — accepted for beta; direction comes from the model reading the data; revisit with live reports — cost: a wrong-direction word can slip through
- Task 4: Ruling: migration ordering — 202612040001 (introductions, from the Dec 4 onboarding branch) must be applied BEFORE 202612070001, or its policy alter drops the monitor clause; carry→merge of the Dec 4 onboarding: make that migration also include the monitor clause or re-apply ours after — owner action noted
- Task 4: Ruling: avatar sent as {} (no backend avatar helper); desktop rendering of prompt-less shared replies unverified → check in slice 3 desktop work/live
- Task 4: Ruling: I2 is handled at merge of the Dec 4 onboarding work (not editable here: untracked owner file) — owner action: apply 202612040001 BEFORE 202612070001; when the Dec 4 branch is merged, add `or aedrova_private.is_bud_monitor_report(id)` (guarded by to_regprocedure) to its policy
- Task 5: Ruling: "Run it now" must work while a monitor is off (people test before enabling): the loop exempts run keys containing ":manual:" from the disabled check (a paused monitor, i.e. creator gone, still refuses) and the API allows it — fix in review round
- Task 5: Ruling: one monitor per (Bud, owner) needs a unique index, not API-only — fix in review round; PATCH field edits + enable change in ONE transaction — fix in review round
- Task 5: Ruling: run-now caps: per-user 3/hour AND per-monitor 3/hour AND per-workspace 20/hour — cost cap on admin abuse
- Task 7: Ruling: monitor API should return `owner` (user id) and `mine` boolean so an admin can't open a teammate's daily update by mistake; dialog shows "Set up by <name>" for others' and edits only when allowed — fix in review round (backend + desktop)
- Task 7: Ruling: dialog should show the last update's date: API returns last_local_date — fix in review round
- Task 7: Ruling: for another person's daily update an admin sees a read-only summary labelled "Set up by a teammate" with "Stop updates" only (no user-name lookup exists server-side); their own is a normal form
- Task 8: Ruling: weekday monitors must cover since the previous report, not only 24 hours — the 24h cap leaves Friday afternoon/weekend out of Monday's report; period cap raised to 4 days (still states what's left out) — fix in final wave
- Task 8: Ruling: no separate per-task reviewer for Task 8 (tests-only task with mutation checks); the final whole-branch review covers it — cost: one fewer gate
- Final: Ruling: item 4 (edit 202612040001 on codex/premium-design) is the owner's branch — NOT touched; reported to the owner as a merge-time action; apply 040001 before 070001
- Final: Ruling: admins may only disable or delete a teammate's monitor (API returns 403 for other edits) — desktop already matches

## Deferred minor findings

- Task 1: minor (deferred): Postgres claim_run EXISTS not row-locked (FOR SHARE would close a narrow race with pause/disable); advance moves disabled monitors' next_run (harmless)
- Task 2: minor (deferred → final wave): advance should clear last_task when a status is written without a task_id; skip check should happen after claim_run (6h-edge race: task + skipped note); record_run failure leaves last_* silent
- Task 3: minor (deferred): figure check verifies amounts not direction; lowercase m/b suffix read as million/billion; multiply-escaped JSON strings not unwrapped
- Task 4: minor (deferred): non-refusal DB error on post fails the task without retry; avatar {} unverified in desktop; SQL test CI-only
- Task 5: minor (deferred): run-now takes rate slots before refusals; duplicates block the unique index until cleaned (owner note: only a startup warning); existing() not scoped by workspace (uuids)
- Task 6: minor (deferred): typing commits per keystroke (transient times emitted; Task 7 saves on accept); Shift mid-drag doesn't re-snap; inline QSize import / unused hand_width; face has no slider role (fields are the accessible path)
- Task 7: minor (deferred): teammate state leaves empty space at the fixed dialog size; an admin can only stop (not re-enable) a teammate's daily update
- Final: minor (deferred): an admin can still "Run it now" on a teammate's daily update (posts as the owner) — owner decision pending; a worker dying after advance still loses that day; commit 2c2f022 reflowed ~30 unrelated files (whitespace only); owner losing access after the post leaves no monitor_update row

## Carried notes

- Task 1: carry→T2: always call advance(expected=...) in a finally, including after a lost claim
- Task 1: fix f6b45e3 (1370 passed); carry→T2: advance(expected=monitor['next_run'])
- Task 2: carry→T5: delete route must call TaskStore.cancel_monitor_tasks(monitor_id) after MonitorStore.delete; MonitorStore.record_run added
- Task 4: Ruling: migration ordering — 202612040001 (introductions, from the Dec 4 onboarding branch) must be applied BEFORE 202612070001, or its policy alter drops the monitor clause; carry→merge of the Dec 4 onboarding: make that migration also include the monitor clause or re-apply ours after — owner action noted
- Task 5: carry→T7: desktop renders goals/resources as plain text
- Task 5: fix 52e1eff (1459 passed); carry→T7: run-now allowed when off; non-members get 404
- Task 6: carry→T7: save on accept not on every timeChanged; choose initial focus (not the hour field lighting the hand); minute hand/numeral/zone field/colon fixes done
