# Build review panel — design

Status: approved by the owner (Dec 8, 2026).

## Intent

When the agent finishes building or editing files, the person should see exactly what changed,
inside the workspace, in a calm, premium view — and approve it with one click. Today a
**Review changes** link opens `ReviewDialog`, a separate pop-up with plain (uncoloured) code and
seven buttons. The owner wants it to feel like Notion: minimal, docked, obvious.

## Goals

- A large panel docked on the right of the chat workspace (inside the window, not a pop-up).
- Each edited file shown with real syntax colours, added lines green, removed lines red.
- With several files: a minimal **‹ ›** at the top of the panel to step between them.
- One clear primary action: **Approve**, which copies the changes into the project folder
  (today's "Apply to project").

## Non-goals

- Approving or skipping single files (owner chose all-or-nothing Approve).
- GitHub branch / draft PR, preview, evidence and "open in editor" in the panel. They stay in
  the existing `ReviewDialog`, reachable from the Builds page.
- Editing code in the panel.

## Anti-goals (failure even if it works)

- A crowded toolbar, badges everywhere, or a second primary button.
- Motion when stepping between files (it happens often and should feel instant).
- Approving without the existing safety check that the folder did not change since the build began.

## Decisions

| Decision | Choice | Whose call |
|---|---|---|
| What Approve does | Copy the changes into the project folder (`apply_review`) | Owner |
| Syntax colours | Pygments, added to the shipped app (about 1 MB, BSD licence) | Owner |
| Not happy with a change | **×** closes the panel; changes wait in the agent's copy; the chat link reopens it; the person asks for changes in the chat and the panel refreshes | My call |
| Where it lives | The chat page's right-side slot that threads already use; opening it closes an open thread | My call |
| Builds page | Keeps the existing `ReviewDialog` for GitHub and advanced options | My call |

## Layout

```
┌──────────────────────── chat ────────────────────────┐┌──────────── review panel (≈55%) ────────────┐
│                                                       ││ src/app/  routes.py      Edited  +12 −3  ‹ 2/5 › × │
│                                                       ││──────────────────────────────────────────── │
│                                                       ││  41   def login(request):                   │
│                                                       ││  42 −     user = find(request.email)        │ red
│                                                       ││  42 +     user = find_user(request.email)   │ green
│                                                       ││  43 +     if not user:                      │ green
│                                                       ││       ⋯ 18 unchanged lines                  │
│                                                       ││──────────────────────────────────────────── │
│                                                       ││ 5 files · +120 −14            [ Approve ]   │
└───────────────────────────────────────────────────────┘└─────────────────────────────────────────────┘
```

- **Header (one line):** folder path in muted text, file name in regular weight, a quiet word
  for the kind (New / Edited / Deleted), `+added −removed` in green and red text, then
  `‹ 2 of 5 ›` and `×`. With one file, `‹ ›` is hidden.
- **Body:** monospaced code, one line-number column (new numbering; removed lines show the old
  number), syntax colours from Pygments mapped to the app's light and dark themes. Added lines
  get a soft green row tint and a 2 px green bar on the left; removed lines the same in red.
  Unchanged runs longer than 6 lines collapse to `⋯ N unchanged lines` (3 lines of context on
  each side). New files read as plain highlighted code; binary or oversized files show the
  existing one-line note.
- **Footer:** the whole-build summary (`5 files · +120 −14`, existing `summary_line`) on the
  left, **Approve** (primary) on the right. While copying: "Approving…", disabled. After
  success: "Approved", disabled, and a muted line "Copied into <folder name>". On a conflict or
  error: the existing message, in the footer, Approve stays available.
- **Edge shadow (owner):** a soft shadow falls from the panel's left edge onto the chat, so the
  panel reads as sitting above the workspace. About 16 px wide, fading to nothing; roughly 8%
  black in light theme and 30% in dark. Painted as a gradient strip (crisp, cheap), not a
  blur effect on the whole panel.
- **Width:** about 55% of the chat page, minimum 520 px. Below 940 px the panel takes the full
  width and the chat hides, exactly like threads today.

## Behaviour

- **Opens** when the person clicks **Review changes** on a finished build in chat (replacing
  the pop-up there). It does not open by itself.
- **Keys:** ← / → step files when the panel has focus; Esc closes.
- **Motion:** slides in from the right with a fade, about 200 ms ease-out, once per open; no
  motion on ‹ ›, none with reduced motion turned on.
- **Approve:** calls the existing `apply_review`, which already refuses when local files
  changed since the build started. No extra confirm pop-up in the normal case.
- **Workspace switch** closes the panel.

## What's left to the builder

- Highlighting approach: lex the whole before-text and after-text once with the lexer chosen
  from the file name (`TextLexer` fallback), then colour diff rows from those tokens, so
  multi-line strings and comments colour correctly.
- Token-to-colour maps for both themes, kept to a small muted palette (keywords, strings,
  comments, numbers, names of functions/classes); everything else uses the normal text colour.
- Packaging: add `pygments` to runtime dependencies and confirm the Mac and Windows packagers
  include it (the Mac packager lists assets one by one).
- Tests: row building and collapsing, lexing per line, stepping and its edges, Approve success
  and conflict, narrow layout, Esc, theme switch.
