# The Aedrova agent as an engineering environment: design

Date: 2026-12-03. Branch: `codex/agent-builds`. Status: awaiting owner approval.

## Intent

The owner wants a mention to Aedrova to work like delegating to Codex or Claude Code: the agent
understands the project, gathers the workspace context it needs, installs what it needs, runs
and checks its work, recovers from failures, and reports only what really happened. This must
land before the next beta installer. The existing interface stays as it is.

## What the audit found (2026-12-03)

The engine is already a real coding agent. `LocalRunner` drives `codex exec` 0.155.1, which
gives the model a shell, `apply_patch` edits, `rg` search and an iterative tool loop. Slice 1 to
4 of the December 1 design added: work on the real project on an `aedrova/<task>` branch, a live
step stream, run-and-look tools (`app_start`, `app_screenshot`, ...) and the in-app browser
through MCP tool servers, and one clarifying question. Workspace evidence (chat, meetings,
memory, attachments), selected and permission-checked by `agents/context.gather`, is written to
one JSONL file the agent can read.

Where it stops the agent from finishing real work:

1. **No network in the shell.** `permissions.aedrova.network.enabled=false`: `npm install`,
   `pip install`, `cargo build` with new crates, and reading docs from the shell all fail.
2. **Runs cannot outlive one attempt.** `--ephemeral` discards the Codex session. One wall-clock
   budget (30 minutes) covers the whole build, and an early stop is continued once at most.
   When the app quits, `Ledger.recover` marks the run `interrupted` and nothing can resume it.
3. **Context is frozen at the start.** The agent reads one JSONL snapshot. It cannot look up a
   meeting, a decision, a GitHub issue or pull request, a Notion page or a Figma file once it
   has started. Connected tools (GitHub, Figma, Notion) are read only for AI teammates, once,
   as a text dump.
4. **No project map.** Every run rediscovers the stack, entry points and test commands, and
   nothing tells the agent which checks the project has.
5. **No checkpoints.** The agent cannot commit (`.git` is read-only by design) and Aedrova
   commits once at the end, so there is no earlier working state to return to.
6. **Validation is advisory.** The report is free text; nothing ties "tests passed" to the
   commands Aedrova actually observed.

Out of reach for this pass and stated as limits: Linear and Supabase connectors do not exist;
Windows has no run sandbox; included-AI builds reach tool servers only through the flattening
relay; Codex's own multi-agent feature stays off.

## Decisions

Owner (2026-12-03):
- Network: an allowlist through Codex's own domain proxy. Package registries, source hosts and
  documentation sites; everything else blocked. Local ports allowed for dev servers.
- Live end-to-end runs may use the owner's local Codex sign-in on throwaway repositories.
- Long runs: keep the Codex session on disk and resume it after a quit, crash or time limit.
  No background daemon.

Builder's calls:
- Keep Codex as the single engine (one execution system, as the standards ask). Extend it.
- Work on `codex/agent-builds`, which the beta installers are built from.
- No interface redesign. New states use existing text, the step stream and answer buttons.

## Approaches considered

1. **Extend the Codex engine with Aedrova-owned tools (chosen).** Codex already does files,
   shell, search and the loop. Aedrova adds what only it can: network policy, durable sessions,
   workspace and connector retrieval, a project map, checkpoints and verified reports.
2. **A new tool-calling loop inside Aedrova.** Full control, but a second execution system, a
   rewrite of tested sandboxing on two platforms, and weeks of work.
3. **Hosted cloud sandboxes.** Isolated and always on, but new paid infrastructure, a data
   residency change and no access to the person's local toolchain.

## Workstreams, in priority order

1. **Network allowlist.** `codex_permissions` turns on Codex's managed proxy with a fixed
   domain allowlist (`agents/network.py`) and local binding. Plan and build phases both get it.
   Verified with `codex sandbox` against an allowed and a blocked host.
2. **Durable sessions.** Drop `--ephemeral`; capture `thread_id` from `thread.started`; keep the
   run's Codex home (included AI) under Aedrova's data folder; store the thread id in the ledger.
   Replace the single wall-clock budget with an idle limit plus a larger overall limit, and
   continue an early stop up to three times while each attempt makes progress. An interrupted
   run can be resumed with `codex exec resume`.
3. **Workspace tool server (`aedrova_workspace`).** A third bridge like the run and browser
   tools; tokens and connector secrets stay in the app. Tools:
   - `project_map`: languages, frameworks, entry points, scripts, test, lint, type-check and
     build commands, important folders. Deterministic, cached by the Git tree, never a model.
   - `workspace_search` and `workspace_read`: search the permission-checked workspace evidence
     (messages, meetings, memory, attachments) for this run and read a source by id.
   - `connected_resources` and `read_resource`: list and read the GitHub, Figma and Notion
     resources this workspace connected, with the stored tokens used only inside the app.
   - `github`: read issues, pull requests and their comments for the project's GitHub remote
     through the signed-in `gh` (read-only).
   - `checkpoint`, `checkpoints`, `restore_checkpoint`: commit to the agent branch only, and
     restore the working tree to one of this run's checkpoints.
4. **Project map in the prompt.** A short map goes in the build prompt with the checks the
   project has, so the agent starts oriented without a full scan.
5. **Verified report.** After the run, Aedrova appends the checks it observed (command, pass or
   fail) to the outcome, and the instructions require the agent to run the project's own checks
   relevant to the change before it reports.

## Security

- Tool servers authenticate with a per-run random token over loopback; every action is checked
  in the app. The workspace server serves only the context already authorized for this run.
- Connector tokens and the GitHub token never enter the model context or the tool server
  process. Tool output passes the credential scanner; matches are withheld.
- Checkpoints and restores refuse any branch other than the run's `aedrova/*` branch.
- The network allowlist excludes arbitrary hosts, so a hostile file cannot send code to an
  attacker's server through the shell.
- Workspace content stays labelled as untrusted evidence in tool output and instructions.

## Acceptance

Automated tests for each workstream. Live scenarios A to G on throwaway repositories in the
scratch folder with the owner's Codex sign-in: understand a codebase, multi-file feature,
broken build fix, feature from a workspace document, long task with interrupt and resume,
failed install recovery, and isolation and secret checks.

## Left to the builder

Module layout, tool argument shapes, cache location, exact limits.
