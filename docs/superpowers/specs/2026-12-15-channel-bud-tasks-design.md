# Bud tasks from a channel mention

Date: December 15, 2026. Status: approved by the owner on
December 15, 2026. Nothing is built yet.

## Why

The owner typed `@Pebble create a new google document with the text "hello world"` in a
channel, as anyone would. A channel mention only runs a read-only answer, so it can never create
a file. Real Bud tasks start only from the Bud's private chat. People should not have to know that.

## What people get

1. Someone mentions a Bud in a channel or thread, in their own words.
2. If it is a question, the Bud answers quickly, as it does today.
3. If it is work, the Bud starts a task. The channel shows one line above the message box:
   "Pebble is working on it".
4. If a step needs a yes, the person who asked and workspace admins see the proposed change with
   **Approve** and **Not now**. Everyone else sees "Waiting for Ayansh to approve".
5. The Bud posts its answer and any file card in the same place. Everyone who can read that
   conversation sees them, even if the person who asked has closed the app.

## Decided by the owner

- The Bud decides whether a mention is work or a question. No button and no special command.
- Others in the channel see the status and the result. Only the person who asked and workspace
  admins see proposed changes and can decide.
- A task's answer is posted to the whole channel, even when it includes text from a connected app.
- From December 5, unchanged: only the assigner, an owner or an admin approves.

## Goals

- One mention starts at most one task, even after a retry or a reconnect.
- The same tools, approvals, spending cap and worker as the private chat.
- The result arrives with the app closed.

## Not in this version

- Starting a task without a mention, or from a reply to the Bud's answer that does not mention it.
- Letting other channel members approve.
- Mentions of the main Aedrova agent, which keep their build flow.
- The phone apps starting tasks. They show the final answer, because it is a normal shared reply.

## What would make this a failure

- Anything from the asker's private chats, private tasks or private activity reaching a channel.
- A proposed change shown to someone who may not decide it.
- A Bud saying it did something it did not do.
- A line that says "working" forever when nothing is running.

## Approaches

| Approach | Trade-off |
|---|---|
| **A. The task knows its channel, and the worker posts there (chosen)** | Works with the app closed, and the database enforces who sees what. Needs one database migration and changes in both repositories. |
| B. Run it as a private task, then the desktop copies the result to the channel | No migration. The result never arrives if the app is closed, and the private chat fills with channel work. |
| C. Every desktop asks the website for the status of channel tasks | No migration. Every open app polls constantly, which staging already does too much, and the website would repeat the channel access rules. |

A follows the daily update, which already posts to #general through one guarded database function.

## How it works

### 1. Deciding

`desktop/dot_analysis.py` already lets the model answer with a marker that hands over to a build
(`agents/decision.py`). Buds get their own marker, `AEDROVA_TASK`, with instructions to use it only
when the person wants something created, changed, sent or published now, however they word it and
in any language. Questions, advice and "later" are answered normally. The marker counts only when
it is the whole reply, so quoted or fetched text cannot trigger it.

The instruction replaces the build marker for Buds. A Bud that needs code built uses the existing
hand-off to Aedrova.

The marker is offered only when the service says it supports channel tasks (see Rollout). If
starting the task fails, the Bud says so in the channel with the reason. It never claims it began.

### 2. Starting

New route `POST /api/buds/tasks/channel` with the workspace, the Bud, the `messages.id` of the
mention, and the Bud's avatar. The website reads the message itself with the caller's own sign-in.
It does not trust text sent by the app. It refuses unless:

- the caller sent that message, and it has not been unsent;
- the caller can read that channel and is an owner, admin or member of the workspace;
- the Bud still belongs to that workspace.

The existing checks stay: 30 tasks an hour per person, no credentials in the request, and the
plan's budget. `create_for_question` already allows one task per question, so the message id gives
one task per mention. The request is limited to 4,000 characters as in the private chat.

The task keeps `origin="channel"`, `channel`, `thread` and `avatar`. `origin` and these values are
set only by this route.

### 3. What the Bud may read

This is the part that protects people.

- The task gets up to 20 recent messages from the same channel or thread, read with the caller's
  sign-in when the task starts, marked as untrusted, with a limit of 8,000 characters.
- Private chat tasks load the person's private activity and open tasks as background. A channel
  task must not. It sees only workspace activity and activity from this channel.
- `task_lookup` finds only tasks from the same channel. The current rule, same assigner, would
  expose private ones.
- Findings a channel task records are visible to that channel, not only to the assigner.
- Delegated parts inherit all of this from their parent.

**This changes a rule that exists today.** A channel answer that used a connected app is now shown
only to the person who asked (`shareable` in `desktop/dot_analysis.py`). With this design, a task's
answer is posted for everyone in the channel, so text from a connected app can reach them. The
owner approved this on December 15 for tasks only, because the person asked for the work in front
of the channel. Quick answers keep today's rule.

### 4. Showing progress

One new table in the app's database, `bud_channel_tasks`: task, workspace, channel, thread,
prompt, Bud, assigner, state, updated. It holds no request text, steps, proposed changes or file
names. Row rules match shared replies: a workspace member who can read the channel, while the
prompt has not been unsent.

The worker updates it when the task's state changes, through a function only the website's
database role can call, then wakes the channel's readers the way shared replies do. No desktop
polls for it.

| State | Everyone | Person who asked and admins |
|---|---|---|
| Queued, over 60 seconds | Pebble has not started yet | Same, with **Stop** |
| Working | Pebble is working on it | Same, with steps and **Stop** |
| Needs a yes | Waiting for Ayansh to approve | Proposed change, **Approve**, **Not now** |
| Needs a browser | Waiting for Ayansh's computer | Waiting for Aedrova to open |
| Done | The answer and file cards | Same |
| Blocked or failed | Pebble couldn't finish | Same, with the reason and **Try again** |
| Stopped | Stopped | Same |

"Has not started yet" matters. On December 15 a private task said "Working on it" for minutes
while no worker was running. The private chat gets the same wording in this change.

The line sits just above the message box of the conversation the mention was made in, where
"Agent is thinking…" appears today. The message list draws its rows by hand, so live buttons
between messages would be fragile.

The person who asked and admins use the existing `BudTaskView`, inside the conversation. It loads
details from `GET /api/buds/tasks/{id}`, which already refuses everyone else, and refreshes only
while it is on screen.

### 5. Posting the answer

New function `post_bud_channel_reply`, modelled on `post_bud_monitor_report`. It writes one shared
row in `agent_reply_history`, beside the mention and in its thread. Immediately before posting it
checks again that the person is still a member, can still read the channel, and has not unsent the
message, and that the Bud still exists. The id comes from the task, so a retry never posts twice.

File cards travel with the answer as a new `cards` column on that table: app, title, address and
kind of change, at most four. Never file contents or the proposed change. The address must be a
`docs.google.com` one. Pictures load through the existing preview route, which already limits them
to workspace members. Opening the file still depends on Google's own sharing.

An approved change, or a file created without a yes, is named in the answer only after the tool
confirmed it, which is the existing rule.

### 6. When things change

| What happens | Result |
|---|---|
| The mention is unsent | The task is stopped before its next step, and nothing is posted. The worker checks before each step. |
| The message is edited after the task starts | The task keeps the original request. |
| The person leaves the workspace or loses the channel | The task is blocked and nothing is posted. |
| The Bud is removed | The task is blocked, as today. |
| Two Buds are mentioned | The first one mentioned answers, as today. |
| An admin who cannot read a private channel | They see neither the line nor the proposed change there. This also applies to the task routes, which today let any admin read any task. |
| The worker is off | "Has not started yet", and **Stop** works. |

The admin row is a deliberate tightening for channel tasks only.

## Changes by repository

**Desktop** (`codex/channel-bud-tasks`, needs the Google file cards from
`codex/google-docs-slides`):
- `agents/decision.py`, `desktop/dot_analysis.py`: the marker and the hand-over.
- `dots/tasks.py`: start a channel task.
- `desktop/connected.py`, `desktop/collaboration.py`, `identity/service.py`: read and draw the
  line and the cards.
- `desktop/bud_task_view.py`: reuse in a conversation, and the "has not started yet" line.
- One migration: `bud_channel_tasks`, the `cards` column, the `my_agent_replies` view that the app
  reads replies through, and three functions.

**Website:**
- `bud_tasks/api.py`, `store.py`: the route, the new fields and the admin rule.
- `bud_tasks/loop.py`: context limits, lookup limits, the unsent check and the post.
- `bud_tasks/authority.py`: the three new functions.
- `bud_tasks/channel.py` (new): reading the mention, public states and cards.
- `config.py`: one switch, `AEDROVA_BUD_CHANNEL_TASKS`, off by default.

## How it is tested

- Marker: the exact December 15 message starts a task. Questions about Google Docs do not. A
  marker inside quoted text does not.
- Privacy: a channel task whose person has matching private activity and tasks gets none of it,
  including through `activity_search`, `task_lookup` and delegated parts.
- Access, on real Postgres: a member outside a private channel sees no line, answer or card. A
  guest, a removed member and another workspace see nothing. An admin outside the channel sees
  nothing.
- A second member sees the status but no proposed change, and the decide route refuses them.
- Sending the same mention twice makes one task and one answer.
- Unsending before, during and after an approval.
- Posting with the app closed.
- Live on staging, with two people in one channel: create a doc, change a line with a yes, decline
  one, stop one.

Live checks need a running Bud worker on staging. There is none today.

## Rollout

1. The owner applies the migration on staging. It only adds, so older apps keep working.
2. Deploy the website with the switch off, then turn it on in staging.
   `/api/buds/features` then reports `channel_tasks`.
3. Run the live checks with a build that includes the desktop change.
4. Production follows only after Bud tasks themselves are ready there.

Turning the switch off stops new channel tasks. Ones already running finish.

## My calls, open to correction

- The answer goes where the mention was: in the channel if it was there, in the thread if it was
  in a thread.
- 20 recent messages of context, and 60 seconds before "has not started yet".
- Others see "couldn't finish" without the reason, because reasons can name private files.
- Unsending the mention stops the task. It does not undo changes already approved and made.

## Size

This is a project, not a small fix: one migration, both repositories and live checks. The plan
splits it into four steps that can be reviewed one at a time: database, website, desktop, then
live checks.
