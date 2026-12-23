# Plan: the Aedrova workspace, built from the Codex references

Source set: 20 images curated from `Coding Agent UI References/01 OpenAI Codex`, copied to
`outputs/ui-fusion-concept/codex-workspace-refs/` (A shell, B thread, C side panels,
D composer and dialogs). Chosen because each shows the whole app window, not a crop.

## What the Codex window does (read from the references)

1. **Shell (009, 010, 025):** translucent tinted sidebar on a wallpaper, rounded sheet, big soft
   shadow. A thin chrome row holds traffic lights, back/forward and a sidebar toggle. The
   title row is nearly empty: thread title, project name in grey, three quiet icons.
2. **Sidebar (025, 112):** four rows (New chat, Search, Plugins, Automations), then collapsible
   labelled groups: Pinned, Projects, Chats. Rows are 13px, one line, grey selected pill. Threads
   carry a status dot and a right-aligned age (`3h`, `1d`). Settings and the account sit at the
   bottom left.
3. **Thread (007, 037, 033):** one centred reading column about 700px. No avatars or bubbles for
   the agent: plain text. Tool work folds into single grey lines ("Ran commands", "Worked for
   1m 24s ›"). The user's message is a soft grey rounded block. Results are cards: Edited N files
   with Undo and Review; a Plan card with numbered choices.
4. **Composer (028, 110):** a floating card with a chip row above (project, Local, branch),
   placeholder "Ask for follow-up changes", footer with `+`, permissions, model and effort, mic,
   a round black send.
5. **Side panels (054, 061, 062, 064, 001):** one docked panel to the right, switched by small
   icons in the title row: Review (split diff), Files, Terminal, Browser. Panel has its own
   slim tab row.
6. **Dialogs and menus (113, 052):** centred card, soft backdrop; popovers are small cards with
   check marks and one-line rows.

## How each part maps to Aedrova

| Codex | Aedrova workspace |
|---|---|
| Sidebar groups Pinned / Projects / Chats | Channels, Direct messages, Buds, Projects, as in the design mock |
| Thread title + project grey | `# channel` + topic; right: online count, Huddle, Share |
| Agent plain text, tool lines | Bud replies as plain text; Bud work folds to a "Worked for…" line |
| Edited files card (Undo, Review) | Existing build result card; Review opens the docked review panel |
| Plan card | Existing approval card ("Ask for approval") restyled as the numbered choice card |
| Composer chips (project, Local, branch) | Context strip: channel, scope, project; keeps Enter/Shift+Enter, attachments, .md card, dictate/send, @mention, Ask for approval |
| Side panel icons | Right panel switch: Thread, Review, Files, Browser (the browser and review panels already exist) |

## Build order (workspace only; each step ends with a screenshot next to its reference)

1. **Shell chrome:** one thin title row (sidebar toggle, back/forward, title, quiet icons); drop
   the tab pill bar into the title row as icons. Ref 009/025.
2. **Sidebar:** finish the mock's rows and groups; thread/channel rows with status dot and
   age; collapsible Buds and Projects; footer account. Ref 025/112.
3. **Reading column:** 700px column, message body 14px, tool/agent work folded to grey lines,
   own messages as soft block. Ref 007/037.
4. **Cards:** build-result card (Edited files, Undo, Review), approval card as plan card.
   Ref 037/033.
5. **Composer:** chip row, footer row, round send; check every protected behaviour. Ref 028/110.
6. **Right panel:** one docked panel with icon switch for Thread, Review, Files, Browser; slim
   tab row. Ref 054/061/064.
7. **Menus and dialogs:** popover card style for pickers; centred card dialogs. Ref 052/113.
8. **Compare:** capture each state in light and dark beside its Codex reference and the mock;
   measure spacing; fix until they match. Then the full test run.

## Rules

- The Bud conversation screen stays as it is today.
- No feature is removed; anything the design omits moves into the footer menu.
- Test offscreen; commit only on request; no co-author lines.

## Main-workspace reference added (Codex 001, in-app browser with comments)

Use `codex-workspace-refs/C-side-panels/001-in-app-browser-comments-light.png` as the lead
reference for the thread body and the docked panel. What it shows:

- **Title bar:** one row. Traffic lights, sidebar toggle, back/forward, new-chat icon, a blue
  status dot, then the thread title in 13px with the project name greyed beside it and a `···`
  menu. Panel toggles sit at the right edge.
- **Thread pane:** about 870px wide. The user's messages are soft grey rounded blocks, aligned
  right, 13px. A small `1 comment` chip sits above one of them.
- **Agent turn:** a muted `Worked for 27s ›` line, then plain text with inline file chips
  (`styles.css (lines 192-251)`), inline code in a grey pill, and a short numbered list.
- **Result card:** `2 files changed +32 −3` with `Undo` on the right, then one row per file with
  its own `+/−` and a chevron to expand. Soft grey fill, no border.
- **Composer:** a card with a `1 finding` chip above the placeholder ("Ask for follow-up
  changes"). Footer: `+`, a permissions pill (`Custom ⌄`), model, effort, mic, round black send.
  A small `Work locally ⌄` line sits under the card.
- **Docked panel:** tab row `Summary | Browser | +`, an address row with back, forward, refresh
  and the URL centred, and a `Commenting` pill at the right. The page fills the rest.

Mapping for Aedrova: the thread title bar replaces the channel header's tab pills on narrow
widths; the result card becomes the `N files changed · Undo` row for Bud builds; the docked
panel gets a `Summary | Browser | Review` tab row; the `Work locally` line maps to the build
location chooser.

## Alloy reference (refero.design, website 1439)

Alloy is "AI prototyping for product managers": capture your real product from the browser,
then change it by chatting. Refero lists 145 screens and 34 flows; without a login only
three screens (landing, sign in, email step) and six flow titles are public.

Public flow titles worth matching in the Build tab:
- Leaving a comment, and adding a reaction to a comment (comment on the work itself)
- Searching webpage content with AI
- Adding skills
- Creating a new folder (group sessions)
- Switching the layout to list view (grid and list toggle on the session list)

The other 28 flows need a Refero login; ask the owner to sign in inside the browser pane
if the full set is wanted.

### Alloy, seen with a Refero login (free tier shows 6 of 34 flows)

**Session screen (Leaving comment, 5 frames):**
- Two panes. Left: the thread. Right: the live result.
- Thread top bar: sidebar toggle, back, session title, star, history clock, `···`.
- Thread body: agent text with inline code paths, `Worked for 47s` lines with copy / thumbs up /
  thumbs down under each turn, and a quiet `You made direct visual edits` line.
- Composer sits in the thread pane: a warm "You have 1 free prompt left · Upgrade" strip above it,
  then `Send a message…`, footer `+`, mic, model, `Plan`, round send (grey until text exists).
- Right pane top bar: reload, device switcher, URL, then comment, share-out, expand, `GitHub`
  pill, `Build` pill, blue `Share`. Below it a size row: device (iPad Mini), W, H, reset.
- Right pane bottom bar: `Select`, `Comment` on the left; `Credits`, `Help` on the right.
- Comments open as a third column: `Comments` + `Add inline`, an author row, an input with an
  image button and a blue send arrow, and `No comments yet`. An attached image shows as a
  thumbnail above the send row.

**Settings (Adding skills):** a floating card over the app. Left nav groups: Account (team
name + email); Workspace: General, Billing, Members, Skills, Previews, MCP; Codebase: GitHub;
Integrations: ChatGPT, Claude, Copilot, Figma, Directory. Skills page has two lists:
`Workspace skills` (everyone) and `Personal skills` (only you), each with `+ Add skill`.

**Take for Aedrova Build tab:** thread plus live result side by side, `Worked for` lines with
thumbs, a bottom bar with Select and Comment, a comments column, device switcher for previews,
workspace vs personal skills, and the settings grouping above.
