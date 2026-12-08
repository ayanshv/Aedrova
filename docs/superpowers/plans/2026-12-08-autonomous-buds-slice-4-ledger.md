# Autonomous Buds slice 4: decision log

Plan: `docs/superpowers/plans/2026-12-08-autonomous-buds-slice-4.md`.
Spec: `docs/superpowers/specs/2026-12-05-autonomous-buds-design.md` (§6 computer use, §8 profiles and onboarding).

The slice stacks on slice 3. `codex/premium-design` is not merged, by owner decision. The Work step ships on its own; see the merge note.

Branches (local, not pushed):
- Backend `codex/bud-tasks-4`, from `c4eb0b5` to `dd1563e`.
- Desktop `codex/autonomous-buds-4`, from `893a2fa` to `99b73f6`, plus this ledger.

Tasks 2 and 3, and part of 4, were built by Codex during a handover. They were checked afterwards: both full suites passed, and the final review covered them.

## Tasks

| Task | Commits | Review |
|---|---|---|
| 1. Device steps and heartbeat (backend) | c39d14b, a5c9340 | Clean after 1 fix round |
| 2. Browser tool and `waiting_for_app` (backend) | 922af97 | Clean after 1 fix round (Codex) |
| 3. Desktop device worker and waiting state | desktop afe3601, backend b075f2d | Clean after 1 fix round (Codex) |
| 4. Bud profiles: responsibilities and working style (backend) | 74514b7, 112538b | Clean after 1 fix round |
| 5. Bud profile dialog (desktop) | fb1c908, 907ba42 | Clean, minor polish |
| 6. Work step for setup (desktop) | 6bacfee, 2b1fafa | Clean after 1 fix round |
| 7. Scenario G and working-style scenarios | backend 75ced65, desktop cbce344 | Tests only; mutation check caught every listed guard |
| Final fix wave | backend 9cc64aa, dd1563e; desktop 419adbf, 99b73f6 | Scoped re-review |

Final test counts:
- Backend: 1578 passed.
- Desktop: 2563 passed and 4 skipped, run offscreen.
- Ruff is clean on source and tests in both repos.

Not run:
- Live Postgres. The `SKIP LOCKED` claim path, the two-worker lease and the `ADD COLUMN` on an existing table were reasoned through, not executed.
- A real browser driven end to end by a live Bud.
- Any provider, migration or deployment.

## Rulings

- **Blocked tasks.** Steps of a `blocked` task stay claimable, because steps are only queued after the approval gates have passed. If this is wrong, a step could run while its task is blocked.
- **Browser approvals under "Ask before every change".** Click, type and press go through the normal approval flow. Plan line 35 and the profile copy promise "every change". The cost is extra approvals during browser work.
- **Working style is read at each write**, so a change made mid-task applies to the next write. It costs one indexed read per write.
- **Global radio button style.** The `QRadioButton` style in `theme.py` is global, next to the global checkbox style. A dialog-scoped style would leave future radio buttons nearly invisible in dark mode.
- **Daily update already set up.** In the Work step, a 409 on the daily update means it is already set up, because the save went through but its answer was lost. This stops a "Try again" loop.
- **Browser only for the open workspace.** The desktop heartbeat now names the workspace that is open, and the browser is offered only for tasks in that workspace. A heartbeat with no workspace, from older builds, still counts for every workspace. This is safe because claims are separately scoped to the person's own workspaces. Until both repos ship, older desktops keep the 10-minute "Couldn't reach your computer" failure.
- **New sites ask, even in Full access.** A Bud step asks before opening any site not yet approved, because the path or a subdomain can carry data out. A person's own browsing in Full access is unchanged. The cost is one prompt for each new site a Bud visits.
- **Uncertain browser interactions are never replayed** (Codex, Task 3). A click whose result was lost is reported as unconfirmed rather than repeated.
- **Owner decisions recorded by Codex:**
  - Bud pages are task-owned by default.
  - Using a page that is already open needs one-step consent.
  - Consequential actions need approval even in Full access.
  - Navigating revokes grants, and redirects need fresh permission.
- **Minor-only reviews.** Task 5's polish round and Task 7's test-only commits were reviewed within the final whole-branch review instead of separately.

## Deferred minors and known gaps

- **Device store:**
  - `enqueue` does not check the task is still open.
  - Workspace scans stop at 20 workspaces.
  - A step already claimed is not re-checked for membership until its lease ends.
  - There is no 253-character host-length check.
  - Sequence numbering can race.
- **Browser approvals:**
  - The approval preview for type and press does not show the text or key.
  - "Host last opened" can be stale after a back step or a redirect.
  - Under "Ask before every change", a click approved on the server can be asked again on the desktop.
  - The server preview's "Element: 12" means nothing to a person.
- **Desktop going offline:**
  - If the desktop goes offline after a browser click is approved, the click is answered "browser unavailable" and the person has to approve again.
  - If the browser feature is turned off on the desktop, the heartbeat stops, so the Bud says "Open Aedrova" even while Aedrova is open.
- **Ask before every change:**
  - `delegate` is not gated by this style. Its children follow their own Bud's style.
  - Under the default style, a low-risk write prompted by page text runs without approval, as designed. The framing of page text is the only guard in that case.
- **Profile API:**
  - With the feature flag off, a PUT with an invalid body returns 422 instead of 404, which matches the other Bud endpoints.
  - The profile's Work in progress list shows only the viewer's own tasks with that Bud. Showing every teammate's needs a per-Bud listing on the server.
- **Copy:**
  - The Daily update dialog (slice 3) can still show raw server text.
  - "The page took too long" is also used when the 120-second wait ran out on a person's local prompt.
- **Work step layout:** with "Yes" chosen, the clock makes the step scroll at normal onboarding heights. "No" is the default.

## Merge note and owner actions

See `docs/superpowers/notes/2026-12-08-work-step-merge-note.md`. Show the Work step between `intro_done` and `play_handoff` in the Dec 4 flow. Premium-design's `admin()` returns True before the member snapshot syncs.

- **Migrations:** slice 4 adds no new Supabase migration. The `bud_devices.workspace` column is added by the store at startup.
- **Migration order:**
  1. `202612050001`
  2. `202612060001`
  3. `202612040001`, if premium-design is merged
  4. `202612070001`

  Applying `202612070001` before `202612040001` hides daily reports.
- **Shipping:** the backend and desktop must ship together for the workspace-scoped heartbeat.
- **Still to do before enabling** `AEDROVA_BUD_TASKS_ENABLED`:
  - Create the Render worker and copy the web service's secrets to it.
  - Set the flag in `render.yaml`.
  - Set up each provider and its `AEDROVA_<P>_BUD_WRITES` flag.
  - Run a two-worker lease check on Postgres staging.
  - Push slices 2 to 4 and open stacked PRs.
