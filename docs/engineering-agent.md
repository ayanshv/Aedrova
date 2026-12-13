# How the Aedrova build agent works

Updated 2026-12-12. Design: `docs/superpowers/specs/2026-12-03-engineering-agent-design.md`.

## Model selection

The Included AI message composer and Build dialog show Aedrova Auto. Free uses
Claude Haiku 5.5 through Auto. Paid seats can also choose a model directly. For a
paid seat, Auto uses GPT-6.2 Sol for builds and general requests. For research it
uses GPT-6.3 Astra when available. Astra and Fable carry higher-usage warnings.

A selected model stays attached to queued builds and retries. The gateway enforces
plan access and model rates. Each paid account gets $2 of AI usage per rolling
week across its workspaces, subject to its five-hour and monthly limits.

OpenAI builds use the Codex runtime. Anthropic builds use the Claude Agent SDK.
Both execute through Aedrova's existing project permissions. Included AI build
requests use the model's approved reasoning setting. Local provider sign-in uses
the existing Codex runtime and its provider configuration.

## Bud collaboration

The build agent can search current workspace activity, see the workspace's Bud
roster, and propose a private task for a specialist. An approved assignment saves
a private Bud question and returns a task ID. The agent can continue working and
retrieve the task's progress and report, then include the earlier task ID in a
follow-up. Repeating the same assignment from the same run reuses its task.
Concurrent execution uses the workspace's existing workflow slots. If they are all
occupied, Bud assignments stay queued and retry when capacity frees up.
Buds use the same activity index and can read earlier task reports belonging to
the same requester and workspace. Reports and excerpts are treated as evidence.

Workspace documents and meeting records use the build's existing permission-checked
retrieval. The Bud worker sees activity, approved assignment details, and its
role's connected sources. The build agent can include relevant excerpts and source
references in the assignment preview. Private conversations and local project files
are scoped to their original owners or runs.

## The lifecycle of a request

1. A mention or the Build dialog queues the request in the local run ledger
   (`agents/ledger.py`).
2. `ContextJob` gathers the permission-checked workspace evidence for the request
   (`agents/context.gather`).
3. `BuildJob` plans (read-only), then builds on an `aedrova/<task>` branch of the real project
   when the folder is a clean Git repository, otherwise in a private copy.
4. The prompt carries the request, the instructions, this computer's tools and a project map.
5. Codex runs with three tool servers, each a loopback bridge with a per-run token:
   `aedrova_browser`, `aedrova_run` (build only) and `aedrova_workspace`.
6. Aedrova records every command and its exit code as Codex reports it, commits on the agent
   branch as far as the access mode allows, and appends the checks it saw run to the reply.

## What changed on 2026-12-03

- **Network.** One allowlist (`agents/network.py`) of package registries, source hosts and
  documentation sites, on both platforms. Other hosts are refused; direct sockets are blocked by
  the sandbox; loopback stays open for dev servers.
  - macOS: Codex's own domain proxy enforces the list.
  - Windows: Codex's sandbox has no domain filter, and turning its network on opens everything.
    So the sandbox stays offline, and `agents/egress_proxy.py`, Aedrova's own proxy on
    127.0.0.1, applies the same list. Verified on a real Windows runner: PyPI and npm reachable;
    `example.com`, a no-proxy request and a raw socket refused.
- **Durable sessions.** A build's Codex home lives under the ledger folder
  (`sessions/<run id>`) on macOS. On Windows it is the one lasting Codex home, because it also
  holds the sandbox setup; a finished run deletes only its own thread there, and kept sessions
  older than 14 days are pruned. The thread is not ephemeral. The ledger keeps the thread, branch
  and folder. An early stop or dropped connection resumes the same thread up to three times
  while each attempt made progress. A run stops after 15 minutes with no provider event, or
  after 3 hours in total. Retry on a stopped run in Work history resumes the saved session on
  its branch. The sign-in copy is deleted after every attempt; the session folder is deleted
  when the run completes.
- **Project map.** `agents/project_map.py` reads languages, frameworks, package managers, entry
  points, scripts and the project's own test, lint, type-check and build commands from the
  files, cached by Git tree and status. It goes in the prompt and is a tool.
- **Workspace tools.** `agents/workspace_tools.py` (in the app) and `agents/workspace_mcp.py`
  (the tool server process): `project_map`, `workspace_search`, `workspace_read`,
  `connected_resources`, `github` (read-only issues, pull requests, reviews,
  commits through the person's `gh` sign-in), and `checkpoint`, `list_checkpoints`,
  `restore_checkpoint` during builds.
- **Checkpoints.** `agents/checkpoints.py` saves the working tree as a commit object under
  `refs/aedrova/checkpoints/<branch>/<n>` with a private index. It never moves the branch or
  the person's staged files, skips secret and ignored files, and is deleted with the branch.
- **Observed checks.** `agents/checks.py` classifies observed commands as tests, lint, type
  check or build and appends their real results to the reply.

## Security boundaries

- Tool servers hold only a random token; every action is checked inside the app.
- Connector and GitHub tokens stay in the app. Tool output with a credential is withheld.
- Workspace content, files, web pages and tool output are labelled untrusted evidence.
- Filesystem: write only in the project (or the copy), `.git` read-only, `.env*`, credential
  stores and browser profiles denied.
- The agent cannot commit, push or switch branches itself. Aedrova does that on the agent branch
  only, by access mode, and never force-pushes or pushes the default branch.

## Known limits

- Figma and Notion reach the agent only as workspace evidence from an AI teammate's own
  connection; there is no workspace-level connector for the main agent. There is no Linear or
  Supabase connector.
- Windows has the same capabilities. The live agent loop on Windows is verified by the manual
  "agent scenarios" CI job, which needs the `OPENAI_API_KEY` repository secret.
- Codex's own multi-agent feature stays off.
