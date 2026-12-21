# Claude Code handoff for Buds

Start in `/Users/ayanshvarma/Documents/Aedrova` on `codex/bud-dots-shell`. Read AGENTS.md and the two project rules it names. The implementation is committed locally as `e89bccbc6e1792176b54e6a7691df4fd83e23379`, on top of `5c2bbb0` and `026e7dc`. Nothing was pushed, merged, packaged or deployed. Keep the running app intact. Do not reset or stash the checkout. Check `git status -sb` before editing. Only the three reaction prompt lines in dot_analysis.py belong to this commit. Other edits in that file and the unrelated dirty files belong to the existing checkout.

## Owner direction

Chat is highest priority. Open `~/Documents/Bud UI Previews/Owner reference.png` first, then compare against `~/Documents/Bud UI Previews/05/`. Show the owner updated screenshots after **every visual change**. The reference shows a gold character. Match the selected character’s color and use a readable foreground. A fixed gold or blue overrides the owner's explicit correction. Keep Aedrova's own Buds and real permissions, connection and approval state. Show only real actions and status. The earlier handoff to Codex is historical.

The larger collection lives in `~/Documents/OpenAI Dots UI References/Gallery.html`. Review the 00m13s, 00m25s, 01m31s, 02m07s and 03m07s frames under 03 Setup and tasks. The clearest picker examples are 00m02s and 00m05s under 02 Personalization.

## Implementation map

- In src/aedrova/desktop, bud_chat.py owns team conversation flow, private history, the + menu, reply preview and drawer coordination. Workspace context stays off by default and resets after a reply. Personal Bud remains a separate dialog.
- bud_shell.py controls the compact left rail. bud_chrome.py draws the fading header. bud_conversation.py styles the bubbles and handles hover actions. Light reference samples are #FFFFFF canvas, #F3F3F3 replies, #E6E6E7 rail and #EFF0F0 composer border. Inter is bundled under assets/fonts with its OFL license. The exact source font could not be verified.
- conversation.py opts team Buds into the inline composer. Preserve ordinary team and thread composer behavior. bud_reader.py displays a saved reply beside chat. The top panel button opens the latest answer. Hover Open targets an individual answer. This is a read-only local view with Copy. No external browser or Google Docs editing was added.
- bud_reactions.py projects one supported emoji on its own first line onto the user message identified by reply_to. The rest of the assistant response stays in its bubble. The saved message remains unchanged. Missing parents keep the original text. dot_analysis.py asks the local private reply model to react sparingly. Hosted tasks have a separate prompt path that was not changed. No schema change.
- bud_picker.py, bud_intro.py, bud_setup.py, dots.py and bud_stage.py handle workspace creation. bud_character.py and bud_rail.py handle existing profiles. personal_bud.py handles personal profiles. The workspace picker offers six original characters and nine swatches. Personal has three accent options. Independent eyes, accessories and pets are outside the current saved model.
- bud_task_view.py aligns approval cards in the stream. No change to the authorization or execution path.

## Resume here

1. Inspect `side-by-side-designer.png`, `side-by-side-marketing.png`, `chat-900.png` and `customize.png` under 05. These are offscreen Qt renders with fixture data. They are not live customer chats.
2. Verify a signed-in, isolated development session before claiming live acceptance. Exercise new and existing Buds, switch Buds, reopen saved chats, navigate back to the workspace and follow a notification. Test narrow windows, expanded nav, long names, real task actions, keyboard navigation, multiline text, reduced motion and both themes.
3. Confirm a model-generated reaction survives reopening. Check whether the hosted worker should emit the same optional format. Keep approval decisions independent of emoji. Do not fake reactions, read receipts or activity. Channel dictation expects a channel identifier. Do not send private Bud audio to that route.
4. Keep each subsequent screenshot set in a new numbered folder. Compare against the owner's supplied reference, especially header overlap on scroll, line spacing, icon alignment and composer height. Share the images in chat. Obtain approval before packaging or replacing the app.

## Reproduce

Run in the repository root. For a clean comparison use an isolated checkout of the implementation commit and the original virtual environment.

```sh
export PATH="/Users/ayanshvarma/Documents/Aedrova/.venv/bin:$PATH"
export PYTHONPATH=src QT_QPA_PLATFORM=offscreen
shots="$(mktemp -d "$HOME/Documents/Bud UI Previews/review.XXXXXX")"
QT_SCALE_FACTOR=2 BUD_SHELL_SHOTS="$shots" python -m pytest -q -p no:cacheprovider tests/test_bud_picker.py tests/test_bud_shell.py
python -m pytest -q -p no:cacheprovider tests/test_bud_*.py tests/test_personal_chat_ui.py tests/test_personal_bud.py tests/test_dots.py tests/test_connected.py tests/test_shell.py
```

The screenshot suite passed all 10 tests on the isolated implementation snapshot and produced 19 PNGs. No real provider calls, releases or production changes were required. The broader test run is tracked in the [verification report](buds-ui-verification.md).

Final regression run — 603 passed, 2 failed. The same two workspace composer assertions failed on parent 5c2bbb0. See [the report](buds-ui-verification.md) for exact failure names and observations. No owner action blocks this handoff.
