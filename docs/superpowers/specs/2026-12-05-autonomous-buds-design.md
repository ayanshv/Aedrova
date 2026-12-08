# Autonomous Buds: design

Date: 2026-12-05. Status: draft for owner approval.
Repos: desktop app (`Aedrova`) and backend (`Aedrova_site`).

## Intent

Buds stop being chat assistants that explain how to do things. A Bud takes a task, works in
the workspace's connected apps, keeps going when the desktop app is closed, tells the team what
it is doing, and hands work to a better-suited Bud or the main agent when that is the right
call. Assigning a task to a Bud should result in the work getting done.

## Goals

1. A Bud can use every app connected and authorized for it, through one tool registry, with
   real write actions, not only reads.
2. Tasks run on the server, survive app closes, deploys and retries, and never repeat an
   external action.
3. The main agent and every Bud share one workspace activity log. Before starting, an agent
   checks it for finished, running or similar work.
4. A Bud judges fit (best fit / capable / not suitable / collaborative), hands off with the
   context carried over, and coordinates child tasks across Buds.
5. Buds use the main agent's browser tools while the desktop app is open.
6. Monitoring Buds post a grounded daily report in #general at a time picked on a clock.
7. Onboarding and the Bud profile show responsibilities, apps, autonomy, monitoring and recent
   work, and all of it is editable.

## Non-goals

- No rewrite of the main build agent, the connector OAuth flows or the chat system.
- No server-side browser. Browser steps need the desktop app open (owner decision).
- No new chat UI. Buds work through the existing Bud chat, the conversation and #general.
- Mobile apps get Bud messages and reports as ordinary messages; task controls stay on
  desktop in this program.

## Anti-goals (would be a failure even if it "works")

- A Bud says it did something it did not verify.
- A Bud claims access to an app that is not connected, expired or missing a permission.
- A retry posts twice, charges twice or creates two issues.
- Spinners or progress that do not reflect a real step.
- Generic filler in daily reports, or metrics that no source returned.
- Data from one workspace or private conversation reaching another workspace or user.

## Owner decisions (2026-12-05)

- Background work runs on a new Render background worker. Jobs are queued in the existing
  backend database.
- Write actions for every connector we support: Notion, GitHub, Buffer and social, Stripe and
  the rest. Consequential actions (sending, publishing, deleting, money, access changes) ask
  for approval unless the Bud's policy allows them.
- Computer use: desktop only. A step that needs the browser waits for the app to open.
- Delivered in slices, each built, tested and committed before the next.
- Approach A: the Bud agent loop runs on the worker. The model is called through the existing
  gateway with a provider switch, so moving to Azure is configuration.

## Approaches considered

- **A. Bud agent on the worker (chosen).** One execution path for chat tasks, scheduled
  monitors and delegated work. Costs a second agent loop beside the desktop Codex loop.
- **B. Chat on desktop, schedules on the worker.** Two paths; a chat task dies when the app
  closes. Fails the background requirement.
- **C. Codex CLI on the worker with tools over MCP.** Same engine as the main agent, but a
  heavy Linux sandbox and one process per task, built for editing code rather than calling
  app APIs. Slower and costlier with no gain for Buds.

## How it works today (traced)

- Bud chat: `desktop/bud_chat.py` runs `QueryJob` on the user's computer through the Codex CLI.
  The model picks at most 3 read tools (`dots/client.py:calls_from_model`), which the backend
  runs at `POST /api/dots/tools`. Nothing runs when the app is closed.
- Connections: `Aedrova_site/bud_connections.py` stores encrypted per-(Bud, user, provider,
  resource) secrets with refresh tokens, at most 12 per Bud per account.
  `bud_oauth.py` holds OAuth endpoints and scopes; `bud_providers.py` holds read-only adapters
  for buffer, github, supabase, figma, notion, stripe, instagram, tiktok, search and vercel.
  The file header says "No model-controlled host, credential or write operation."
- Buds themselves are `public.workspace_dots` rows in the app's Supabase project. The backend
  reads them through PostgREST with the signed-in user's token, so row-level security applies.
  With the app closed there is no user token.
- Chat output: replies land in `public.agent_reply_history` and `public.bud_messages`.
  `post_bud_introduction` (migration `202612040001`) is the pattern for a Bud posting into a
  conversation.
- Backend deploys as one Render web service; `maintenance.py` is an hourly cleanup job. There
  is no worker or scheduler.
- Role and tools: `teammates/advisor.py` suggests tools by keyword; roles are fixed lists.

## Design

### 1. Tool registry (backend, `aedrova_site/bud_tools/`)

Each tool is declared once:

- `name` (`notion.create_page`), `provider`, `title`, `description` for the model;
- `input` JSON schema, validated before every call;
- `effect`: `read` or `write`;
- `risk`: `low` or `consequential` (send, publish, delete, money, access);
- `scopes` the connection must hold;
- `run(token, resource, input, idempotency_key)` and `verify(token, resource, result)`,
  which reads the result back from the provider.

Providers register their tools; Buds are never hard-wired to tools. For a given task the
registry returns:

- **available** tools: the provider has a live connection for this Bud and user with the
  required scopes;
- **blocked** tools with a reason (`not connected`, `expired`, `missing permission X`) and
  the fix, so the Bud can say exactly what to reconnect.

Role decides priority, not access: the Bud's role profile ranks tools and shapes its
instructions. Any authorized tool stays callable.

Write actions per provider in slice 1, each with a read-back verify:

| Provider | New actions | Risk |
|---|---|---|
| Notion | create page, append blocks, update page properties, create database row | low |
| GitHub | create, comment on, label and close issues | low (close = consequential) |
| Buffer | create draft; schedule or publish | draft low; publish consequential |
| Stripe | create coupon, create invoice draft, refund | all consequential |
| Figma | post a comment | low |
| Vercel | redeploy | consequential |
| Supabase | none beyond reads (database writes stay with the main agent) | |
| Instagram, TikTok | publish | consequential; needs provider app review first |

Scope changes mean existing connections must be reconnected. The connector screen shows
"Reconnect to allow actions" on those rows.

### 2. Tasks and the worker (backend)

New tables in the backend database (same `SCHEMA` pattern as `dots.py`):

- `bud_tasks`: id, workspace, dot, assigned_by, parent_id, title, request, state, plan,
  result, error, attempts, lease_until, created, updated, origin (`chat`, `monitor`,
  `handoff`, `delegation`).
- `bud_task_steps`: task, seq, tool, input_hash, idempotency_key, state
  (`started`, `done`, `failed`), external_ref, summary.
- `bud_approvals`: task, step, preview (what will happen, in plain words), state, decided_by.
- `workspace_activity`: workspace, actor_kind (`main`, `bud`, `person`), actor, task, kind,
  summary, details, refs, visible_to (channel or private), created, with a full-text index.

States: `assigned → planning → running → awaiting_approval | blocked → completed | failed`,
plus `cancelled`, and `waiting_for_app` (slice 4) and `waiting_for_children` (slice 2).

Worker (`aedrova_site/bud_worker.py`, Render background worker):

- leases one task at a time with `FOR UPDATE SKIP LOCKED` and a lease that expires if the
  worker dies;
- runs the agent loop one step at a time and writes each step before and after it runs;
- **no repeated external actions:** a write step is recorded as `started` with an
  idempotency key before the call. The key goes to the provider where supported (Stripe
  `Idempotency-Key`); otherwise it is embedded as a marker (Notion property, GitHub issue
  body footer). On resume, a `started` step is checked through `verify` / marker lookup
  before anything is retried;
- retries reads with backoff; a write is never blindly retried;
- stops at a step budget and a cost budget per task, charged to the workspace through the
  gateway's existing reservation and budget checks.

Authority: a task acts as the person who assigned it, using that person's connections for
that Bud. Before every step the worker checks that the person is still a member of the
workspace and the Bud still exists, through a new security-definer function in the app's
Supabase project callable only by the backend's role. If either check fails, the task stops.

### 3. Agent loop and model

- Responses API with function tools, through the gateway code path (cost, budgets, limits),
  not a direct key.
- `AEDROVA_BUD_MODEL_PROVIDER=openai|azure`; Azure gets its endpoint and deployment name
  when the account is ready.
- Built-in tools besides the registry: `activity.search`, `activity.record`, `task.status`,
  `task.handoff` and `task.delegate` (slice 2), `browser.*` (slice 4).
- Instructions are built from the Bud's role profile, personality (`dots/personality.py`),
  the available and blocked tools, and the relevant activity (section 4).
- Every consequential tool call pauses the task in `awaiting_approval` with a plain preview.
  It continues only after the person who assigned the task, or a workspace owner or admin,
  approves it (owner decision). Rejecting it ends that step and the Bud reports it.
- The final report quotes only verified results. Steps that failed are named as failed.

### 4. Shared activity

- The main agent's builds (`desktop/builds.py`) post events: started, plan, checks run,
  completed with branch/PR, failed.
- Bud tasks post: assigned, plan, app action performed (with link), finding, deliverable,
  completed, failed or blocked.
- Before planning, the loop searches activity (full text over title and request, last 30
  days, same workspace, readable by the assigner) and open tasks. The best matches go into
  the instructions as "already done / in progress", not the whole history.
- Visibility follows the source: activity from a private Bud chat is visible to its author
  only; activity from a channel follows channel membership.

### 5. Fit, handoff and collaboration (slice 2)

- Each role gets a structured profile: specialization, strongest use cases, limitations,
  and which Bud or the main agent is better for what.
- The loop's first step classifies the request: best fit, capable but not ideal, not
  suitable, or collaborative. This is a model judgement with the profile and the available
  tools as input, not a keyword filter.
- Not suitable: the Bud explains why, names the better Bud or the main agent, says what it is
  good for, and offers a one-click handoff that creates the new task with the original
  request and gathered context.
- Collaborative: the Bud splits the task, creates child tasks for other Buds (or a build
  request for the main agent), waits in `waiting_for_children`, then consolidates.
- Ownership: a task records a topic key. A Bud that finds an open task on the same topic
  joins or waits instead of starting a duplicate.

### 6. Computer use (slice 4)

- The desktop app registers as available for its user while open and polls for browser
  steps.
- A `browser.*` step runs through the existing `BrowserController` and policy, with the same
  approvals. Its result returns to the worker.
- With the app closed, the task sits in `waiting_for_app`, shown as "Waiting for Aedrova to
  open".
- Direct API tools are preferred. The browser is used only when no tool covers the action.

### 7. Monitoring and daily reports (slice 3)

- `bud_monitors`: dot, workspace, owner, goals, sources, frequency, post time (local),
  timezone (IANA, defaults to the user's), enabled, last_posted_local_date.
- The worker's scheduler computes the next run with `zoneinfo`, which handles daylight-saving
  time. Daily runs are unique per (monitor, local date). A missed run is caught up if it is
  under 6 hours late; otherwise it is skipped with a note in the next report.
- A run is a normal task with `origin=monitor`. It reads the sources and compares them with the
  previous report stored in activity. It posts into #general through a new RPC modelled on
  `post_bud_introduction`, authored by the Bud.
- Report shape: period covered; confirmed figures with comparisons; interpretation, labelled
  as such; items needing attention; suggested next actions; sources checked, with sources
  that failed named. If nothing changed, a short status line instead.
- Clock picker: an analog clock, built with Qt painting. Drag or click the hands to set the
  time, with an AM/PM toggle, a digital preview, and arrow keys and typing for keyboard use.
  It matches the existing Bud setup look. The timezone is shown and can be changed.

### 8. Onboarding and profile (slice 4)

- Builds on the Dec 4 four-screen flow (meet, pick, connect, name). One optional step is
  added after connect: "Anything to keep an eye on?" for monitoring goals, sources and the
  clock. Autonomy defaults to "ask before consequential actions" and is changed later in the
  profile.
- The Bud profile shows specialization, description, responsibilities, connected apps
  (with any blocked reasons), monitoring and schedule, open and recent tasks, and recent
  activity. Everything is editable there, including stopping a task and turning off
  monitoring.

## Security and integrity

- Tokens stay in the existing encrypted connection store and never enter prompts or activity.
- Every tool input is schema-checked. The host and resource come from the connection, never
  from the model.
- Every external action is logged to `workspace_activity` and the existing `dot_audit`.
- Workspace and membership checks happen on every step, not only at assignment.
- Users can cancel tasks, revoke connections (tasks then block with the reason), and turn off
  monitors.
- Credential-pattern filter (as in `post_bud_introduction`) runs on everything a Bud posts.

## Testing

- Unit tests per tool: schema rejection, scope gating, run, verify, idempotent resume.
- Worker tests: leases, crash mid-write (no duplicate), cancel, approval pause and resume,
  membership revoked mid-task, budget stop.
- Scheduler tests: DST transitions, timezone change, missed-run catch-up, duplicate
  prevention.
- Scenarios A–G as backend integration tests with fake providers (`httpx.MockTransport`) and
  a scripted model; desktop tests offscreen (`QT_QPA_PLATFORM=offscreen`).
- Live runs of A–G once included AI is back (Azure or OpenAI credit), against Stripe test
  mode and test Notion/GitHub resources.

## Slices

1. Tool registry with write actions, tasks, worker, agent loop with provider switch, shared
   activity, main-agent activity events, Bud chat on the worker with live status and approval
   cards.
2. Fit assessment, handoff, delegation and consolidation, ownership and duplicate checks.
3. Monitors, scheduler, #general reports, clock picker.
4. Computer use through the desktop, onboarding step, Bud profile.
Then: Azure switch and live scenarios.

## What the owner must do (by slice)

- Slice 1: create the Render background worker (Starter, about $7/month) from the
  `render.yaml` entry. Apply the new Supabase migration. In provider dashboards, add write
  permissions: Notion integration capabilities (insert/update content), GitHub App issue
  write permission, and Stripe App permission updates. The Stripe one means a new app
  version upload and Stripe review. Users then reconnect.
- Slice 3: apply the monitors and #general posting migration.
- Instagram and TikTok publishing need Meta App Review and the TikTok audit. These take weeks
  and can start any time.

## Left to the builder

File layout inside each slice, exact tool names, prompt wording, retry intervals, and the UI
details within the existing design system.

## Open risks

- At $5 per team per month, background tasks and daily reports spend the budget quickly.
  Each report has a cost cap, and reports stop with a clear note when the budget is out.
- Provider reviews (Stripe, Meta, TikTok) can delay those write actions. Those tools show as
  blocked with the reason until the reviews pass.
- Live verification waits for included AI to be restored.
