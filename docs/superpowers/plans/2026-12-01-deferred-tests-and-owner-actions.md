# Deferred tests and owner actions for the agent-builds work

The owner asked (2026-12-01) to leave all tests and owner actions until every slice is built.
Nothing here has been run or requested yet. Slice 1 tests already exist and passed (1924 in
the last full run) before slice 2 began; slice 2 code has not been run against them.

## Slice 2 tests still to write and run

- `BranchCard` states: uncommitted (Commit and Undo shown), committed (Push, Push and open pull
  request, Undo), pushed (no Undo), pull request opened (Open on GitHub), undone, and failure
  text shown without losing the buttons.
- `GitAction` runs off the interface thread and reports `done` or `failed`.
- `branch.act` for commit, push, pull request; `branch.summary` for committed and uncommitted
  work, including untracked and binary files.
- `StepChecklist` lines: "Opening your project folder" seeds the build flow and relabels the
  first step; "Working on branch X" relabels "Making changes".
- `BuildJob` branch outcome carries `branch_run`, `commit_message`, `summary`, `changed`, and the
  reply adds a `BranchCard` only when files changed, and never for a Bud or teammate run.
- Existing `tests/test_branch_build.py::test_branch_reply_says_where_the_work_is_and_offers_no_apply_card`
  asserts no `DeliveryCard`; extend it to assert the `BranchCard` appears.
- Reduced motion: card fades instead of rising.

## Whole-project checks at the end

- Full suite offscreen, lint and format.
- Visual check of the card in light and dark themes at the real window sizes.
- `test_bud_chat::test_coworker_picker_creates_and_reopens_server_dm` failed once in an earlier
  full run and also without these changes applied: confirm whether it is flaky.

## Owner actions, all deferred

- Connect a GitHub account on a test repository and send one real mention in Full access mode
  to certify push and pull request live. Blocks claiming push works.
- Run a signed Windows build on a Windows machine to certify the Windows scratch folder move.
- Slice 3 (when built): grant Aedrova Screen Recording on macOS, certify window capture on Windows.
- Build a new signed installer before trying any of this outside this checkout.

## Slice 3 (run the app, look at it): built, nothing run yet

What exists: `src/aedrova/runner/` (policy, process, capture, controller, bridge, mcp_server,
shots), the agent tools `app_start`, `app_status`, `app_logs`, `app_screenshot`, `app_stop`, the
browser panel allowing only the running app's own `localhost` ports, saved screenshots, a
`ShotsStrip` of thumbnails in the reply, and `--run-mcp` for the packaged app.

### Never executed, so treat as unverified

- The macOS sandbox profile in `runner/policy.py::sandbox_profile` has never been run. A syntax
  error would make every `app_start` fail. First check: start `python3 -m http.server` through it.
- The window list uses `osascript -l JavaScript` with `CGWindowListCopyWindowInfo`; the output
  shape is unconfirmed on this macOS.
- `screencapture -l` and the Screen Recording check (`CGPreflightScreenCaptureAccess`) are unconfirmed.
- Codex has never been run against the `aedrova_run` tool server.

### Limits to decide on

- Included AI (managed) builds cannot use the run tools, same as the browser tools. Most beta
  testers use included AI, so they will not see slice 3 until that is solved.
- Windows: running the app is refused with a plain message, because there is no sandbox yet.
  Needs a Windows sandbox design and a Windows machine.
- Auto and Full access start the app without a prompt; Ask shows the exact command. The design
  said "after first-ever consent". I used the allowance itself as the consent.
- The app stops when the run ends. Leaving it running for the person is not built.

### Tests to write

- `check_command`: pipes, chains, `sudo`, `curl`, `git`, paths outside the project, `..`, empty.
- `sandbox_profile` text: writes only in project and temp folders, `.git` denied, private paths denied.
- `check_url(local_ports=...)`: only listed loopback ports pass; `localhost:other` and private
  ranges still refused; ports are cleared when the run ends.
- `RunController` with a fake process: ask vs auto vs full, refusal before approval, no window,
  no permission, screenshot saved and emitted.
- Bridge: wrong token refused, action not in the run set refused.
- `ShotsStrip`, `StepChecklist` lines, `shots.new_folder` pruning, `BuildJob` outcome `screenshots`.
- Real run on this Mac: a tiny web app and a tiny native window app, both screenshotted.

### Owner actions (deferred)

- macOS: turn on Screen Recording for Aedrova in System Settings, Privacy and Security, then
  reopen it. Blocks screenshots of native windows only.
- Windows certification of anything in this slice cannot happen until a sandbox exists.

## Slice 4 (one clarifying question): built, nothing run yet

What changed: the planning instructions now say to look before asking, ask at most one question
with one field (a single choice with the recommended option first), and state assumptions for
anything else. `clarification_question` keeps only the first field. Once the person has answered
(the request carries a `Clarification` exchange) the agent is told not to ask again, and if it
does anyway the plan is re-requested once, then a plain error. A single-choice question is
answered by one tap. Background mentions already continue from plan to build without approval.

Existing tests that will now fail and need updating:
- `tests/test_background_builds.py::test_agent_question_pauses_build_until_answered` sends a
  three-field question and expects all three answers; it should expect one field.
- Any test asserting the old "at most four fields" wording in the plan prompt.

Tests to write: a two-field question is cut to one; a second question after an answer triggers
one re-plan and then the plain error; the already-answered sentence appears in the prompt only
after an answer; one tap on a single-choice chip sends, a typed answer still works, a text-only
question needs Send; the answer then continues straight to the build without a plan approval.

Not verified: whether the real model obeys "one question" and "do not ask again". That needs a
live Codex run.

## End-of-slices pass: result (2026-12-01)

Full suite offscreen: 2008 passed, 1 failed. The one failure is
`tests/test_bud_chat.py::test_coworker_picker_creates_and_reopens_server_dm`. It failed with
none of this work applied (the other session's uncommitted changes only) and passed in one full
run, so it is not caused by the agent-builds work. It needs its own look.

New tests: `test_run_policy.py`, `test_run_controller.py`, `test_branch_card.py`, additions to
`test_branch_build.py`, `test_background_builds.py` and `test_browser_policy.py`.
Verified for real on this Mac: the sandbox profile parses and holds (project writes work; writes
outside, credential reads and outside network are blocked; local ports still open), and the
window-list script returns valid data. Not verified: a real native-window screenshot (it would
photograph your screen), a real Codex run using the tools, GitHub push and pull request live.
Bugs the tests found and fixed: step label never changed after a screenshot, an empty
private-path list made an invalid sandbox profile, runner subprocess calls lacked a text encoding.
