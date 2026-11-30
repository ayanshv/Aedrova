# Premium and alive: audit and plan

Date: 2026-11-29. Desktop app (Mac first; Windows shares the code). Methods: Impeccable
(native audit and Operate guidance) and Emil Kowalski's design engineering and motion rules.
Nothing in the app was changed by this audit. "Before" screens are in [before/](before/).

## Decided by the owner

| Question | Decision |
| --- | --- |
| How far | Rework key screens, revertible, with before and after screens for the team |
| Priority | The whole experience: every screen, building, interacting |
| Motion | Quiet and quick, expressive in a few chosen moments |
| Timing | All of it before launch |
| Revert | One commit per screen on a new branch, after today's work is committed |
| Review | Side-by-side images kept in the project |

## Verdict

The structure is sound, the brand is distinctive and the four workspace tabs now share one
layout. The app still reads as capable software rather than a finished product: the places
where something happens (a message lands, the agent works, a build finishes) look much like
the places where nothing happens, several tabs are nearly empty, and secondary windows each
follow their own style.

| Dimension | Score (0 to 4) | Main reason |
| --- | --- | --- |
| Accessibility | 3 | Labels, contrast tests and Reduce Motion exist. Icon-only actions; VoiceOver not run |
| Performance | 3 | Only the glow was measured: about a quarter of a processor core while it moves |
| Theming | 2 | 182 raw colour values outside `theme.py` (some are illustrations); token drift |
| Platform fit | 2 | Free windows where a Mac app would use sheets; two overlapping settings screens |
| Adapting to size | 3 | Narrow window holds up; some rows stretch very wide |
| Total | 13 / 20 | Acceptable. The gaps are consistency and feel, not structure |

Scores are judgement from source and screenshots, not measurements.

## Findings

P1: fix before launch. P2: should fix. P3: polish.

| # | Level | Where | Problem | Change |
| --- | --- | --- | --- | --- |
| 1 | P1 | Work tab | Three rows and a lot of blank space. No sign of what ran | Show running and recent builds with state and changed files |
| 2 | P1 | Files tab | One row that opens another window | Show the files in the tab, with search |
| 3 | P1 | Settings | "Personal settings", "Workspace resources" and a second "Workspace settings" overlap | One settings window with Personal and Workspace groups |
| 4 | P1 | Project settings | Icon-only buttons; "Disconnect project" is drawn as a log-out arrow | Labelled buttons; disconnect in words, set apart |
| 5 | P1 | Conversation | Messages start at the top and leave most of the screen blank | Anchor to the bottom, and give a new channel a real first state |
| 6 | P1 | Dialogs | Build, create channel, profile and settings differ in header, button size and placement | One dialog frame; Mac sheets where they belong to the window |
| 7 | P2 | Answer buttons | Stretch about 1,100 points wide | Size to their text, in a column no wider than the message text |
| 8 | P2 | Composer | Permission, Ask, overflow, microphone and Send compete | Send is the only filled control; others recede until used |
| 9 | P2 | Sidebar | Centred Bud empty text floats; "Workspace tools" is easy to miss | A left-aligned row with one action |
| 10 | P2 | Tokens | `design_system.RADIUS` says 7/10/16, code mostly uses 8/12. Two motion scales (`design_system.MOTION`, `motion.py`) | One set of tokens, enforced by a test |
| 11 | P2 | Buttons | Press shrinks to 0.99, which cannot be seen. Every button carries a graphics effect | 0.97 on press; apply the effect only while pressed |
| 12 | P3 | Type | Heading sizes vary between tabs and dialogs | Use the five steps in `design_system.TYPE` everywhere |

To check on a real window (the capture could not settle them): the agent's working
indicator, and whether the search popover stays open when the tour starts.

## Motion

Rule: motion shows a state or answers a touch. Under 300 ms unless noted. One ease-out
curve (0.23, 1, 0.32, 1). Reduce Motion keeps fades only.

| Moment | Today | After | Why |
| --- | --- | --- | --- |
| Press any button | 0.99 scale | 0.97, 140 ms | The app visibly hears the click |
| Tab change by mouse | Instant | Underline slides 180 ms, content fades 120 ms | Shows where you went |
| New message | Short pop on your own | Rise 6 points and fade, 180 ms, for others' too | Nothing teleports |
| Agent card appears (question, approval) | Fade | Rise 8 points and fade, 220 ms | It asks for attention |
| Answer chosen | Buttons grey out | Chosen answer stays and settles, others collapse, 200 ms | Confirms what was sent |
| Agent working | Text and dots | A calm living indicator by the current step | "Alive" means visibly working |
| Steps finishing | Tick appears | Tick draws, 200 ms | Progress is felt |

Expressive, only for rare moments:

| Moment | Treatment |
| --- | --- |
| Build finished and ready to review | Result card settles in with its changed files counting up, about 500 ms, once |
| First workspace, first Bud, first successful build | A short celebration, reusing the setup confetti |
| First-run empty states | Illustration eases in with a small stagger |

Never animate: keyboard shortcuts, channel switching, scrolling, search results, typing.

## Work plan

One commit per row, so each screen can be reverted alone. Estimates are rough.

| Order | Work | Days | Findings |
| --- | --- | --- | --- |
| 0 | Commit today's work (owner approval), new branch, before and after capture script | 0.5 | |
| 1 | Tokens, button press, labelled icons | 1.5 | 4, 10, 11, 12 |
| 2 | Conversation: anchoring, empty channel, composer, answer buttons | 2 | 5, 7, 8 |
| 3 | Agent moments: working, cards, answers, build result | 2.5 | Motion |
| 4 | Work and Files tabs with real content | 2 | 1, 2 |
| 5 | Settings merge and Project settings | 1.5 | 3, 4 |
| 6 | One dialog frame, then Mac sheets | 2 | 6 |
| 7 | Sidebar, empty states, tour, first-time delight | 1.5 | 9 |
| 8 | Dark mode, performance, VoiceOver, after screens and revert notes | 1.5 | |

About 15 working days. "All before launch" moves the launch by roughly three weeks. If that
is too long, rows 0 to 3 (about 6.5 days) carry most of the felt difference.

## For each screen

1. Capture before. 2. Change. 3. Capture after, light and dark, wide and narrow.
4. Add the pair to `after/` and a line to the review list. 5. Run all tests. 6. One commit.

Team review: open the `compare/` images. For undoing, see [REVIEW.md](REVIEW.md).

## Risks

- Sheets change focus and modality, and need a supervised check on a real Mac.
- Nothing can be checked on Windows from this computer.
- Showing builds and files inline reads the same permitted data as today; no new access.
- The live installer is older than this plan's starting point until it is republished.

## Not in scope

Backend, agent behaviour, billing, permissions, mobile apps and the website.

## Progress

**Correction:** the "Undo" lines below are not reliable on their own. See
[REVIEW.md](REVIEW.md) for what actually reverts cleanly.

**Row 1, done:** corner radii now come from three values and motion timings from `motion.py`;
a mouse press shrinks a button to 0.97 and keyboard presses stay still; the effect is attached
only while needed (a fade-in used to remove press feedback); Project settings actions are named
in words. Type sizes (finding 12) will be settled screen by screen in later rows.
Screens: compare `before/15-project-settings.png` with `after/15-project-settings.png`.
Undo: revert the commit named "Design row 1".

**Row 2, done:** a short conversation sits just above the composer; an empty channel says which
channel it is and what to do (the second logo is gone); answer buttons fit their words, up to
560 points, and long answers wrap; a new message rises 6 points and fades in over 180 ms
(never when opening a channel, and not with Reduce Motion); the composer's secondary controls
are muted. Checked with worst-case data: a long link, an unbroken word, emoji, a one-letter
name length and a narrow window. Screens: `before/01-conversation-empty.png`,
`after/01-conversation-empty.png` and `after/row2-conversation-states.png`.
Undo: revert the commit named "Design row 2".

**Motion review fixes, done:** what the keyboard opens or steps through no longer animates; the
logo no longer lifts on hover; switching settings sections is instant; the app follows the
computer's Reduce Motion (Mac) or animation effects (Windows) setting, keeping short fades and
dropping movement; one strong ease-out everywhere; the tour card and spotlight glide for 200 ms
with the mouse (a second layout pass used to cut that movement off); agent cards rise 8 points
over 220 ms; the main window arrives in 250 ms; setup pieces arrive with shrinking gaps while
the buttons are visible from the start; teammate marbles stop once at rest and wake on hover or
click, so they no longer blink or breathe while idle.
Still to judge by eye: the setup stagger, the resting marbles and the tour glide. Not run on
Windows. No screens: these changes only show in motion.
Undo: revert the commit named "Motion review".

**Row 3, done:** one thing moves while the agent works: the current step has a slowly
breathing dot (1.8 s), the spinning ring is gone from task lists, the four dots rest while a
step is running and the activity line no longer shimmers. A step that finishes draws its tick in
200 ms. A finished build settles in and its file and line counts rise once over 500 ms; screen
readers get the real numbers at once. Reduce Motion holds the dot still and shows the numbers
directly. Answer buttons are unchanged by the owner's choice: the card goes when you pick,
because the answer appears at once as your own message (the planned "chosen answer stays"
had no moment to be seen). First-build celebration stays in row 7.
Screens: `before/20-agent-working-and-result.png` and `after/20-agent-working-and-result.png`
(made-up data; motion itself does not show in a picture).
Still to judge by eye: the pulse speed and the count. Not run on Windows.
Undo: revert the commit named "Design row 3".

**Row 4, done:** the Work tab lists your five latest builds on this computer with state, changed
files and age, updates while open, and opens a build on click. The Files tab shows the shared
files with search in the tab, each row led by the file name. A finished build now saves file
names and line counts in the private history on this computer (owner approved; never file
contents, never uploaded); builds made before show no files.
Screens: `before/21-work.png`, `before/22-files.png` and the same names in `after/` (made-up data).
Undo: revert the commit named "Design row 4".

**Row 5, done:** one Settings window with Account, Preferences, Privacy, Workspace, Connected
tools, Plan and Support groups replaces "Personal settings" and "Workspace resources". The
sidebar's "Workspace settings" opens it at the workspace overview, and the sidebar list scrolls
to the open section. Channels, invitations and member access stay in the account screen, now
titled "Manage workspace", one button away (owner's choice). AI usage is requested only when
billing is looked at, unless Settings opens at the workspace. Project settings needed nothing
beyond row 1.
Screens: `before/23-settings.png`, `before/24-settings-workspace.png` and the same in `after/`.
Undo: revert the commit named "Design row 5".

**Row 6, done:** ten everyday dialogs (new channel, new workspace, new project, invite, full
access, build, build history, review, GitHub setup, profile) share one frame: one title style,
the same 28-point margins, and actions along the bottom with the main one last on the right;
the logo came off the two that had it. On a Mac, new channel, new workspace, new project,
invite and the full-access warning are sheets attached to the window (checked on this Mac that
they open as real sheets); build, history and review stay movable windows; Windows is
unchanged in behaviour. Meetings and rarer tools keep their old look (owner's choice).
Screens: `before/3x-*.png` and `after/3x-*.png` (made-up data).
Still needed: a supervised try on a real Mac (focus, Escape, closing, a failed create).
Undo: revert the commit named "Design row 6".

**Working indicator, changed on the owner's request:** the pulsing dot is now a free-formed
spot in the logo's colours (mint, blue, indigo, violet) that keeps reshaping, with a soft halo
that drifts a little. Chosen by the owner from three moving previews ("Bloom"). It floats over
the step list, takes no clicks and holds still with Reduce Motion. This replaces the row 3 dot.
Undo: revert the commit named "Working spot".

**Two small changes on the owner's request:** the working steps are spaced further apart (about
32 points instead of 23, with a wider gap to the text) so the moving spot has room; the finished
step summary stays compact. The light-mode workspace glow is slightly stronger (peak 0.027 to
0.032, then 0.043 after the owner asked for more; about 60% more tint than at first); dark mode is unchanged and text contrast still meets 4.5:1.
Undo: revert the commit named "Room for the working spot".

**Row 7, done:** "Workspace tools" is an icon-and-label row under Workspace settings; no Buds
is one left-aligned "Connect your first Bud" row; empty Work and Files show a larger spot in the
logo's colours that eases in once and then holds still; the first successful build and the first
Bud play confetti once on this computer (not for people who already had builds, not with Reduce
Motion); starting the guide now closes the search list, which used to stay on top of it.
The empty channel went back to the original welcome at the owner's request: the logo, "Every
good idea starts with a conversation." and "Start the conversation. Send your first message."
It no longer names the channel. This replaces that part of row 2.
Screens: `before/40`–`42` and the same in `after/`.
Undo: revert the commit named "Design row 7".

**Row 8, done:**
- Dark mode: the Files tab no longer paints a solid grey over the workspace background; the
  profile dialog lost an inner box that pushed text against its edge; the full-access and GitHub
  dialogs now share the other dialogs' background.
- Speed (one Mac, 1440 by 900 window; share of one processor core): idle about 1%. While a
  build runs the working spot costs about 12% (16.6% before a fix: the message list re-measured
  the whole live message on every repaint). The frame rate stays at 25 (owner's choice). The
  light-mode background drift costs about 20% and now lasts 10 seconds instead of 30 each time
  the app comes forward (owner's choice).
- Screen readers: build history's list and details and the lists of results now have names; the
  other controls on the tabs and everyday dialogs already did. VoiceOver itself was not run.
- Review: `compare/` holds side-by-side images; `after-dark/` the dark screens.
Not done: nothing was run on Windows.
Undo: revert the commit named "Design row 8".

