# Windows build parity: design and plan

Date: 2026-12-03. Branch: `codex/agent-builds`. Reference: `docs/engineering-agent.md`.

## Intent

Windows must build the way macOS does: the same agent, tools, context, network, resume, checks and
interface, with differences only where the operating system forces them. The owner wants it proven
on a real Windows machine, not only by unit tests.

## Parity audit (2026-12-03)

The build system is already one shared implementation. These are identical on both platforms,
because the same Python modules run them:
- Agent: the `codex app-server` loop, plan and build phases, clarifying question, polish rounds,
  approvals by access mode, continuation and idle limits.
- Tools: the workspace tools, project map, checkpoints, observed checks, browser tools and run tools.
- Context: retrieval, branch workflow, GitHub delivery, connectors, routing, the ledger and the
  interface.

Windows-specific adapters that already exist:
- `agents/windows_sandbox.py`: Codex's elevated sandbox, a private scratch folder, a lasting Codex
  home and credential-folder denials.
- `agents/windows_job.py`: kills the whole process tree.
- `runner/policy.py` (`windows_command`), `runner/process.py`, `runner/win_capture.py`: run the
  app in the same sandbox, find its windows and capture them.
- `agents/checkout.py`: line endings.
- `agents/file_lock.py`: Windows file locks.

Codex on Windows runs commands in PowerShell, and its own environment context tells the model so.

Gaps, each with its cause:

| # | Capability | macOS | Windows today | Cause |
|---|---|---|---|---|
| 1 | Package installs and docs from the shell | allowlist via Codex proxy | offline | `network.codex_network(windows=True)` returns `enabled=false` |
| 2 | Resume a stopped run, continue the same thread | yes | no | `BuildJob.keep_session` returns early on win32; `discard_run_state` deletes Codex's `sessions` folder after every run |
| 3 | "Checks Aedrova saw run" | correct | misreads PowerShell-wrapped commands | `checks._inner` unwraps only `sh -c` |
| 4 | Live proof of the agent loop | 9 scenarios | none | no Windows machine with a model sign-in |

There are no differences in the interface: it is the same Qt code. The run sandbox for apps uses no
network on either platform.

## Decisions

- Owner: the live proof runs on GitHub's Windows machines, using an `OPENAI_API_KEY` repository
  secret that the owner adds. It runs only when started by hand.
- Builder's calls:
  - One network allowlist for both platforms. If Codex's proxy does not work inside the Windows
    sandbox, the real-sandbox CI test fails, and Windows goes back to offline with a written reason.
  - On Windows, sessions are kept inside the one lasting Codex home, because the sandbox setup lives
    there. Finished runs delete only their own thread's files. Kept threads older than 14 days are
    pruned.
  - The live scenario harness moves into the repository (`scripts/agent_scenarios.py`), so the same
    scenarios run on macOS and Windows and can be compared.

## Plan

1. `network.codex_network` returns the allowlist on Windows too. Add a real-sandbox test: `pypi.org`
   is reachable through the proxy, `example.com` is refused, and a raw socket is refused.
2. Sessions on Windows:
   - `runtime.forget_session(home, thread)`: deletes the folder on macOS, and only that thread's
     rollout files on Windows.
   - `windows_sandbox.discard_run_state(folder, keep_sessions=True)` keeps `sessions`, prunes old
     ones and removes the sign-in copy.
   - `codex_approvals.session_home` uses the lasting home on Windows.
   - `keep_session` no longer skips Windows.
3. `checks._inner` unwraps `powershell`/`pwsh -Command` and `cmd /c`, and `LOOKS` covers
   `Get-Content`, `Select-String`, `Get-ChildItem`, `Get-Command`, `where`.
4. Add `scripts/agent_scenarios.py` with fixtures in `tests/fixtures/agent_scenarios/`, and a
   `workflow_dispatch` workflow `agent-scenarios.yml`. Its matrix is macOS and Windows. It installs
   Codex 0.155.1, logs in with the secret, runs the scenarios and uploads the JSON results.
5. Run the full suite, the real Windows sandbox job, and then the live scenarios on both platforms.
   Write the parity report.
