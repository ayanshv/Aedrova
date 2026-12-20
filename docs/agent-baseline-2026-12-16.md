# Desktop agent baseline, December 16

## Measurements

Run `PYTHONPATH=src .venv/bin/python scripts/benchmark_project_evidence.py` on the same machine.
Five extractions from a fresh directory of 5,000 small Python files took
95.1, 94.2, 94.6, 101.1 and 101.6 ms. With directory entry metadata reused,
they took 18.9, 17.9, 18.1, 18.8 and 25.0 ms. Keep the median below 50 ms on
this fixture. Git inventory, deep trees, network drives and model calls need separate runs.

The staging health GET returned HTTP 200 in 180 ms once. No authenticated inference was measured.
Desktop debug logs now report elapsed seconds from analysis entry to first reply callback
and job completion. These exclude local greetings. A callback can precede first paint.

## Execution inventory and priorities

1. Managed chat passes streamed bytes through the site gateway. Desktop replies parse
   provider deltas, publish at most every 50 ms during generation and flush the tail.
   The first update goes straight to the existing reply row. Direct chat now skips
   the extra model request for checklist labels when neither sources nor project files
   are requested. Measure median and p95 from submission through first paint with
   matched prompts, model and region before changing routing.
2. Local Codex builds read pipes through selectors or reader threads. The parser now
   splits each batch once and checks cancellation between records. Command start,
   completion, exit codes and file events are available. Agent messages and aggregated
   output arrive on item completion in this path. Verify provider support for finer
   events before changing the timeline. Measure first tool start, duration and gaps.
3. Keep RunLedger session and check records, review panel and approval cards as the
   sources for recovery, evidence and decisions. Verify replay after disconnect,
   duplicate events, workspace switches and interrupted approvals before rollout.
4. PromptCard sends one answer set through the existing submitted signal. Multi-field
   cards now page through questions. Single required choices keep one-click submission.
   Verify durable question recovery and Bud parent attribution across providers.
5. Run interactive Mac and Windows checks for long output, light and dark layouts,
   composer focus, file diffs and memory growth. Offscreen Qt coverage is partial.

## Native Mac follow-up

AedrovaWindow ran on Cocoa with an isolated account fixture and a signed-in Codex
app-server process. The project was disposable. The first two runs stopped at the
test deadline waiting for approval. The next three built hello.py and test_hello.py
and ran unittest. The harness allowed individual fixture reads and local test commands.
No changes were applied back to the source folder.

| Run | First desktop text callback | First terminal callback | Time to status sample |
| --- | ---: | ---: | ---: |
| Light | 5.76 s | 31.27 s | 38.59 s |
| Dark | 6.49 s | 32.67 s | 43.39 s |
| Dark with review connection | 4.64 s | 32.17 s | 41.34 s |

The last two samples include a 1.6 second wait for UI layout. These measurements
include approvals and provider variability. They establish no end-to-end speedup.
The first dark run exposed a missing fixture connection for review and clipped
controls. The last run opened the real review panel with the fixture connection
and showed both changed files. The app-server transport receives incremental text
and command output, unlike the separate command-line fallback described above.

## Follow-up verification

A native macOS run with real Codex and a synthetic workspace displayed a greeting
question. The harness answered Hello. The next planning turn resumed the identical
thread ID. The implementation turn ran separately, as intended. The app reported
passing checks and opened the two-file review after 45.16 seconds including the
layout wait. The source folder stayed untouched. The fixture did not publish anything.

The queue can restore unanswered questions after interruption. A read-only Codex
thread can be reused when the account, workspace, saved project settings, channel
scope, model and evidence match. Cancellation discards the pending question.
The local ledger does not replay all terminal output.

The authenticated staging rerun passed all 19 checks, including two-account Bud
history isolation, revoked access, private uploads, cancellation, provider preflight
and fixture cleanup. This did not run paid inference or a hosted autonomous Bud task.
The backend suite passed 738 checks against a clean archive of local origin/main
at 696bb79. A real loopback HTTP server held streams open for 45 seconds. The two
disconnect tests verified retry before visible output and no replay after partial text.

The desktop recovery suite passed 188 checks, with four native Windows skips.
The final Cocoa regression run passed 48 checks. Counts overlap. The live Claude
SDK returned a limit error on the signed-in Mac account. No separate paid key was used.
The local login path requires explicit AEDROVA_USE_LOCAL_CLAUDE_LOGIN=1 and does not
override managed credentials. Claude streaming has synthetic SDK coverage only.

On an interactive Windows desktop with the current working tree, Python 3.12,
uv and the pinned Codex runtime installed, run
`uv run --frozen python scripts/verify_windows_agent.py`. The script requires
four actual passes, including window capture, and writes
`outputs/agent-validation/windows.xml`. Only test collection was checked on macOS.
