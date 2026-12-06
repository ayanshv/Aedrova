# Autonomous Buds slice 1: decisions and deferred items

Record of the execution of `2026-12-05-autonomous-buds-slice-1.md` (built 2026-12-05/06).
Backend branch `codex/autonomous-buds` in Aedrova_site (6846e56..ab6cdd4); desktop branch `codex/autonomous-buds` (f37db2f..a0b9a01).

## Decisions made during execution

- | T1 self | cancel(task_id,user) vs test "user and is_admin" | Ruling: `cancel(task_id, user, *, is_admin=False)` — test text is more specific — cheap to change |
- | T1↔T9 | decide() approver check | Ruling: store records decider only; approver rule enforced in API via Authority.can_approve (T6) — store stays dumb — if wrong, API test catches |
- | T3↔T4/T5 | Tool.run(client,...) | Ruling: `client` is an httpx.Client the registry builds per call with the injectable transport from BudConnections — matches existing transport injection pattern |
- | T8 self | profiles roles list | Ruling: implementer reads actual role keys in desktop `src/aedrova/dots/roles.py`; plan list is indicative — no cost |
- Task 1: Ruling: extra columns lease_owner/billing_workspace/timestamps accepted — needed by lease and accounting — low cost
- Task 1: Ruling: listing returns caller's tasks; T9 admin view must pass user=None/all — spec says admins see all — fix in T9
- Task 1: Ruling: LookupError → 404 in T9 API
- Task 1: Ruling: Postgres branches untested locally — carry to final review / live check — risk: lease bug on prod
- Task 2: Ruling: plan said plainto_tsquery (AND) — spec §4 needs best matches for full request text → OR query ranked by matched words, stopwords/short words dropped — cost if wrong: noisier matches, capped by limit
- Task 3: Ruling: multi-resource fixed in T3 now (cheapest; registry owns it) — resource enum from rows, validated in resolve
- Task 3: Ruling: Important 3 carried to T4/T5 — every provider with a write tool must capture scopes on its connect path + guard test
- Task 4: Ruling: GitHub App / Notion grant permissions via provider app config, not per-token scopes → when a connection is made while the provider's write capability is on, store synthetic scope "aedrova:write"; write tools require it; a provider 403 at run maps to blocked "Reconnect <P> to allow actions" — cost if wrong: a user with an old app install sees write tools until first 403
- Task 4: Ruling: when a provider's write flag is off, its write tools are not offered and do not trigger "reconnect" (listing actions "none" for write; blocked reason "not available yet", no reconnect fix) — reconnecting would not help — cost: none
- Task 4: Ruling: GitHub find lists newest 50 (search index lags) and Notion gray paragraph marker accepted — spec intent (no duplicates) kept; limit: very old crashes past 50 items not found
- Task 5: Ruling: Stripe (Stripe App) and Vercel (integration) get write flags + synthetic aedrova:write like GitHub/Notion; Buffer and Figma use real scopes (Figma file_comments:write; widen token() read-only guard); Instagram/TikTok publish are a "pending review" state: listed in blocked with "Publishing needs <P> app review (in progress)" but never make actions() return "reconnect" — brief wants them visible; reconnect wouldn't help
- Task 5: Ruling: Figma needs file_comments:read too (verify/find) — accepted, deviation from my earlier ruling
- Task 5: Ruling: Figma must also get a write flag (AEDROVA_FIGMA_BUD_WRITES) so existing connections don't show "reconnect" before the owner enables the scopes in the Figma app — same reasoning as T4 flag ruling
- Task 5: Ruling: Buffer drafts without marker/find accepted — a crash can leave a duplicate unpublished draft (not public); publish stays consequential
- Task 5: Ruling: Buffer publish uses status read-before-act instead of find — accepted (publish is idempotent by post state)
- Task 6: Ruling: post_bud_task_reply takes explicit p_reply_to (the question id the desktop saved); TaskStore/API carry reply_to (T9 accepts optional `question`; T11 passes it) — "latest unanswered" can attach to the wrong question — cost: signature change now, cheap
- Task 6: Ruling: tasks without a question (monitor/handoff/delegation, slices 2-3) get their own posting RPCs later; slice 1 chat tasks always have a question
- Task 6: Ruling: can_approve requiring assigner still a member accepted (a removed assigner shouldn't approve)
- Task 7: Ruling: one run per active stretch, not per task — BudModel exposes close(task) which ends the run; loop calls it whenever a task leaves running (approval, blocked, terminal); next respond() opens a new run with request_id f"{task_id}:{attempt}" — avoids 2h expiry and holding concurrency slots — cost: extra run rows
- Task 7: Ruling: after a failed call the request hash must differ on retry (include a per-call sequence number in the fingerprint) so reserve doesn't refuse an honest retry
- Task 7: Ruling: default per-task budget raised to $0.50 (bound 1..5,000,000) — $0.20 allowed ~2 calls with worst-case reservations — cost: a runaway task spends up to $0.50 of a $5 team month
- Task 8: Ruling: narrower blocking (only membership/token/Reconnect block; other refusals go back to the model) accepted — closer to spec intent
- Task 8: Ruling: "AI service unavailable" must not fail the task: loop leaves it leasable for the worker to retry with backoff (bounded attempts, then failed) — transient outages shouldn't kill user tasks — cost: small loop change
- Task 8: Ruling: personality in backend instructions deferred to slice 4 (profile work); all-private activity for chat tasks accepted for slice 1
- Task 9: Ruling: admin can't approve after assigner leaves — accepted; the task blocks at the authority check anyway
- Task 10: Ruling: the web service must also carry AEDROVA_BUD_TASKS_ENABLED (default "false") in render.yaml, since the task API checks it — owner flips both together — cost: one env line
- Task 10: Ruling: attempts resets on request_approval and defer — accepted; approvals are normal resumes, transient retries have their own 3-outage cap in the loop
- Task 11: Ruling: blocked is terminal for the chat view in slice 1 (re-enable composer, keep reason visible) — no unblock flow exists yet
- Task 11: Ruling: >4000-char questions use the old path — accepted for now
- Task 12: Ruling: private-channel builds visible to requester only — accepted (privacy-safe; channel visibility later)
- Task 13: Ruling: Scenario A (spec) needs real revenue change → add Stripe read tool(s) over a period (balance_transactions list, paginated, summed per currency and type) and update scenario A to compute the 30-day change vs previous 30 days; Stripe App manifest gets the needed read permission (owner publishes) — spec §Scenario A requires it — cost: one more owner permission
- Task 13: fix 770306c stripe.revenue read (916 passed); Ruling: no new manifest permission — balance_read covers balance_transactions; accepted
- Final: Ruling: worker with flag off idles until SIGTERM (not exit) — avoids restart loop — cost: a starter worker idles if created before enabling
- Final: Ruling: parked — "blocked is re-askable could duplicate writes" — blocked is not leasable, so a blocked task never resumes on its own in slice 1; revisit with the slice 2 unblock flow — cost if wrong: duplicate low-risk writes after an unblock

## Deferred minor findings

- Task 1: minor (deferred): start_step allows terminal tasks
- Task 1: minor (deferred): request_approval doesn't validate step_seq
- Task 1: minor (deferred): stale lease on awaiting_approval/blocked
- Task 1: minor (deferred): clock_ref monkey-attribute in tests
- Task 1: minor (deferred): no tests for lease clear on terminal / cancel cancelling approvals
- Task 1: minor (deferred): no opt-in Postgres concurrent lease test
- Task 1: minor (deferred): renew checks owner only, not lease_until>=now
- Task 2: minor (deferred→folded into round 1): user None visibility, ensure_ascii, distinct advisory lock key, refs credential test
- Task 2: minor (deferred): clock_ref monkey-attribute in fixture; details JSON keys searchable
- Task 2: minor (deferred): Postgres ts_rank approximates matched-word count; dialects differ token vs substring; SQLite score scan unindexed
- Task 3: minor (deferred): scopes string normalization (folded into round 1); non-str scope→[] silently; refresh keeps old scopes; maximum on non-numbers
- Task 3: minor (deferred, final review should consider fixing): reads._mode rebuilds oauth arg from bound row — double decrypt, possibly stale Vercel envelope after refresh; prefer oauth from access() return
- Task 4: minor (deferred): notion find_marked result not checked with _inside (marker collision only)
- Task 4: minor (deferred): find recency limits (GitHub 50, Notion 20); append verify may give up on >4000-block pages; create_row untested live; date compare by day
- Task 5: minor (deferred): existing Buffer rows show reconnect until reconnected (owner notice); descriptor text still "Read-only" for Figma/Stripe/Vercel (UI, slice 4)
- Task 5: minor (deferred): no invoice find-miss test; Teamed wrappers positional-only (T8 must call find positionally)
- Task 6: minor (deferred): retry after Bud deletion fails 42501 (acceptable); bodies trimmed; fake doesn't model conflicts
- Task 6: minor (deferred): migration uses create function (not replace) — fine only while unapplied; SQL test never run locally (CI)
- Task 7: minor (deferred): no token-count fallback for context check; malformed usage on completed charges full silently
- Task 7: minor (deferred): deadline leaves non-daemon worker thread until httpx timeout; _run race fallback assumes Denied on duplicate key
- Task 8: minor (deferred): uncertain write + find miss could allow a model-driven repeat under a new key; no personality in backend instructions
- Task 8: minor (deferred, final review should fix): encrypted_content exclusion applies at any depth (limit to reasoning items); `</activity>` in summaries not escaped; retry_after not cleared; RETRY_BACKOFF[2] unused comment; duplicate task_completed activity possible on crash between reply and completion
- Task 9: minor (deferred): outsider gets 403 vs 404 (existence leak, random uuids); POST /api/activity credential check (Activity.record already checks per T2 — verify); plan/error exposed raw; admin checks 500 on SQLite with flag on; missing tests (approve cancelled task, other-workspace admin, cancel Denied path)
- Task 10: minor (deferred): intermittent full-suite hang seen at test_public_pages_and_local_assets_render[/onboarding] (pre-existing, not reproduced)
- Task 10: minor (deferred): rare loop (outage→answer→process death each cycle) resets counters; close by not resetting unavailable until a later successful save
- Task 11: minor (deferred): ServiceRefused not picklable; first retry 4s not 2s; "<Bud> is thinking…" clear untested
- Task 12: minor (deferred): cancel-on-switch posts start without finish; resumed build re-posts start; planning failure posts nothing
- Task 12: minor (deferred): cancel() with job None leaves activity open; generic ?token= not redacted (server backstop); dead server delays serial posts 15s each; quit may wait 15–30s
- Task 13: minor (deferred): revenue excludes disputes/Connect fees/adjustments (counted only)
- Task 13: minor (deferred): cap note wording when empty page has_more
- Final: minor (deferred): 2xx empty body on write now UNCONFIRMED; features-check failure skips build activity; admin reopen 50-task window shared

## Carried notes between tasks

- Task 1: Ruling: Postgres branches untested locally — carry to final review / live check — risk: lease bug on prod
- Task 1: carry: worker (T8/T10) MUST always pass worker_id= to transition/start_step/finish_step/request_approval, else fencing is off
- Task 3: carry→T8: read tools' run takes keyword extras connections=, oauth=; web-search grants need session/run_token in oauth
- Task 3: carry→T4/T5: only generic OAuth path saves scopes (Buffer/Stripe/Instagram/Vercel need it); token() read-only scope guard for figma/supabase/tiktok must be widened for write scopes
- Task 5: carry→T8: find(client, token, resource, key, input=None); refund find needs input — on resume the loop needs the step's validated input → T8 must persist step input JSON (credential-filtered) since T1 stores only input_hash
- Task 6: Ruling: post_bud_task_reply takes explicit p_reply_to (the question id the desktop saved); TaskStore/API carry reply_to (T9 accepts optional `question`; T11 passes it) — "latest unanswered" can attach to the wrong question — cost: signature change now, cheap
- Task 6: carry→T11: pass saved question id as reply_to; T8: tasks without reply_to must not attempt post_reply (origin chat only in slice 1)
- Task 8: carry→T10: run_task returns completed/failed/blocked/awaiting_approval/retry/cancelled; see report for worker call
- Task 9: carry→T11: POST /api/buds/tasks requires `question`; see report for shapes
- Task 10: Ruling: the web service must also carry AEDROVA_BUD_TASKS_ENABLED (default "false") in render.yaml, since the task API checks it — owner flips both together — cost: one env line
