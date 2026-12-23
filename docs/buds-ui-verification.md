# Bud desktop UI verification

## Delivery

Local UI commit `e89bccbc6e1792176b54e6a7691df4fd83e23379` on `codex/bud-dots-shell` changes 20 files. Its parent is `5c2bbb0`. Local main does not contain the commit. No remote push, build, release, database migration, production change or external message occurred.

The accompanying [Claude handoff](handoff-buds-claude.md) covers design decisions, code ownership, the test commands and remaining work. The owner can review everything locally without credentials or setup.

## What was tested

An isolated export of the Git index excluded unrelated working tree changes. Ruff passed on all 18 changed Python files in that export. The implementation diff passed `git diff --check`.

The two screenshot modules passed all 10 tests under Qt offscreen at 2× scale. They produced 19 images in `~/Documents/Bud UI Previews/05`. All conversation content in those images is fixture data.

| Evidence | Screens |
| --- | --- |
| Workspace introduction, character selection, naming and connections | welcome.png, customize.png, name.png, tools.png |
| Personal profile editor | personal.png |
| Populated conversation and Activity drawer | chat-1280.png, chat-900.png |
| Same conversation in violet and gold, with a reaction | sunny-designer.png, sunny-marketing.png |
| Same replies with a side preview | side-by-side-designer.png, side-by-side-marketing.png |
| Empty state in two themes, two sizes, with and without Activity | Eight shell-*.png files |

The interaction tests check color persistence after going back and saving, personal character selection, no horizontal chat scroll at the tested widths, explicit parent matching for reactions, opening a saved reply and clearing a single-reply context opt-in.

## Scope and outstanding checks

No live model, microphone, provider account, production service or packaged executable was exercised. A screenshot cannot establish a precise font family. The app bundles Inter under the SIL Open Font License. The side pane displays reply text, not a live document integration. A saved reaction appears only if the reply includes a supported standalone emoji and the parent message is in viewable history. Test the hosted task path separately.

The checkout already contained modifications to bud_watch.py, dot_analysis.py, open_result.py, review_diff.py, workspace_usage.py and zen_onboarding.py. The UI commit includes only the private reaction prompt from dot_analysis.py. Existing untracked .claude, outputs, launch-video and docs/handoff-buds-codex.md were left alone.

## Regression results

The full command in the handoff completed with **603 passed and 2 failed** in 143.80 seconds. Both failures reproduced individually in a fresh export of parent `5c2bbb0` with the same environment and assertions. Both exercise the shared workspace composer.

- `tests/test_shell.py::test_enter_sends_shift_enter_newline_and_blank_is_ignored` expected a disabled send control with no text. The control was enabled.
- `tests/test_shell.py::test_composer_grows_and_returns_to_compact_height` expected at most 134 pixels. The measured editor height was 147 pixels.

All other tests in this selection passed. The one warning was the Python audioop deprecation. This selection excludes tests/test_open_result.py.
