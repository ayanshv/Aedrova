# The Aedrova agent builds for real: design

Date: 2026-12-01. Status: awaiting owner approval. Nothing is built yet.

## Intent

Today a mention behaves like a chatbot. It plans, builds in a throwaway copy of the project,
and hands back a report that the owner reviews in a dialog. The owner wants the Codex and
Claude Code experience instead: the person prompts, the agent gathers all the context it needs,
clears up anything genuinely unclear, then works on the person's own computer. It reads
sources online, edits the real project, runs it, opens it, shows screenshots, explains what is
happening as it goes, commits and pushes.

## Decisions made by the owner (2026-12-01)

- Workspace: the agent edits the real project folder on its own git branch, not an isolated copy.
- Git authority follows the existing agent allowance, decided per mode (see below).
- Screenshots: real window capture of any app the agent runs, not only web pages.
- Chat: a live step stream, closest to Codex and Claude Code.

## Goals

- One mention goes from prompt to committed work with no extra setup steps.
- The person can see every step as it happens and stop it at any time.
- The agent proves its work with a screenshot of the running app, not only a text claim.
- Every change is undoable by deleting one branch.

## Non-goals

- Agent-to-Bud consultation (already deferred).
- Mobile app simulators and device farms.
- Force pushes, pushes to the default branch, deploys, or touching credentials. These stay
  forbidden in every mode.
- Replacing the Codex provider or adding Claude as a launch dependency.

## Anti-goals

- A run that silently edits files outside the project, or on the person's current branch.
- A screenshot feature that records the screen outside the app the agent launched.
- Claiming checks passed, or a screenshot was taken, when it was not.

## Allowance modes (git and run authority)

| Mode | Edit and test | Commit on agent branch | Push and open pull request | Run app and capture window |
|---|---|---|---|---|
| Ask for approval | asks | asks each time | asks | asks once per run |
| Approve for me | automatic (bounded) | automatic | one approval card in chat | automatic after first-ever consent |
| Full access | automatic | automatic | automatic, branch only | automatic after first-ever consent |

Rules in every mode: branch is `aedrova/<short-task>`, created from the current commit; the
tree must be a git repo and clean (or the agent offers to stash first); never force push, never
push to main or the default branch, never read credential stores. The window capture is limited
to the window of the process the agent started.

## Approaches considered

1. **Extend the Codex exec path in place (recommended).** Keep `codex exec` and the plan, then
   build phases. Change its working directory from the isolated copy to the real folder on a
   branch, relax the sandbox to allow the project and a local dev server, add git and capture
   as Aedrova-owned tools the agent calls, and stream Codex's item events into a step card.
   Builds on the code that already works, so the risk is limited to the new surfaces.
2. **Write a new agent loop inside Aedrova.** Full control of tools and events, but it replaces
   a tested provider integration, and the owner's launch depends on Codex only. Too large.
3. **Keep the copy and add run, screenshot and git on top.** Smallest change, but the copy
   cannot open the real app or push to the real remote, which is the chatbot feel the owner
   rejected.

## Slices (each ships and is tested on its own, in this order)

1. **Branch workspace and git by mode.** New `agents/branch.py`: preflight (git repo, clean tree,
   not detached), create branch, commit after each verified step, push and PR through the
   existing `delivery/github.py` client. `LocalRunner` points at the real folder. The review
   dialog becomes optional: it opens from the summary card, no longer a gate.
2. **Live step stream.** Map Codex item events (commands, edits, web search, messages) to typed
   steps. One growing card in the chat with collapsible detail, Stop, and a closing summary
   with Push and Undo (delete branch) buttons. Replaces the shimmering status line.
3. **Run, open and capture.** Agent tools `run_app`, `open_app`, `screenshot`. Web projects use
   the existing browser panel; other apps use window capture of the launched process on macOS
   (Screen Recording permission) and Windows. Screenshots are stored with the build and shown
   in the card. This slice carries the two owner-only steps below.
4. **Clarify before building.** Tighten the existing planning phase so the agent asks at most
   one short question, only when the answer changes the result, then continues without a
   separate plan approval.

## Constraints and risks

- The current sandbox forbids shell networking and writes outside the copy. A local dev server
  needs loopback only; the design allows loopback and keeps all other network off.
- Windows has a separate sandbox helper (`windows_sandbox.py`); every change needs a Windows
  path and cannot be certified from this Mac.
- Editing the real folder removes the old safety net, so the clean-tree preflight and branch
  rule are mandatory, and a test must prove the agent cannot write to the default branch.
- Window capture on macOS needs a Screen Recording grant that macOS only lets the person give.

## Owner actions this will create (not yet required)

- Slice 3, macOS: grant Aedrova Screen Recording in System Settings, Privacy and Security,
  then reopen the app. Blocks screenshots of native apps, not web projects.
- Slice 3, Windows: run the signed build on a Windows machine to certify capture.
- Slice 1: a real GitHub push and PR from a mention needs a connected GitHub account on a
  test repository. Blocks claiming push works live.
- A new signed installer is needed for the owner to try any of it outside this checkout.

## Left to the builder

File layout inside `agents/` and `desktop/`, event names, the step card styling (follow the
existing design system and the product-writing rules), and test structure. The existing
uncommitted work on the review screen, loader and `open_result.py` stays untouched unless a
slice needs it.
