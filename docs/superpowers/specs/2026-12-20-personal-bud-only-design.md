# One personal Bud per person; no workspace Buds

Decided with the owner on 2026-12-20. Aedrova has not launched, so no real workspace Bud data
needs preserving.

## Intent

Every member of a workspace has exactly one Bud, their own. The owner can call it into a
workspace channel, for example to write a report. Only the owner can call it. There are no
dedicated workspace Buds that a team creates, shares or mentions.

## Goals

- One Bud per member (already provisioned by `202612160003_personal_buds.sql`).
- The owner calls their Bud in a channel; the Bud works with the owner's own connected apps and
  private memory; its reply is shown to the owner privately first and posts only when the owner
  presses Post.
- Posts appear as "<Name>'s Bud" in the channel.
- Reports can be requested on demand and scheduled to repeat into a chosen channel.
- The server, not only the app, refuses a call from anyone but the owner.

## Non-goals and anti-goals

- No team-created or shared Buds, no shelf, no create flow, no `@` entry for other people's Buds.
- A called Bud never reads or posts the owner's private data without the owner pressing Post.
- Another member's mention of a Bud never runs it; it answers that only the owner can call it.
- No change to what a Bud can access: calling it into a channel grants the channel nothing.

## Approaches considered

1. Hide old workspace Buds and keep their data. Rejected: the product has not launched, so
   keeping dead rows only adds code paths.
2. Convert workspace Buds into personal Buds. Rejected for the same reason, and it merges
   data of several people.
3. Remove them (chosen by the owner). Remove the code paths now; the owner clears hosted
   staging rows in a migration they apply.

For privacy the owner chose "owner's access, preview first" over posting directly or limiting
the Bud to channel context. For enforcement the owner chose app and backend together.

## Slices, in order

1. Backend (`Aedrova_site`, owner approves push and migration): a call record
   (workspace, channel, owner, prompt) accepted only when the caller is the Bud's owner;
   reply held as a private draft; a Post action that writes the channel message with a
   "Bud of <owner>" author; mention token for a Bud resolves to its owner and rejects others.
2. Desktop "Call my Bud" in a channel: prompt, private draft preview, Post or Discard,
   Bud-attributed post, and a plain notice when someone else mentions a Bud.
3. Remove workspace Bud creation and use from the desktop: Bud shelf, setup flow, selector,
   `@dot:` mention entries and their tests. The Bud conversation page (redesigned in
   `codex/bud-dots-shell`) hosts the personal Bud.
4. Scheduled reports: an owner schedules a repeating report from their personal Bud into a
   channel; same preview rule applies to the first report, then the owner's standing approval
   covers later runs (to confirm when this slice starts).
5. Migration to drop workspace Bud tables and functions on hosted databases (owner applies).

## Affected in-flight work

- `codex/channel-bud-tasks` (mention starts a workspace Bud task) and
  `codex/autonomous-buds-1..4` (workspace Bud tasks, daily #general reports) are built around
  workspace Buds, unmerged. They need to be re-aimed at personal Buds before merging, or
  dropped.

## Left to the builder

Names of the new call table and functions, the exact draft/post states, the report schedule
format, and how channel members see a Bud post.
