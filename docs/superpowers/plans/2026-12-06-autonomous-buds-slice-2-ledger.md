# Autonomous Buds slice 2: decisions and deferred items

Record of the execution of `2026-12-06-autonomous-buds-slice-2.md`.
Backend branch `codex/bud-tasks-2` (68e7166..f7ceb3e, stacked on `codex/bud-tasks`); desktop branch `codex/autonomous-buds-2` (b64ae51..b6a4f0e, stacked on `codex/autonomous-buds`).

## Owner decisions (2026-12-06)

- Delegation asks once: one Approve starts all parts; rejecting continues alone.
- Main-agent hand-off is a "Build with Aedrova" button; it never starts a build by itself.

## Decisions made during execution

- | T3 self | slice 1 loop tests start with app tools; assess-first breaks their scripts | Ruling: update slice-1 scripts to call assess(best_fit) first (plan says so) — cost: test churn only |
- | T2 self | claim_topic released on terminal | Ruling: unique partial index (Postgres) where state not terminal; SQLite transactional check — as planned |
- | T3 duplicate | duplicate topic replies + handoff target = holder Bud | Ruling: if the holder is the same Bud, no handoff button (note only) |
- Task 2: implementer DONE 5bcbf17 (1295 passed); Ruling: children ordered by created,id — acceptable (parts created in one tx in list order)
- Task 3: Ruling: duplicate topic held by another person's task says "a teammate's task" (no title) — their task may be private — cost: less specific reply
- Task 3: Ruling: remove the "legacy task" branch entirely — slice 1 never shipped, so no pre-assess tasks exist — simplest fix for the Critical — cost: none
- Task 3: Ruling: assess counts as a step (documented)
- Task 4: Ruling: delegate approval id = uuid5(task id) (API needs uuid) — stable across resume — accepted
- Task 4: Ruling: parts don't treat parent/sibling topics as duplicates — otherwise every part stops as "already handled" — accepted
- Task 4: Ruling: parts record part_done not task_completed; the parent's task_completed covers the whole — accepted
- Task 4: Ruling: delegation budget — each part capped at half the per-task budget ($0.25 by default) so one delegation ≤ parent $0.50 + 4×$0.25 — beta teams have $5/month — fix in final wave — cost if wrong: parts stop early on big research
- Task 5: fix 646cf14 (1327 passed). Ruling: stable part order (sequence column) → final wave, desktop shows parts in proposed order
- Task 6: Ruling: after reopening the chat, the latest completed task's hand-off button must come back (reattach also shows hand-off for a finished task of the latest answered question) — otherwise closing the chat loses the one-click handoff — fix in review round
- Final: Ruling: surface the first pending part approval in the parent's detail (existing card + decide route work for it) rather than blocking parts — keeps one place to approve — cost: slightly longer wait for users who ignore the card

## Deferred minor findings

- Task 1: minor (deferred): fake bud_task_authority returns deleted Buds
- Task 1: minor (deferred): fullwidth look-alike punctuation not stripped (cosmetic)
- Task 2: minor (deferred): blocked→planning/running still allowed in transitions; any future unblock path must re-claim topic and handle an already-woken parent; Postgres SQL unrun (staging)
- Task 3: minor (deferred): activity key not namespaced by workspace (task uuid makes it unique today); record() returns values even when skipped; duplicate-path resume after holder ends leaves inconsistent fit/topic; removed target Bud fallback names Aedrova
- Task 4: minor (deferred → final wave): backstop name match substring/“Al” issue; topic-exemption tests (positive + unrelated negative); _ask_delegate return clarity; part_done not counted as task_completed (note for metrics)
- Task 6: minor (deferred): Ask <Bud> discards a draft in the closing chat
- Task 6: minor (deferred): hung task listing keeps composer disabled until 30s timeout; first listing match used (confirm newest-first); one extra listing request per reopen
- Task 7: minor (deferred): scenario D cites parts regardless of order (part order unstable → sequence column in final wave)
- Task 7: minor (deferred): Scenario B "Marketing" substring check weak; hand_to names role labels not ids ("if present in the team list"); duplicate test not two real concurrent workers
- Final: minor (deferred): model.py comment says a split "cannot multiply the spend" but worst case is parent full + 4 halves (~3x one task) — reword or cap the parts' total; half-budget check could also test origin==delegation; decide on a part approval returns the part's detail (other clients must poll the parent)

## Carried notes

- Task 2: carry→T3/T4: column is children_ended (not success count); SETTLED includes blocked
- Task 3: carry→T4: hook _Run._collaborative_functions() + delegate branch in _handle
