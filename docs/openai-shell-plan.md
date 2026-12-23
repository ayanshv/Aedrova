# OpenAI-style shell: plan to match the mocks

Source of truth: `outputs/ui-fusion-concept/sidebyside/*.png` (right-hand cell) and the Codex
references in `Coding Agent UI References/01 OpenAI Codex`. The Bud conversation screen stays
as it is. Every handler, data call and the composer behaviour stay untouched.

## Done
- Palette, wallpaper, rounded sheet, painted shadow (`theme.py`, `openai_look.py`).
- Top tab pill, sidebar nav rows, DM avatars, context strip, composer tools.
- Team chat: day dividers, avatars, reactions, Decision card, file card, thread tabs.

## To do, in order
1. Header and rails: remove the stray right-hand rail, keep Browser and thread index reachable.
2. Work page: recent builds as rows with a status chip (Needs review, Completed, Paused).
3. Project, Files, People pages: grouped soft rows, same column and spacing as Work.
4. Settings, Profile: grouped rows, segmented controls, toggles as in `03-settings`, `03-profile`.
5. Dialogs (new channel, new project, invite, project settings): centred card, soft fields,
   black primary pill, quiet secondary.
6. Remaining states: loading, empty, error, unread, hover, open thread; Bud shell unchanged check.
7. Verify: full suite against baseline, recapture all screens, rebuild side-by-sides.
