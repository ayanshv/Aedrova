# Agent reply latency (December 14, 2026)

How long a chat message waits before the agent answers, where that time went, what changed,
and how to measure it. Desktop branch `codex/agent-latency`, website branch
`codex/reply-latency`.

## The path of one message

1. Composer sends; the app shows its acknowledgement line at once (local, no network).
2. `start_analysis` forks the signed-in session on the transport queue.
3. `QueryJob.run` (background thread) checks membership, or reads workspace context for
   questions that need it (`agents/context.py: gather`).
4. It opens an AI run on the service (`POST /api/runs`): plan, model and tier are chosen there.
5. For workspaces with connected Buds, a short model call picks Bud tools, then the service
   reads them (`/api/dots/tools`).
6. The reply request streams through the gateway (`/gateway/codex/v1/responses`), which
   re-checks the person, the run and the budget, then calls OpenRouter.
7. The finished reply is checked (citations, access still current), shown, and the run is
   given back (`/api/runs/{id}/close`).

## What was slow

Measured on this Mac: Supabase 48 ms per warm request, aedrova.com 162 ms warm and 326 ms on
a fresh connection, staging 460 ms, OpenRouter 70 ms.

| Cause | Effect |
|---|---|
| Auto ran every reply at the build effort (High). The service ignored the app's "low". | Reasoning happens before the first visible word, so even "hi, what is REST?" thought at High. Provider time; not measurable here without a key. |
| Every chat reply also asked the model for a step checklist on the same run. The service allows one model request per run. | The reply waited for the checklist, then polled every 1 s. About 1.7 s added in the simulation; up to 25 s in the worst case. One extra paid call per message. |
| Workspace context: one database read per channel, per thread, per recent channel and per check, one after another. | 138 sequential reads for a 30-channel workspace: about 7 s before the model was asked. |
| The run was opened only after context was read. | Its service round trip (several database and Supabase checks) added to every reply. |
| Replies that read sources did not stream. | Nothing appeared until the whole answer was written. |
| Each request to aedrova.com opened a new connection. | About 165 ms per request (begin, reply, close, checklist). |
| The gateway repeated the membership check (`billing_context` called `require` again) and ran its checks one by one. | Four Supabase calls where two do, on every model request and every run start. |
| The run was given back before the answer was shown. | The finished reply waited one more round trip. |
| A busy workspace slot was re-checked every 3 s. | A quick follow-up message could wait 3 s for the previous run to close. |
| The service refreshed its model catalog inline once an hour. | The unlucky request waited up to 4 s for openrouter.ai. |

## What changed

Desktop (`codex/agent-latency`):

- Chat replies no longer request a model-written checklist (owner decision, Dec 14). Builds
  keep theirs, capped at 400 output tokens and low effort.
- `replies.reply_kind` sorts each message without a model call: `general` (no workspace
  reads), `context` (this team's chats and decisions) or `research` (explicit research, a
  connected app or a Bud). An unclear follow-up still reads the workspace.
- The run opens on its own thread while context is read; a run opened before a failed read is
  still closed.
- `agents/parallel.run_all` reads independent sources at the same time (8 at most), keeping
  result order and the first error in written order. Workers join the caller's read session.
  Used for channel revisions, threads, recent channels, meeting notes, memory, shared work,
  build reviews, per-channel decisions and attachments, and the final freshness checks.
- Sourced replies stream. Citations are still checked at the end; a failed check replaces
  what was shown with the error, as before.
- Replies leave reasoning effort to the service. Helper calls (Bud tool choice, checklist)
  ask for `low`.
- One pooled connection for service requests and one shared event loop and connection for
  streamed replies.
- The reply is shown before the run is closed. A busy slot is checked again after 0.25, 0.5,
  1 and 2 s, then every 3 s.
- `agents/latency.Trace` keeps stage timings for the last 500 replies in
  `<app data>/diagnostics/latency.jsonl`: timings, kind and model id only, never text.

Website (`codex/reply-latency`):

- `openrouter.run_effort`: a person's own effort always applies. Otherwise builds use the
  build effort (capped at High as before), replies use Low (`general`) or Medium (`context`,
  `research`), clamped to approved levels. A request may ask for less, never more.
- New `task_kind` value `context`: Balanced tier, Medium effort. Older desktops never send
  it; a new desktop that meets an older service falls back to `research`.
- `authorize_run` runs its independent reads together and passes the checked member to
  `billing_context`, which then skips its second `require`. `create_run` does the same.
- One pooled upstream connection per event loop.
- The catalog refresh runs on its own thread.
- `ai_settled` now logs `prepare_ms`, `first_byte_ms`, `task_kind`, `workflow`, `effort`
  and `streaming`.

## Measurements

`scripts/latency_bench.py` runs the real `QueryJob`, context gathering, managed client and
reply streaming against a fake Supabase and a fake gateway on localhost. Network waits use
the measured times above. The model's own time is a fixed placeholder (800 ms to first token,
40 words at 15 ms) in both runs, so differences come only from the pipeline. These are not
provider measurements. 30 channels, 5 runs each, median (p95), milliseconds:

| Scenario | First words before | First words after | Done before | Done after | Model calls before → after |
|---|---|---|---|---|---|
| Greeting (not canned) | 2836 (2974) | 1153 (1595) | 4073 | 2157 | checklist, reply → reply |
| Factual question | 2840 (2843) | 1154 (1161) | 4065 | 2167 | checklist, reply → reply |
| Workspace question | 11159 (11351) | 2515 (2531) | 11159 | 3700 | checklist, reply → reply |
| Channel summary | 13897 (13925) | 3851 (3879) | 13897 | 5175 | checklist, tools, reply → tools, reply |
| Multi-step research | 13893 (13933) | 3832 (3844) | 13893 | 5172 | checklist, tools, reply → tools, reply |
| Connected app (Bud) | 14001 (14221) | 4018 (4033) | 14001 | 5340 | checklist, tools, reply → tools, reply |
| Build request (decision) | 3356 (3376) | 1342 (1355) | 3356 | 1342 | reply → reply |

Raw results: `docs/latency/baseline-simulated.json`, `docs/latency/after-simulated.json`.

Not included above, because they need a live provider: the effect of Low or Medium instead
of High effort on time to first token, real gateway check time, and the build itself after the
decision (Codex CLI). Measure them with live mode.

## Running it

Simulated, from the desktop checkout:

```bash
QT_QPA_PLATFORM=offscreen uv run python scripts/latency_bench.py --runs 5 --out /tmp/latency.json
```

Live, against a server you are signed in to (prints timings only):

```bash
AEDROVA_BENCH_ORIGIN=https://aedrova.com AEDROVA_BENCH_WORKSPACE=<workspace id> AEDROVA_BENCH_TOKEN=<access token> uv run python scripts/latency_bench.py --live --runs 10 --out /tmp/latency-live.json
```

Run live mode once before the website change deploys and once after, from the same network.

## Still slow, and why

- Connected Buds: a sourced question in a workspace with connected Buds makes one extra model
  call to pick Bud tools before the reply (now at Low effort). Removing it needs a reliable
  rule for when a question cannot involve a connected app; not done, to keep that capability.
- Context reads remain about 1.5 s for a 30-channel workspace: per-channel revision checks
  happen twice (before and after) by design, to refuse evidence that changed mid-read.
- The gateway still makes two Supabase calls and several database transactions per model
  request; that is the price of re-checking membership on every call.
- `/api/runs` still runs `reconcile_expired` on every run start.
- Questions in non-Latin scripts always read the workspace: follow-up detection is
  keyword-based and English-only.
- Builds: the build checklist still shares the build's run. Codex CLI startup usually takes
  longer than a Low-effort checklist, but when it does not, the first build request waits.

## Not done on purpose

- Caching workspace evidence between messages: every read must re-check row-level security
  and revisions, and the app's rule is that no authorization result is reused between
  operations.
- Letting a second model request run beside the first on one run: it is a billing and
  reservation change on the service.
- Changing a model or effort the person chose by hand.
