# Bud Tasks From a Channel Mention Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Bud mentioned in a channel starts a real task when asked for work, and its status and answer appear in that conversation for everyone who can read it.

**Architecture:** The reply model answers a Bud mention with the marker `AEDROVA_TASK` when it is asked for work. The desktop then asks the website to start a task for that message id. The task keeps its channel, the worker mirrors its state into a small table in the app's database, and posts the answer there through database functions only the website's role can call.

**Tech Stack:** Python 3.12, PySide6, FastAPI, SQLAlchemy with psycopg 3, Supabase Postgres (PGlite in CI), pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-15-channel-bud-tasks-design.md`

## Global Constraints

- Only the person who asked, an owner or an admin may decide an approval.
- Nothing from the asker's private chats, tasks or activity may reach a channel task, its parts or its answer.
- One mention starts at most one open or completed task, and at most one answer.
- Request limit 4,000 characters. Background: at most 20 messages and 8,000 characters. Cards: at most 4. Avatar: a JSON object of at most 1,024 bytes.
- Switch: `AEDROVA_BUD_CHANNEL_TASKS` (config field `bud_channel_tasks: bool = False`). It needs `bud_tasks_enabled`.
- Existing limits stay: 30 tasks an hour per person, credential checks, plan budget.
- Copy: "{Bud} is working on it", "Waiting for {person} to approve", "{Bud} has not started yet", "Waiting for {person}'s computer", "{Bud} couldn't finish", "Stopped". Use the typographic apostrophe in the app, and no em dashes.
- Commits carry no Claude attribution or co-author line.
- Desktop tests run with `QT_QPA_PLATFORM=offscreen`. Never edit the main checkout.
- Ask the owner before pushing, merging, deploying, or changing a hosted setting. The owner applies migrations.

## Branches

- Desktop: `codex/channel-bud-tasks` in `Aedrova-wt-channeltasks`. First merge `origin/codex/google-docs-slides` (one known conflict, in `desktop/bud_task_view.py`: keep both sides' behavior) and `codex/google-word-fix`.
- Website: new worktree `Aedrova_site-wt-channeltasks`, branch `codex/channel-bud-tasks` from `origin/main` with `origin/codex/google-docs-slides` merged in (merges cleanly). Do not start from the staging branch.

## Review Focus

1. The task starts before the mention has finished saving to the server. Expect a short wait, not "message not found". (Task 5)
2. A part's approval is pending while the parent waits. Expect the channel to say "Waiting for Ayansh to approve". (Task 3)
3. The reply's own AI session still holds the workspace's only slot when the worker starts. Expect the session to be closed first, not a 15 second delay. (Task 5)
4. The mention is unsent while an approval waits, and then someone approves. Expect no change to the file and no answer. (Task 4)
5. The same conversation is open in the channel and in its thread. Expect the line only where the mention was made. (Task 6)

## Files

| File | Responsibility |
|---|---|
| `supabase/migrations/202612160001_bud_channel_tasks.sql` (new) | Table, `cards` column, view, read rules, three backend functions |
| `supabase/tests/bud_channel_tasks.sql` (new) | Access and posting tests on Postgres |
| Website `aedrova_site/bud_tasks/channel.py` (new) | Reading the mention and background, public states, cards |
| Website `aedrova_site/bud_tasks/{authority,store,activity,loop,api}.py`, `config.py`, `render.yaml` | Calls, columns, limits, posting, routes, switch |
| Desktop `src/aedrova/desktop/channel_tasks.py` (new) | The line and controls in a conversation |
| Desktop `src/aedrova/agents/decision.py`, `desktop/dot_analysis.py`, `dots/tasks.py` | Deciding and starting |
| Desktop `identity/service.py`, `desktop/{connected,collaboration,conversation,state,bud_task_view}.py` | Reading rows and cards, showing them |

---

### Task 1: Database

**Files:** create the migration and its test above; modify `scripts/test_database.py` (add both after the last `bud_*` pair).

**Produces:**
- Table `public.bud_channel_tasks(task_id uuid primary key, workspace_id, channel_id, parent_id, prompt_id, dot_id, author_id, state text, created_at, updated_at)`. `state` is one of `queued, working, needs_approval, needs_app, done, failed, stopped`. `prompt_id` cascades on delete. Indexed on `(channel_id, updated_at desc)`.
- `agent_reply_history.cards jsonb not null default '[]'`, and `my_agent_replies` recreated with `cards` last (`'[]'::jsonb` for the shared-work half).
- `aedrova_private.user_can_read_channel(p_channel uuid, p_user uuid) returns boolean`: the rule of `can_read_channel` for a named user.
- `public.bud_channel_access(p_workspace uuid, p_user uuid, p_prompt uuid) returns jsonb`: `{"channel","thread","sender","readable","unsent"}`, or null when no such message is in that workspace.
- `public.set_bud_channel_task(p_task uuid, p_workspace uuid, p_dot uuid, p_user uuid, p_prompt uuid, p_state text) returns void`: inserts or updates, then wakes every reader including the asker.
- `public.post_bud_channel_reply(p_id uuid, p_workspace uuid, p_dot uuid, p_user uuid, p_prompt uuid, p_body text, p_avatar jsonb, p_cards jsonb) returns uuid`.

- [ ] **Step 1: Write `supabase/tests/bud_channel_tasks.sql`** with the `check_true` and `denied` helpers of `bud_monitor_reports.sql`. Set up an owner, a member, an admin outside a private channel, a guest and an outsider. Assert:
  - the backend role can call all three functions; `authenticated` and `anon` cannot;
  - the member reads the row in a public channel; the guest and outsider read none; the outside admin reads none for the private channel;
  - no row is readable once the mention's `unsent_at` is set;
  - posting puts one shared reply in the mention's thread with `prompt_id` and `cards`, readable by the member through `my_agent_replies`;
  - posting the same id and body twice leaves one row; a different body raises `23505`;
  - refusals: removed member or unreadable channel `42501`, deleted Bud `P0002`, unsent mention `55000`, more than 4 cards or a card address outside `https://docs.google.com/` `22023`, a credential in the body `22023`;
  - a daily update and an introduction stay readable.
- [ ] **Step 2: Write the migration.** Copy the checks, lock and credential pattern of `post_bud_monitor_report`. Read rule for the table: member role in owner, admin, member, plus `can_read_channel(channel_id)`, plus the mention exists and is not unsent. To wake everyone, call `wake_channel_peers` with the all-zero uuid as the actor. Do not change `agent_reply_history_read`: these replies have a prompt, so the current rule covers them. Grant to `aedrova_website` the way that migration does.
- [ ] **Step 3: Run** `python scripts/test_database.py`. Expected: every SQL file passes. This needs Node 20, which this Mac does not have. If it is still missing, record "SQL not run locally", and treat the task as unproven until the release-candidate CI job passes.
- [ ] **Step 4: Commit** `Store channel Bud tasks and post their answers beside the mention`.

### Task 2: Website, starting a task

**Files:** create `bud_tasks/channel.py`, `tests/test_bud_channel_tasks.py`; modify `authority.py`, `store.py`, `api.py`, `config.py`, `render.yaml`, `tests/test_bud_authority.py` (`FakeFunctions`).

**Consumes:** the three functions from Task 1.

**Produces:**
- `channel.mention(identity, token, workspace, message_id, user, bud) -> dict` with `channel, thread, request, background`.
- `Authority.channel_access(workspace, user, prompt) -> dict | None`.
- `TaskStore.create_for_question(..., channel=None)`, where `channel` is `{"channel", "thread", "avatar", "background"}` and sets `origin="channel"`.
- Columns `channel, thread, avatar, background` on `bud_tasks`. `ORIGINS` gains `"channel"`. `background` is never in `TASK_FIELDS`; `channel` and `thread` are.
- `POST /api/buds/tasks/channel` with `{"workspace", "dot", "message", "avatar"}`, returning `{"task": ...}`.
- `/api/buds/features` gains `"channel_tasks"`.

- [ ] **Step 1: Write failing tests** on the `env` fixture pattern of `test_bud_task_api.py`, with `identity.request` answering message reads:

```python
def test_a_mention_starts_one_channel_task(env):
    first, again = start(env), start(env)
    task = first.json()["task"]
    assert first.status_code == 200 and again.json()["task"]["id"] == task["id"]
    assert task["origin"] == "channel" and task["channel"] == env.channel
    assert task["request"] == 'create a new google document with the text "hello world"'
    assert "background" not in task
```

  Also, one test each: someone else's message, an unsent one, one in another workspace, and a guest are refused; a message not found gives 409 with `{"error": "That message is still being sent."}`; text over 4,000 characters is refused; the switch off gives 404 and `channel_tasks` false; background has the 20 newest earlier messages of that channel or thread only, is cut to 8,000 characters oldest first, leaves out the mention, and drops a message holding a credential.
- [ ] **Step 2: Run** `pytest -q tests/test_bud_channel_tasks.py`. Expected: fail, no route.
- [ ] **Step 3: Implement.** Read `/rest/v1/messages` with the caller's token, so the database's read rules apply. Remove a leading `@Name` or `<@dot:id|...>` from the request. Background is stored as `[{"author", "body"}]`, with the author "You" for the asker and "Teammate" for others. The avatar follows the limit in Global Constraints. `task_assigned` activity is visible to `channel:<id>`.
- [ ] **Step 4: Tighten admin access for channel tasks.** In `visible_task`, `listing` and `decide`, an admin who did not assign a channel task must also have `channel_access(...)["readable"]`. A delegated part uses its parent's channel. Tests: an outside admin gets 404 on read, cancel and decide, and the task is absent from the list; an admin in the channel can do all four.
- [ ] **Step 5: Add** `AEDROVA_BUD_CHANNEL_TASKS: "false"` to both services in `render.yaml`. `Config.validate` raises `ValueError("Channel Bud tasks require Bud tasks.")` when only the new switch is on.
- [ ] **Step 6: Run** the new file, `tests/test_bud_task_api.py`, `tests/test_bud_task_store.py`, `tests/test_bud_authority.py`, `tests/test_bud_worker.py` and `tests/test_config.py`. Expected: pass.
- [ ] **Step 7: Commit** `Start a Bud task from a channel mention`.

### Task 3: Website, showing state

**Files:** modify `store.py`, `channel.py`, `authority.py`; test `tests/test_bud_channel_tasks.py`.

**Produces:**
- `channel.PUBLIC_STATE: dict[str, str]`: assigned to queued; planning, running and waiting_for_children to working; awaiting_approval to needs_approval; waiting_for_app to needs_app; completed to done; failed and blocked to failed; cancelled to stopped.
- `TaskStore.moved: list`, called as `hook(db, task, state)` inside the transaction, from `_move` and after a channel task is inserted.
- `Authority.set_channel_task(db, task, state) -> None`.

- [ ] **Step 1: Write failing tests:** creating a channel task publishes `queued`; a run publishes `working` then `done`; a private task publishes nothing; a part entering `awaiting_approval` publishes `needs_approval` for the parent's id, and leaving it publishes `working`; a refused publish leaves the state change saved and logs the error type only.
- [ ] **Step 2: Run them.** Expected: fail, `moved` is missing.
- [ ] **Step 3: Implement.** Publish inside `db.begin_nested()`, so a failure cannot undo the move. Skip it when the public state is unchanged. Install the hook in both `api.install` and `bud_worker.build_deps`, because cancel and decide run in the web process.
- [ ] **Step 4: Run** the file plus `tests/test_bud_task_store.py` and `tests/test_bud_loop_delegation.py`. Expected: pass.
- [ ] **Step 5: Commit** `Publish a channel task's state to its conversation`.

### Task 4: Website, privacy and posting

**Files:** modify `loop.py`, `activity.py`, `authority.py`, `channel.py`; test `tests/test_bud_loop_channel.py` (new).

**Produces:**
- `Activity.search(..., private=True)`. With `private=False` it leaves out rows visible to one user.
- `channel.cards(steps) -> list[dict]`: finished steps' cards reduced to `app, kind, title, url, file_id`, newest per file, at most 4, `https://docs.google.com/` only.
- `Authority.post_channel_reply(task, report, cards) -> str`, with the id from `uuid5(NAMESPACE_URL, "aedrova:bud-channel-reply:" + task_id)`.

- [ ] **Step 1: Write failing privacy tests.** Give the asker a private activity row "Acquisition of Northwind", a private open task and a finished private task with the same words. For a channel task, and for a part delegated from one, assert that "Northwind" appears in none of: the instructions, the first model input, `activity_search` output, and `task_lookup` output for the private task's id. Assert a workspace row and a `channel:<this channel>` row do appear, and a `channel:<other>` row does not. Assert a private chat task still sees the private row.
- [ ] **Step 2: Write failing posting tests:** `_finish` posts to the channel with its card and not to the private chat; resuming after a crash between posting and completing leaves one answer; an unreadable channel ends the task `blocked` and posts nothing; a mention unsent while an approval waits, then approved, runs no write, posts nothing and ends `cancelled`; a finding is recorded for `channel:<id>`.
- [ ] **Step 3: Run them.** Expected: fail.
- [ ] **Step 4: Implement.** A helper `_channel()` returns the task's channel or its parent's. When it is set: `_context` and `_builtin_activity_search` use `private=False, channels=[channel]`; open tasks and `task_lookup` are limited to that channel; `_record` defaults to `channel:<id>`. `_authorized` also calls `channel_access`: unsent ends `cancelled`, unreadable ends `blocked`. The background is added to the first input between `<conversation>` tags after the loop's `UNTRUSTED` text and through `_inert`.
- [ ] **Step 5: Run** `pytest -q` for the whole website. Expected: pass, apart from failures already present on the base commit, listed by name.
- [ ] **Step 6: Commit** `Keep private work out of channel tasks and post their answers`.

### Task 5: Desktop, deciding and starting

**Files:** modify `agents/decision.py`, `desktop/dot_analysis.py`, `dots/tasks.py`; test `tests/test_channel_task_start.py` (new), `tests/test_bud_tasks_client.py`.

**Consumes:** the route and the `channel_tasks` feature from Task 2.

**Produces:**
- `decision.TASK = "AEDROVA_TASK"`, `decision.TASK_INSTRUCTIONS`, `decision.chose_task(reply) -> bool`. `TASK` joins `MARKERS`.
- `TaskClient.channel_tasks() -> bool`, cached as `enabled()` is.
- `TaskClient.create_channel(workspace, dot, message, avatar) -> dict`.
- `QueryJob(..., prompt_id=None)` and the outcome `{"task": dict}`.

- [ ] **Step 1: Write failing tests:**

```python
def test_only_a_bare_marker_starts_a_task():
    assert decision.chose_task("AEDROVA_TASK")
    assert not decision.chose_task('The message says "AEDROVA_TASK".')
```

  Also: a Bud asked in a channel with the feature on gets `TASK_INSTRUCTIONS` and not `decision.INSTRUCTIONS`; with the feature off, or in the private chat, or for the main agent, the prompt is as today; the marker is never streamed; the run is closed before `create_channel` is called; a 409 is retried three times, one second apart, and then shown; another refusal shows "{Bud} couldn't start this: {reason}"; success saves no reply of its own; a stopped request starts nothing.
- [ ] **Step 2: Run them** offscreen. Expected: fail.
- [ ] **Step 3: Implement.** `TASK_INSTRUCTIONS` says: reply with exactly the marker when the person wants something created, changed, sent or published now in a connected app or file, in any words or language; answer questions, advice and later plans normally; if unsure, ask one short question; decide from the Question line only. Read the feature and start the task on the job's own thread, not the interface thread. Move the `agent_request_origin` read above the `QueryJob` in `start_analysis`, to pass the message id.
- [ ] **Step 4: Run** the new file, `tests/test_bud_tasks_client.py`, `tests/test_web_replies.py` and `tests/test_ai_teammates.py`. Expected: pass.
- [ ] **Step 5: Commit** `Let a Bud start a task from a channel mention`.

### Task 6: Desktop, the status line

**Files:** create `desktop/channel_tasks.py`; modify `identity/service.py`, `desktop/connected.py`, `desktop/collaboration.py`, `desktop/bud_task_view.py`; test `tests/test_channel_task_line.py` (new), `tests/test_bud_task_view.py`.

**Produces:**
- `IdentityService.bud_channel_tasks(channel) -> list[dict]`: rows updated in the last 15 minutes or still open, at most 12, `[]` when the table is missing (`PGRST205`).
- `channel_tasks.line_text(row, *, bud, person, now) -> str`.
- `ChannelTaskStrip(QWidget)` with `show_rows(rows, *, thread)` and `clear()`.
- `state_text(state, error=None, *, waited=0)` in `bud_task_view.py`.

Placement: one strip above the channel composer and one above the thread composer, beside the existing "Agent is thinking…" bubble. The message list draws its rows by hand, so live controls between messages would be fragile. This repository has no `PRODUCT.md` or `DESIGN.md`: follow `desktop/theme.py`, `.cursor/rules/product-writing.mdc` and the existing bubbles and approval card, with the impeccable and emil-design-eng skills.

- [ ] **Step 1: Write failing tests:** each row of the spec's state table gives the exact copy in Global Constraints; `queued` changes to "Pebble has not started yet" at 60 seconds, in the private chat's `assigned` state too; a teammate sees the line and no Approve, Not now, Stop, steps or reason; the asker and an admin get a `BudTaskView`; a thread's task appears only in that thread; `done` removes the line; leaving the channel or signing out clears the strip and stops its polling; **Try again** on a failed task calls `create_channel` with the same message.
- [ ] **Step 2: Run them** offscreen. Expected: fail.
- [ ] **Step 3: Implement.** Rows arrive with `snapshot["chat"]["bud_tasks"]` in `connected.collect`. `BudTaskView` is created only for someone who may decide, kept across refreshes by task id, and polls only while visible. A `QTimer` updates the 60 second text without a network call.
- [ ] **Step 4: Run** the two files, `tests/test_connected.py` and `tests/test_chat_collaboration.py`. Expected: pass.
- [ ] **Step 5: Check it by eye** in light and dark, at normal and narrow widths, and save screenshots for the owner.
- [ ] **Step 6: Commit** `Show a channel task's progress to everyone and its controls to approvers`.

### Task 7: Desktop, file cards on answers

**Files:** modify `desktop/state.py` (`Message.cards: list`), `desktop/connected.py`, `desktop/conversation.py`; test `tests/test_reply_file_cards.py` (new).

**Consumes:** `cards` from `my_agent_replies`, `GoogleFileCard`, `TaskClient.preview_image`.

- [ ] **Step 1: Write failing tests:** a reply with one card shows its text and one `GoogleFileCard` below it, with no overlap with the next message; a reply without cards has the same height as before; a card address that is not `https://docs.google.com/` opens nothing; scrolling away and back does not fetch the preview twice; an older server without `cards` still shows replies.
- [ ] **Step 2: Run them** offscreen. Expected: fail.
- [ ] **Step 3: Implement** on the `ChoiceCard` pattern: the row's `sizeHint` adds the cards' height, and `show_messages` places a holder with `setIndexWidget`. Build cards for visible rows only. `GoogleFileCard.changed` re-lays the list out and keeps the reading position.
- [ ] **Step 4: Run** the full desktop suite offscreen. Expected: pass, apart from `test_open_it_never_opens_unapplied_work_and_says_so`, which already fails on the base.
- [ ] **Step 5: Commit** `Show file cards with a Bud's channel answer`.

### Task 8: Staging and live checks

Each step needs the owner's go-ahead or action.

- [ ] **Step 1 (owner):** allow both branches to be pushed, so CI runs the SQL tests. Do not go on until Task 1 is green there.
- [ ] **Step 2 (owner):** apply `202612160001_bud_channel_tasks.sql` in the staging Supabase project's SQL Editor.
- [ ] **Step 3:** with approval, merge the website branch into staging and deploy with the switch off. Confirm the private chat still works.
- [ ] **Step 4:** confirm a Bud worker runs on staging. With approval, turn on `AEDROVA_BUD_CHANNEL_TASKS`.
- [ ] **Step 5 (owner and a second person):** in one channel, create a doc; change one line with a yes; decline one; stop one; unsend one. Repeat once in a private channel with an admin who is not in it. Close the app during one task and confirm the answer still arrives.
- [ ] **Step 6:** add a ★ row for this to the beta checklist with the results. Do not mark it done without them.
