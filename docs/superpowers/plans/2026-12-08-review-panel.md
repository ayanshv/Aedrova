# Build Review Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the chat's "Review changes" pop-up with a docked right-side panel that shows syntax-coloured diffs, steps through files with ‹ ›, and approves with one click.

**Architecture:** A pure diff-row model (`review_diff.py`) turns a `Change` into rows with Pygments token spans. A `ReviewPanel` widget renders them. The panel drives the existing, never-shown `ReviewDialog` (from `BuildStudio.delivery_review()`) for loading and applying, so the access guard, conflict check, recovery copy and delivery record stay exactly as they are.

**Tech Stack:** Python 3, PySide6, Pygments, pytest + pytest-qt (run with `QT_QPA_PLATFORM=offscreen`).

**Spec:** `docs/superpowers/specs/2026-12-08-review-panel-design.md`

## Global Constraints

- Approve copies the changes into the project folder through `ReviewDialog.apply(confirmed=True)`; no extra confirm pop-up.
- Panel width about 55% of the chat page, minimum 520 px; below 940 px it takes the full width and the chat column hides (same rule as threads).
- Edge shadow: 16 px gradient strip over the chat's edge, from about 8% black (light) / 30% black (dark) to transparent; mouse-transparent.
- Context: 3 unchanged lines each side of a change; an unchanged run longer than 6 lines collapses to `⋯ N unchanged lines`.
- Header: muted folder path, file name, kind word (New / Edited / Deleted), `+a −r`, `‹ i of n ›` (hidden for one file), `×`.
- Footer: `summary_line(review.changes)` left, **Approve** right; states "Approving…" (disabled), "Approved" (disabled) plus muted "Copied into <folder name>"; errors show the dialog's message and keep Approve enabled.
- Keys: ← / → step files when the panel has focus; Esc closes. No motion on stepping. Opening slides in once, about 200 ms ease-out; none when `window.reduced_motion` is on.
- Builds page keeps `ReviewDialog` (its `review_button` still calls `open_review`).
- Copy uses the Unicode minus `−` and ellipsis `⋯`, as the existing `summary_line` does.
- No Claude or AI attribution in commits.

## Review Focus

1. Binary, oversized (>1 MiB) or non-UTF-8 files: the panel shows the existing one-line note from `Change.diff()` instead of rows, and Approve still works. (Task 1 test.)
2. Files without a known lexer, CRLF line endings, or no trailing newline: rows render as plain text with correct counts and no crash. (Task 1 test.)
3. Folder changed since the build: the conflict message appears in the footer and Approve stays enabled. (Task 3 test.)
4. A second "Review changes" click, or a new build finishing, while the panel is open: the panel reloads the current review instead of stacking or showing stale files. (Task 4 test.)
5. Theme switch with the panel open: code colours and tints follow the new theme. (Task 3 test.)

---

### Task 1: Diff rows with syntax spans

**Files:**
- Create: `src/aedrova/desktop/review_diff.py`
- Modify: `pyproject.toml` (add `"pygments>=2.18,<3"` to `dependencies`), `uv.lock` (`uv lock`)
- Test: `tests/test_review_diff.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Span: start: int; length: int; kind: str` — `kind` in `{"keyword", "string", "comment", "number", "function", "type"}`.
  - `@dataclass(frozen=True) class Row: kind: str; old: int | None; new: int | None; text: str; spans: tuple[Span, ...] = ()` — `kind` in `{"add", "remove", "context", "fold"}`; a fold row has `text` like `"⋯ 18 unchanged lines"` and no numbers.
  - `def rows(change: Change) -> list[Row] | str` — a `str` is the note for binary/oversized/undecodable files (reuse `Change.diff()`'s wording).
  - `def line_spans(text: str, path: str) -> list[tuple[Span, ...]]` — one tuple per line of `text`.

- [ ] **Step 1: Write failing tests** in `tests/test_review_diff.py` (build `Change`s like `tests/test_review_screen.py`):
  - `test_an_edit_gives_numbered_add_and_remove_rows`: before `"a\nold\nc\n"`, after `"a\nnew\nc\n"` → kinds `["context","remove","add","context"]`, the remove row has `old == 2, new is None`, the add row `old is None, new == 2`.
  - `test_long_unchanged_runs_fold_with_three_lines_of_context`: 20 equal lines, change at line 10 → exactly 3 context rows before and after the change, folds read `"⋯ 6 unchanged lines"` and `"⋯ 7 unchanged lines"`.
  - `test_a_run_of_six_or_fewer_is_not_folded`.
  - `test_a_new_file_is_all_add_rows_numbered_from_one`.
  - `test_binary_and_oversized_files_return_the_note`: `b"\0"` → `"Binary file: …"`; 1 MiB+1 bytes → starts with `"This file is too large"`.
  - `test_python_keywords_strings_and_comments_get_spans`: `line_spans('def f():\n    return "x"  # hi\n', "a.py")` → line 0 has a `keyword` span at 0 length 3 and a `function` span for `f`; line 1 has `string` and `comment` spans.
  - `test_a_multiline_string_colours_every_line`: a triple-quoted string over 3 lines in `a.py` → each of those lines has a `string` span.
  - `test_unknown_extensions_crlf_and_no_final_newline_render_plainly`: `"x.unknownext"` with `"a\r\nb"` → `line_spans` gives 2 empty tuples; `rows` gives 2 rows with text `"a"` and `"b"`.
- [ ] **Step 2: Run** `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_review_diff.py -q` — expect ImportError.
- [ ] **Step 3: Implement.** Lex the whole before-text and after-text once (`get_lexer_for_filename(path, stripnl=False, ensurenl=False)`, `TextLexer` on `ClassNotFound`), split token values on newlines to build per-line spans, map Pygments token types to the six kinds (`Keyword`→keyword, `String`→string, `Comment`→comment, `Number`→number, `Name.Function`→function, `Name.Class`/`Keyword.Type`/`Name.Builtin`→type; everything else no span). Diff with `difflib.SequenceMatcher` on `splitlines()` (no keepends, so CRLF and a missing final newline don't show), attaching spans from the matching side.
- [ ] **Step 4: Run tests** — PASS.
- [ ] **Step 5: Commit** `git add pyproject.toml uv.lock src/aedrova/desktop/review_diff.py tests/test_review_diff.py && git commit -m "Build syntax-coloured diff rows for the review panel"`

### Task 2: Ship Pygments in both installers

**Files:**
- Modify: `scripts/package_desktop.py` (add `"--collect-all", "pygments"` next to the others), `scripts/package_windows_preview.py` (add `"pygments"` to the `--collect-all` tuple)
- Test: `tests/test_packaging_pygments.py`

- [ ] **Step 1: Write failing test** `test_both_packagers_collect_pygments`: read both scripts' text and assert `'"pygments"'` appears in each.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** the two one-line additions (Pygments loads lexers lazily by module name, so `--collect-all` is required, not just the import).
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `git commit -am "Ship Pygments in the Mac and Windows packages"` (with the new test added).

### Task 3: The ReviewPanel widget

**Files:**
- Create: `src/aedrova/desktop/review_panel.py`
- Modify: `src/aedrova/desktop/theme.py` (add `syntax_colors(theme) -> dict[str, str]` for the six span kinds and `diff_tints(theme) -> dict[str, str]` for `add_bg`, `add_bar`, `remove_bg`, `remove_bar`, `fold_text`; muted values, distinct for `LIGHT` and `DARK`)
- Test: `tests/test_review_panel.py`

**Interfaces:**
- Consumes: `rows`, `Row`, `Span` (Task 1); `summary_line`, `change_kind` from `desktop/review.py`; `button`, `label` from `desktop/dialogs.py`.
- Produces:
  - `class ReviewPanel(QFrame)`, object name `"ReviewPanel"`, signals `closed = Signal()`, `approve_requested = Signal()`.
  - `show_review(self, review) -> None` (resets to file 0, Approve enabled iff `review.changes`), `step(self, delta: int) -> None` (clamped), `index: int`, `set_theme(self, theme) -> None`, `set_approving() -> None`, `set_approved(folder_name: str) -> None`, `set_error(text: str) -> None`.
  - Child attributes tests use: `path_label`, `kind_label`, `counts_label`, `position_label`, `previous_button`, `next_button`, `close_button`, `code` (read-only `QPlainTextEdit`), `summary`, `note`, `approve_button`.
  - `class EdgeShadow(QWidget)`: mouse-transparent, paints the 16 px gradient; `set_theme(theme)`.

- [ ] **Step 1: Write failing tests** (pytest-qt `qtbot`; a fake review = `SimpleNamespace(source=Path("/tmp/site"), changes=(change(...), ...))`):
  - `test_header_reads_folder_name_kind_and_counts`: change `"src/app/routes.py"` edited +1 −1 → `path_label` text contains `"src/app/"` and `"routes.py"`, `kind_label.text() == "Edited"`, `counts_label` contains `"+1"` and `"−1"`.
  - `test_stepping_moves_through_files_and_stops_at_the_ends`: 3 changes → `position_label.text() == "1 of 3"`; `step(1)` → `"2 of 3"`; `step(5)` → `"3 of 3"`; `step(-9)` → `"1 of 3"`.
  - `test_one_file_hides_the_arrows`.
  - `test_arrow_keys_step_and_escape_closes`: `qtbot.keyClick(panel, Qt.Key_Right)` → index 1; `Key_Escape` emits `closed`.
  - `test_added_lines_are_tinted_green_and_removed_red`: the `code` widget's `extraSelections()` include one with background `diff_tints(LIGHT)["add_bg"]` and one with `["remove_bg"]`.
  - `test_binary_file_shows_the_note_and_keeps_approve`: `note` visible with the Binary text, `approve_button.isEnabled()`.
  - `test_approve_states`: click emits `approve_requested`; `set_approving()` → text `"Approving…"`, disabled; `set_approved("site")` → `"Approved"`, disabled, `note` text `"Copied into site"`; `set_error("Local files changed since this build started: a.py")` → footer shows it, Approve enabled.
  - `test_theme_switch_recolours`: after `set_theme(DARK)` the add selection uses `diff_tints(DARK)["add_bg"]`.
  - `test_footer_uses_the_build_summary`: `summary.text() == summary_line(review.changes)`.
- [ ] **Step 2: Run** `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_review_panel.py -q` — FAIL.
- [ ] **Step 3: Implement.** Before writing UI, read `/Users/ayanshvarma/.claude/skills/impeccable/reference/craft-floor.md`. Render each row as one line in `code` (monospace from the system fixed font); line numbers and the 2 px left bar in a gutter widget painted beside it (the pattern of Qt's code-editor example); tints and spans via `ExtraSelection` with `FullWidthSelection` and `QTextCharFormat` ranges. Fold rows use `fold_text` colour. Header and footer are single rows with 20 px side padding, matching `ThreadPanel`'s header margins. Stepping redraws instantly (no animation).
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `git commit -m "Add the docked review panel widget"` (with new files added).

### Task 4: Dock it in the window and open it from chat

**Files:**
- Modify: `src/aedrova/desktop/window.py` (create `self.review_panel` and `self.review_shadow`, add the panel to `self.chat_row` after `self.thread_panel`; new `open_review_panel(self, studio) -> None` and `close_review_panel(self) -> None`; extend `_adapt_thread`'s width rule; close the panel wherever the workspace changes, next to the existing `self.thread_panel.hide()` calls at the workspace switch)
- Modify: `src/aedrova/desktop/builds.py:1834-1840` (`review_current_build` calls `self.window.open_review_panel(self)` instead of `self.open_review()`)
- Test: `tests/test_review_panel_window.py`

**Interfaces:**
- Consumes: `ReviewPanel`, `EdgeShadow` (Task 3); `BuildStudio.delivery_review() -> ReviewDialog` (existing; never shown) with `state = Signal(str, object)` emitting `"loaded"`, `"applied"`, `"error"`; `ReviewDialog.refresh()`, `ReviewDialog.apply(confirmed=True)`.
- Produces: `MainWindow.open_review_panel(studio)`, `MainWindow.close_review_panel()`.

- [ ] **Step 1: Write failing tests** with a fake studio whose `delivery_review()` returns a fake object having a real `state` signal (a small `QObject`), `refresh()` that emits `("loaded", review)`, and `apply(confirmed)` that records the call:
  - `test_opening_shows_the_panel_and_closes_a_thread`.
  - `test_approve_calls_apply_confirmed_and_shows_approved`: click Approve → fake `apply` called with `confirmed=True`; emitting `("applied", "/r")` → `approve_button.text() == "Approved"`, note `"Copied into site"`.
  - `test_an_error_from_the_review_shows_in_the_footer`.
  - `test_reopening_reloads_instead_of_stacking`: call `open_review_panel` twice → one panel, `refresh` called twice, signal connected once (Review Focus 4).
  - `test_narrow_windows_give_the_panel_full_width`: chat page width 900 → chat column hidden; width 1400 → chat visible and panel width between 520 and 0.6 × page width.
  - `test_workspace_switch_closes_the_panel`.
  - `test_reduced_motion_opens_without_animation`.
  - `test_the_shadow_sits_on_the_panel_edge_and_ignores_the_mouse`: shadow visible with the panel, its right edge at the panel's left edge, `WA_TransparentForMouseEvents` set.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Disconnect the previous dialog's `state` before connecting a new one. Width: `max(520, round(page_width * 0.55))` when `page_width >= 940`. Slide-in: animate the panel's `pos` from 24 px right plus a `QGraphicsOpacityEffect` 0→1, 200 ms `QEasingCurve.OutCubic`, skipped when `self.reduced_motion`; remove the effect when done. The shadow is a child of `self.chat_page`, repositioned in `resizeEvent` and on open, raised above the chat column.
- [ ] **Step 4: Run the new tests and the existing window and builds tests**: `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_review_panel_window.py tests/test_review_screen.py -q` then the full suite `QT_QPA_PLATFORM=offscreen uv run pytest -q` — all pass.
- [ ] **Step 5: Commit** `git commit -m "Open build reviews in the docked panel from chat"`.

### Task 5: Look at it

- [ ] **Step 1:** Render the panel offscreen in light and dark, at 1440×900 and 900×800, with a 3-file fake review (Python, TypeScript, a binary), and save PNGs to the scratchpad (follow the existing `render_*.py` scratch scripts' pattern).
- [ ] **Step 2:** Check against the spec layout and the craft floor; fix what the images show, re-render once.
- [ ] **Step 3:** Commit any fixes; push `codex/review-panel` and open a PR against `main` (the owner merges).
