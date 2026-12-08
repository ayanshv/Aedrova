# Design review: what changed, and how to undo it

Open the pictures in [`compare/`](compare/) (before on the left, after on the right). Dark mode
screens are in [`after-dark/`](after-dark/). All data in them is made up. Motion does not show
in pictures, so rows 3 and the motion review need to be watched in the app.

| Change | Commit | Pictures |
| --- | --- | --- |
| Row 1: tokens, button press, named actions | `c96185f` | `15-project-settings` |
| Row 2: calmer conversation | `54ecb9a` | `01-conversation-empty` |
| Motion review fixes | `45700e5` | none (motion only) |
| Row 3: working steps and finished build | `c4d0417` | `20-agent-working-and-result` |
| Row 4: Work and Files tabs | `719ad38` | `21-work`, `22-files` |
| Row 5: one Settings window | `8ba88d5` | `23-settings`, `24-settings-workspace` |
| Row 6: one dialog frame, Mac sheets | `facb1dc` | `30` to `39` |
| Working spot in logo colours | `4ffcaf9` | `20-agent-working-and-result` |
| Step spacing and stronger glow | `6d9f679`, `192f718` | `20-agent-working-and-result` |
| Row 7: sidebar, empty screens, first moments | `556b1ee` | `40` to `42` |
| Row 8: dark mode, speed, list names | `d559958` | `after-dark/` |

## Undoing

Earlier notes in [`plan.md`](plan.md) said each row could be undone by reverting its commit.
**That is not true.** Later rows build on earlier ones. This was tested on 2026-11-29 by
reverting each commit by itself:

- Row 8 reverts cleanly.
- Rows 5 and 7 conflict only in `plan.md`, the notes file. The app was not run after such a
  revert.
- Every other commit conflicts in code and needs a person (or Claude) to merge it by hand.

Two safe ways to go back:

1. **Everything from a point onward.** Revert the newest commit first, then each older one, down
   to the one you no longer want. In that order there are no conflicts. This also removes every
   change made after it.
2. **One row only.** Ask for it by name. It is a small manual change, followed by the tests.

## Still to check by hand

- VoiceOver: not run.
- Mac sheets: open, Escape, close, and a failed create.
- Motion: the working spot, count-up, teammate marbles, setup stagger, the guide's glide.
- Confetti: first build and first Bud.
- Windows: nothing here has been run on Windows.
