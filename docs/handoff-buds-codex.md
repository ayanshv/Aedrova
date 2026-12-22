# Handoff to Codex: Buds redesign (Dots-style)

Written Dec 20 2026. Work so far was done by Claude Code sessions. Nothing here is pushed, merged to `main`, packaged or released.

## Goal

Make Buds feel like a real coworker, close to ChatGPT Dots (reference: https://www.youtube.com/watch?v=HyOg_PdrvGg and https://help.openai.com/en/articles/20001530-getting-started-with-your-dot). Keep Aedrova identity, data contracts and working features. Show a status (sent, read, typing, working, completed, failed) only when a real event backs it. Never imply a connection or capability that does not exist.

## Branches (all local, none pushed)

| Branch | Tip | What it holds |
|---|---|---|
| `codex/shell-redesign` | `268059f` | Base for everything below. Shell redesign, composer fixes, dictate/send control, sunset working spot, calmer sidebar, compact tooltips. |
| `codex/bud-dots-redesign` | `026e7dc` | Bud rail character editor, access explainer before connecting, hover Reply that quotes into the composer, team Bud first run (bubbles over colour wash, optional connect card, starter questions, nothing saved), calm blue sent bubble. |
| `codex/bud-dots-shell` | `5c2bbb0` | On top of the redesign branch: a Bud conversation as a main-window page with left rail, status pill, switcher and recents; monochrome Dots palette (white or `#212121` canvas, hairline borders, 24px composer, 24px message gaps). |

`codex/shell-redesign` is an ancestor of `codex/bud-dots-shell`. The main checkout is currently on `codex/bud-dots-shell`.

## Known state of the working tree

Six files show as modified only from formatter noise (`bud_watch.py`, `dot_analysis.py`, `open_result.py`, `review_diff.py`, `workspace_usage.py`, `zen_onboarding.py`). Run `git checkout -- <file>` on them. Do not run `ruff format` over the whole `src/aedrova/desktop` folder; format only files you change. `.claude/`, `launch-video/`, `outputs/` are intentionally untracked.

## Tests

Run offscreen so Qt windows do not grab the owner's typing:

```bash
cd /Users/ayanshvarma/Documents/Aedrova
export PATH="$PWD/.venv/bin:$PATH" PYTHONPATH=src QT_QPA_PLATFORM=offscreen
python -m pytest -q -p no:cacheprovider tests/<file>.py
```

- Skip `tests/test_open_result.py`: it segfaults the run (pre-existing).
- Last report on `codex/bud-dots-shell`: 615 passed, 2 failed in `tests/test_shell.py` (`test_enter_sends_shift_enter_newline_and_blank_is_ignored`, `test_composer_grows_and_returns_to_compact_height`). The session says they fail without its changes too. Not independently checked.
- macOS has no `timeout` command. Full suite takes about 11 minutes.

## Not done or unverified

- Visual quality of the Bud shell is unconfirmed. Only 4 of 8 screenshots were viewed, none after the new palette. Capture and review light and dark at 900x680 and 1280x800 before trusting it.
- Nothing was checked in the real running app or a signed-in workspace.
- Hover-hidden row actions are not built.
- The personal Bud chat still opens as a pop-up (new colours only).
- The sent-message bubble on the shell branch is still blue.
- Activity detail timeline, Files empty state, connections list states and the full first-run path need review against real Bud data and synthetic fixtures.
- Backend-dependent: read receipts, typing indicator and scheduled or proactive runs need real events. Do not simulate them.

## Rules from the owner

- Read `AGENTS.md`, `.cursor/rules/manual-actions.mdc`, `.cursor/rules/product-writing.mdc`.
- State any action the owner must take, with exact steps and what stays blocked.
- No Claude or other co-author lines in commit messages.
- Never print credentials. Never enter passwords. If macOS Keychain asks, the owner clicks Allow.
- Do not rebuild or replace the owner's running app without approval. Building the DMG or Windows zip needs approval.
- Do not start unsolicited tasks or send external messages while testing.
- Current stage: Apple signing, notarization and Sign in with Apple pending. The wordmark SVG was derived by Claude; the owner may supply the real one.

## Useful tooling

- `scripts/capture_states.py`, `capture_bubbles.py`, `capture_sidebar.py`, `capture_pages.py`, `capture_spot.py`: offscreen screenshots into `work/redesign/<name>/` (gitignored).
- Packaging: `/tmp/graphite-build.py` may be gone; it copied the tree into `work/graphite-live-<rand>/` and ran `scripts/package_desktop.py` with the project venv Python (not Xcode's). Owner approval is required before running it.
- Key files: `src/aedrova/desktop/bud_chat.py`, `bud_dms.py`, `dots.py`, `personal_bud.py`, `bud_art.py`, `teammate_habitat.py`, `conversation.py`, `connected.py`, `agent_runs.py`, `run_card.py`, `run_timeline.py`, `theme.py`.

## Suggested first steps for Codex

1. Clean the six formatter-noise files, run the focused Bud tests, and confirm the two `test_shell.py` failures against `codex/shell-redesign`.
2. Capture all eight Bud screenshots in both themes and fix what looks wrong.
3. Decide with the owner whether the sent bubble stays blue or follows the monochrome palette.
4. Build hover row actions and move the personal Bud chat into the page shell.
5. Review truthfulness of every status against real events.
