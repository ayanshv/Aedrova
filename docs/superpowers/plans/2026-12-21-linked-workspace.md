# Linked Workspace Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Collaborate/Build tab switch with one workspace where a Bud session docks beside its channel and reads that channel's context directly.

**Architecture:** A session is born from a channel message ("Hand to Bud") or from Home. It carries a `SessionContext`: an explicit, removable list of items pulled from its source channel, optionally following new messages. The existing `agents.context.gather` stays the only path that reads the workspace; `SessionContext` narrows and pins what it returns. The UI is a docked session pane (Preview, Changes, Logs, Context) in `chat_page`'s `row` layout, plus sessions nested under channels in the sidebar and a Home page.

**Tech Stack:** PySide6, pytest (offscreen), existing `agents/context.py`, `desktop/builds.py`, `desktop/window.py`, `desktop/build_tab.py`.

**Spec:** Approved mocks in `outputs/ui-fusion-concept/system/` (`session-*`, `context-*`, `build-*`, `preview-*`, `share-*`, `settings-*`) and the style notes in `docs/openai-workspace-plan.md`. Palette and type: Alloy, OpenAI and Cursor rules merged in `system/sys.css`.

## Global Constraints

- Never add Claude co-author lines to commits. Commit only when the user asks.
- Run every test offscreen: `export PATH="$PWD/.venv/bin:$PATH" PYTHONPATH=src QT_QPA_PLATFORM=offscreen`. Skip `tests/test_open_result.py` (segfaults). Do not edit source during a full-suite run.
- A Bud reads only the channel its session came from, plus items the owner adds by hand. Direct messages and other channels never enter a session. A Bud acts only for its owner (see `docs/handoff-buds-codex.md`).
- Keep `gather`'s checks: `authorize`, the credential scan in `add`, the 8 MiB `MAX_CONTEXT_BYTES`, `revalidate`.
- Composer behaviour stays: Enter sends, Shift+Enter newline, auto-grow, `.md` card for long text, dictate when empty and send arrow when text exists, @mention Buds, Ask for approval.
- Accent `#1C1F26`; light palette paper `#F7F7F4`, putty `#F2F1ED`, ink `#26251E`; action blue `#006EFF` only for progress, Share and Copy link. One font and one colour per headline.
- Do not rebuild or replace the owner's running app. Packaging needs owner approval. Tell the owner explicitly about any manual step (AGENTS.md).
- Known baseline failures that are not ours: `test_database_coverage` grants test, `test_design_foundations` radii/timings, the two composer tests in `test_shell.py`.

## Review Focus

- Context items from another channel or a DM are rejected, even if the id is passed by hand. Expect `PermissionError`.
- An item holding a credential fails the whole session start with the existing message, with no partial context.
- Removing every item still starts a session and says "No channel context" rather than silently reading more.
- Turning "Following" off stops new messages immediately; a message arriving mid-removal is not added back.
- A deleted or edited source message updates or drops its item instead of leaving stale text.
- Signed-out demo mode: Hand to Bud saves locally and says agent execution is not connected; no crash on empty snapshots.

---

### Task 1: Fix the two Build-tab regressions

**Files:**
- Modify: `src/aedrova/desktop/build_tab.py`, `src/aedrova/desktop/window.py`
- Test: `tests/test_call_bar.py::test_call_bar_replaces_meeting_tab_and_routes_modes`, `tests/test_release_baseline.py::test_pulse_is_not_exposed_and_primary_navigation_survives`

**Interfaces:**
- Produces: a green baseline. Later tasks remove `ModeSwitch`, so only fix what blocks them.

- [ ] **Step 1: Run both tests and read the failure messages**

Run: `pytest -q -p no:cacheprovider --tb=short tests/test_call_bar.py::test_call_bar_replaces_meeting_tab_and_routes_modes tests/test_release_baseline.py::test_pulse_is_not_exposed_and_primary_navigation_survives`
Expected: FAIL; note which header or navigation assertion breaks.

- [ ] **Step 2: Fix the cause in `build_tab.install` or `_sync_tools`** (header index shifted by the mode switch, or `primary_navigation` hidden when it should show). Do not change the tests' intent.

- [ ] **Step 3: Run both plus `tests/test_build_tab.py`**
Expected: PASS.

- [ ] **Step 4: Commit** (only if the user asked): `git add src tests && git commit -m "fix: keep header and navigation tests green with the build tab"`

### Task 2: Session context model

**Files:**
- Create: `src/aedrova/agents/session_context.py`
- Test: `tests/test_session_context.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class ContextItem: kind: str  # "message" | "decision" | "file" | "thread"; ref: str; channel_id: str; label: str; preview: str; added_at: float; live: bool = False`
  - `class SessionContext: __init__(channel_id: str, items: list[ContextItem] | None = None, following: bool = True)`; `items -> tuple[ContextItem, ...]`; `add(item) -> None` (raises `PermissionError` if `item.channel_id != self.channel_id` and not `manual=True`); `remove(ref: str) -> None`; `follow(message: dict) -> ContextItem | None`; `words -> int`.
  - `select_items(channel_id: str, anchor_id: str, messages: list[dict], pins: list[dict], files: list[dict]) -> list[ContextItem]`: the anchor message, its thread, pinned Decisions, files shared in the channel; nothing else.

- [ ] **Step 1: Write failing tests** `test_select_items_takes_anchor_thread_decision_and_files`, `test_add_from_other_channel_raises_permission_error`, `test_follow_adds_new_channel_message_when_following`, `test_follow_ignores_messages_when_off_or_from_dm`, `test_remove_is_final_even_if_follow_replays_the_message`.
- [ ] **Step 2: Run them** (`pytest tests/test_session_context.py -v`). Expected: FAIL, module missing.
- [ ] **Step 3: Implement the module.** Keep removed refs in a private set so `follow` skips them. `preview` truncates to 160 characters.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Commit** if asked.

### Task 3: Feed the session context through `gather`

**Files:**
- Modify: `src/aedrova/agents/context.py` (`gather`, ~lines 67-395), `src/aedrova/desktop/builds.py` (worker around lines 95-135)
- Test: `tests/test_context_retrieval.py` (extend)

**Interfaces:**
- Consumes: `SessionContext` (Task 2).
- Produces: `gather(..., pinned: tuple[ContextItem, ...] = ())` writes pinned items first, labelled `source: "session"`, before searched evidence; the builds worker passes `pinned=` and also stops skipping channel context when `standalone=True` and a `preferred_channel` is given.

- [ ] **Step 1: Write failing tests** `test_pinned_items_come_first_in_the_context_text`, `test_pinned_item_with_credential_fails_the_whole_gather`, `test_pinned_item_from_unauthorized_channel_raises_permission_error`, `test_empty_pinned_reads_only_preferred_channel`.
- [ ] **Step 2: Run them.** Expected: FAIL (unknown keyword `pinned`).
- [ ] **Step 3: Implement.** Reuse `add()` so the credential scan and size limit apply. Check each item's `channel_id` against `authorize(...)`'s set.
- [ ] **Step 4: Run `tests/test_context_retrieval.py` and `tests/test_builds.py`.** Expected: PASS.
- [ ] **Step 5: Commit** if asked.

### Task 4: Hand to Agent or Bud from a message

**Files:**
- Modify: `src/aedrova/desktop/conversation.py` (message hover actions), `src/aedrova/desktop/window.py` (new `hand_to_bud(message_id)`), `src/aedrova/desktop/build_tab.py`
- Test: `tests/test_session_handoff.py`

**Interfaces:**
- Consumes: `select_items`, `SessionContext`, `window.start_agent_request(text, composer=...)`.
- Produces: `window.hand_off(message_id: str, to: str) -> str | None` where `to` is `"agent"` or `"bud"`; returns the new session id. The hover bar shows a dark split pill, "Hand to Agent" primary (the main agent does the building) with a menu entry "Hand to Bud" (the signed-in user's own Bud, for personal work). Both build the same `SessionContext`; only the recipient differs (`to="agent"` calls `start_agent_request` with the workspace nickname mention, `to="bud"` with the Bud mention). Signed out: saves locally, `window.notify("Saved locally. Agent execution isn’t connected in demo mode.")`, returns `None`.

- [ ] **Step 1: Write failing tests** `test_hand_off_to_agent_builds_context_from_the_message_channel`, `test_hand_off_to_bud_uses_the_own_bud_mention`, `test_hand_off_signed_out_notifies_and_returns_none`, `test_hover_bar_shows_hand_off_in_channels_but_not_dms`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement** the method and the hover pill; the request text is the anchor message, the Bud is the signed-in user's own Bud.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Commit** if asked.

### Task 5: Docked session pane with Context tab

**Files:**
- Create: `src/aedrova/desktop/session_pane.py`
- Modify: `src/aedrova/desktop/window.py` (`chat_page` `row` layout near lines 640-680, `all_composers`), `src/aedrova/desktop/openai_look.py`
- Test: `tests/test_session_pane.py`

**Interfaces:**
- Consumes: `SessionContext`, `BuildPreview` from `build_preview.py`, diff view from `review_panel.py`.
- Produces: `class SessionPane(QFrame)` (objectName `SessionPane`), `open(session_id: str, context: SessionContext) -> None`, `set_tab(name: str) -> None` for `"preview" | "changes" | "logs" | "context"`, `remove_item(ref: str)` wired to the ✕, `following_toggled = Signal(bool)`; header shows "Posted in # channel" and a Share button; footer shows "N items · W words" and "Add from channel".

- [ ] **Step 1: Write failing tests** `test_pane_hidden_until_a_session_opens`, `test_context_tab_lists_items_with_remove_buttons`, `test_remove_button_removes_the_item_and_updates_the_footer`, `test_following_switch_off_stops_adding_messages`, `test_pane_width_collapses_on_narrow_windows`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement the widget** using the QSS from `outputs/ui-fusion-concept/system/link.css` (6px cards, 12px for rows, pills 999px, `--rule` borders as `border`).
- [ ] **Step 4: Run them plus `tests/test_shell.py`.** Expected: PASS apart from the known baseline.
- [ ] **Step 5: Commit** if asked.

### Task 6: Sidebar sessions and Home; retire the mode switch

**Files:**
- Modify: `src/aedrova/desktop/build_tab.py` (rewrite as Home page), `src/aedrova/desktop/sidebar_shape.py`, `src/aedrova/desktop/window.py`, `tests/test_build_tab.py`
- Test: `tests/test_build_tab.py`, `tests/test_sidebar_sessions.py`

**Interfaces:**
- Consumes: `SessionPane.open`, `window.hand_off`.
- Produces: `BuildPage` becomes `HomePage` (title "What are we building?", composer, chips, search + Last edited + Created by, session grid). Sessions list under their channel with a status dot and `n/m` step count; clicking one calls `SessionPane.open`. `ModeSwitch` is removed; `window.set_mode` is deleted.

- [ ] **Step 1: Write failing tests** `test_home_composer_start_uses_the_active_channel_as_preferred_channel`, `test_session_rows_nest_under_their_channel`, `test_clicking_a_session_row_opens_the_pane_without_changing_pages`, `test_mode_switch_is_gone`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Move the three chips and the `submit` logic from the old `BuildPage`. Demo mode shows the session grid empty with "No sessions yet".
- [ ] **Step 4: Run `tests/test_build_tab.py`, `tests/test_shell.py`, `tests/test_workspace_chat.py`.** Expected: PASS apart from baseline.
- [ ] **Step 5: Commit** if asked.

### Task 7: Restyle to the merged theme and mock the remaining screens

**Files:**
- Modify: `src/aedrova/desktop/theme.py`, `openai_look.py`, `workspace_settings.py`, `dialogs.py` (Share), `settings_rows.py`
- Test: existing theme/contrast suites; new `tests/test_share_dialog.py`

**Interfaces:**
- Produces: LIGHT/DARK tokens from `sys.css` (paper, putty, ink, rule at 10%); Share dialog with Invite by email, people with access levels, "Anyone in <team>" and "Public with the link" (default Off) and Copy link; Settings grouped as Account / Workspace / Codebase / Integrations with rounded row cards.

- [ ] **Step 1: Write failing tests** `test_share_dialog_public_link_defaults_off`, `test_copy_link_copies_the_session_url`, contrast tests for the new tokens in both themes.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement** tokens, then the Share dialog, then the Settings grouping.
- [ ] **Step 4: Run `pytest -q -p no:cacheprovider tests/test_contrast.py tests/test_dark_theme.py tests/test_design_system.py`.** Expected: PASS.
- [ ] **Step 5: Commit** if asked.

### Task 8: Capture and full suite

**Files:**
- Modify: `outputs/ui-fusion-concept/capture_build.py`

- [ ] **Step 1: Capture** home, channel with session pane (Changes and Context tabs), share, settings, in light and dark. Look at every image against the `system/*.png` mocks and list differences.
- [ ] **Step 2: Run the full suite** once, skipping `tests/test_open_result.py`. Expected: only the four baseline failures.
- [ ] **Step 3: Report** to the owner with the images, remaining differences, and any manual action (no packaging or installer rebuild without approval).

## Self-review notes

- Spec coverage: context pulled from the channel (Tasks 2, 3, 4), visible and removable (5), live follow (2, 5), no tab switch (6), sessions linked both ways (4, 6), remaining screens (7).
- Not planned here: Preview tab content for non-web projects, Billing/Buds/Previews/Directory settings pages, Meetings and Search restyle. Add a follow-up plan once the shell lands.
- Open question for the owner: whether live follow should default on for sessions started from Home (no source message). Plan assumes on, scoped to the active channel.
