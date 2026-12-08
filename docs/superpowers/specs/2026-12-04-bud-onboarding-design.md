# Bud onboarding: short, calm, animated — design

Date: December 4, 2026
Status: approved by the owner, December 4, 2026
Mockup (approved look and motion): `work/bud-onboarding-mockup/index.html`

## Why

The owner liked the Dot onboarding in Codex (screen recording, December 4): it
feels premium, short and safe. One mascot that moves between steps, one decision
per screen, a single line of copy, and the safe exit always visible. The owner
wants creating a Bud to feel the same, adapted to Aedrova's brand and to the
fact that Aedrova has six Buds instead of one mascot, while still telling people
what a Bud is and what it will touch.

Today's setup (`src/aedrova/desktop/bud_setup.py`, driven by `dots.py`) is a
seven-step wizard: welcome lineup, look grid, name and color, purpose, working
style sliders, an embedded connector gallery, and a ready page. It is correct
but long and form-heavy in the middle.

## Goals

- Four short screens, then a handoff into the conversation.
- The Buds are one set of characters that glide between screens, not a new
  picture on every page.
- Picking a Bud is one decision: it sets the look, the specialty and the
  suggested tools together (today `choose_look` already ties look and role).
- Connecting a tool has no friction: everything happens in the row the person
  clicked, and the app notices on its own when the browser sign-in finishes.
- Safety is said plainly where it matters: Buds see only what you connect and
  ask before changing anything.

## Non-goals

- No change to what a Bud can do, its permissions, plan limits or approval gates.
- No change to editing an existing Bud. The direct edit view with tabs (Look,
  Name and color, Purpose, Working style, Tools) stays as it is.
- No new connectors and no change to the server OAuth endpoints.
- No new migration, unless the shared introduction needs one (see Handoff).

## Anti-goals (a failure even if it works)

- Any screen that claims a tool is connected, or a Bud is ready, before the
  service confirms it. Existing tests already guard this (`never_fake_ready`).
- A connect step that sends people to a separate window or gallery, or asks
  "Did you finish?" after the browser sign-in.
- Motion that runs on keyboard actions, blocks input, or ignores Reduce Motion.
- Copy that is long, salesy or uses em dashes heavily (product-writing rule).

## Approaches considered

1. **One animated stage drawn with QPainter, real Qt widgets for text and
   controls (chosen).** Reuses `paint_bud`, the sprites and blink art,
   `motion.EASE` and the app's Reduce Motion switch. Keyboard, screen readers
   and theming keep working because buttons, fields and lists stay widgets.
2. Qt Quick / QML scene. Smoother tooling for motion, but the app has no QML
   anywhere; it would add a second UI stack for one flow.
3. Pre-rendered video or Lottie. Cannot follow a Bud's custom color or name and
   adds heavy assets.

Owner choices: short Dot-style flow (over "keep all seven, restyled" and
"short plus Customize more"); approach 1 was the builder's call.

## The flow

The mockup is the reference for layout, copy and timing. Owner-approved details
are marked **(owner)**.

### 1. Meet your Buds

- The six Buds rise into a gentle arc one after another (about 70 ms apart),
  then bob slowly and blink with eyes only, never in sync.
- Navigator greets the person by first name in a small speech bubble
  ("Hey Ayansh!") about a second after the Buds settle.
- Heading "Meet your Buds", one line: "Buds are teammates that know your tools.
  Each one has a specialty, and they work right inside your conversations."
- Continue. Under it, quiet: "Buds only see what you connect, and they ask
  before changing anything."
- A soft brand-blue glow sits behind the group.

### 2. Who should join first?

- The Buds line up with their names under them. The selected one is larger,
  lifted and full opacity; others are smaller at about 72 percent.
- **(owner)** Glow: only the selected Bud has one. It is a large, soft
  background wash in that Bud's color, centred behind its spot in the row (about
  620 × 480 before blur, heavy blur). Changing the selection does not slide the
  glow: the old one fades out quickly (about 0.35 s) and the new one fades in
  grandly in place (opacity over about 1.1 s, a slight grow over about 1.5 s).
  The group glow from step 1 is off on this step.
- A card under the row shows the Bud's name, one sentence about what it does,
  and its suggested tools as small chips. The card content cross-fades when the
  selection changes.
- The button names the choice: "Continue with Finance".
- Specialty copy is new (the mockup sentences are a starting point). Tool chips
  show the same list as step 3.
- Tool list (designer's call): up to three tools from `ROLES[role]`, core tools
  first, then additional ones, keeping only providers the service accepts for a
  Bud connection. `ROLES` itself is not edited, so recommendations elsewhere do
  not change. The managed AI model (`llm`) is never listed, since there is
  nothing to connect. If a specialty ends up with no connectable tool, step 3
  shows one line saying tools can be added later, with Continue only.

### 3. Give [Bud] its tools

- Other Buds leave; the chosen Bud floats up and its suggested tools spring out
  from behind it and settle into orbit (icon tiles, staggered, gently bobbing).
- Heading "Give Finance its tools", one line, then a short list: one row per
  suggested tool with its icon, name and a one-line reason. Each row is
  optional.
- Lock line: "[Bud] sees only what you connect. It asks before it changes
  anything, and you can disconnect anytime in Settings."
- Continue, and "Skip for now" under it.

**(owner) Connecting without friction**, per row:

| State | Row | Orbit icon | Button text |
| --- | --- | --- | --- |
| Ready | Whole row is clickable, hover tint | Floating | Connect |
| Waiting for browser | Subtitle: "Finish in your browser. We'll pick up right here." | Pulsing ring | Spinner · Connecting |
| Choose resource (only when the service returns `choose_resource`) | Row expands in place with the picker or link field from today's connector flow; one submit | Pulsing ring | Choose |
| Connected | Subtitle: "Connected · [Bud] asks before any change" | Check badge pops on, icon settles closer to the Bud; the Bud does a small hop | Check · Connected |
| Failed or expired | Subtitle says what happened in one line; row returns to Ready | Back to floating | Try again |
| Sign-in not available on this service | Row shows the existing honest note and is not clickable | Dimmed | Not available yet |
| Managed web search | One click, no browser | Check badge | Turn on, then Connected |

- The button keeps a fixed width; labels swap with a short blur cross-fade so
  nothing jumps. The check draws in.
- The app detects the browser return by the existing OAuth status polling
  (`poll_oauth`). No "I'm done" button.
- The main button reflects progress: "Continue", "Continue with Stripe",
  "Continue with 2 tools", "All set · Continue". "Skip for now" fades out after
  the first connection.
- No "Connect all": that would chain several browser sign-ins.

### 4. What should we call it?

- The chosen Bud, large, with a bubble "Call me Orbit?" that updates as the
  person types.
- One field with the default from `free_name()` (unique in the workspace), the
  line "Mention its name with @ in any conversation to bring it in," and a hint
  that look, color and working style can be changed later.
- Button: "Add Orbit to the workspace". Enter submits.

### 5. Handoff

- The setup content fades; the Bud shrinks and glides into the conversation as
  the avatar of its first message, and appears in the sidebar under Buds with a
  brief tint in its color.
- **(owner)** The introduction is a real, saved message that everyone in the
  conversation sees, posted once per Bud (not again on later edits). Others see
  it arrive like any Bud reply; only the creator sees the fly-in.
- How it is posted: first check whether the existing shared reply path
  (`save_agent_reply` / `publish_chat_agent_reply`, from
  `202611070001_agent_reply_history.sql` and `202611140003_shared_chat_activity.sql`)
  can post a Bud message that is not answering a prompt. If it cannot, add a
  narrow RPC that lets a workspace owner or admin post one introduction per Bud
  into a conversation they belong to, with the same credential scan and
  membership checks. A new migration is then an owner action: it must be
  applied to the hosted project before release, and the app must fall back to
  showing nothing extra (never an error) until it is.
- The introduction text is built by the app from fixed copy, not generated by
  AI, so it costs nothing and cannot say something untrue.
- Typing dots, then its introduction: who it is, how to mention it, and that
  it always asks before changing anything. It names a tool only if that tool
  finished connecting; with none, it says tools can be added from its settings.
- Setup is its own dialog window, so the glide happens in the main window: the
  dialog fades out, then the Bud appears at the conversation's centre and
  glides into place (builder's call how to draw it). If no conversation is
  open, the first conversation in the workspace opens first.

## Behaviour that must not regress

- A Bud is saved before OAuth starts (today's tests: connector saves the changed
  profile before authorizing). Connecting in step 3 saves the draft with the
  current default name; step 4 renames it with a normal save. Names stay unique
  across Buds and agents (owner rule).
- Saving without any tool works and never blocks on connectors.
- A pending connection prevents leaving the step or changing the Bud, as today.
- Finish later: closes setup without completing it and sets
  `deferred_setup`, exactly as today. No new persisted flag is added.
- Draft saved in step 3 (designer's call): the Bud is real once saved, so it is
  kept. Finish later or closing keeps it (it counts toward plan capacity and
  shows in the sidebar, honestly). Going Back to step 2 and picking another
  specialty re-saves the same Bud with the new specialty; tools already
  connected stay connected and are listed as connected in step 3.
- Plan capacity: the note and the "New Bud" block still apply before step 1.
- Members who are not owners or admins can view but not save, as today.
- Editing an existing Bud opens the direct edit view, never this flow.

## What moves out of the creation flow

Look grid, color swatches and custom color, purpose and guidance text, and the
working-style sliders are no longer steps when creating a Bud. They stay in the
edit view tabs, with the defaults used today. The welcome lineup widget, the
seven-step progress dots and the ready page are replaced.

## Motion and accessibility

- Curves: `motion.EASE` (0.23, 1, 0.32, 1) for things appearing; the in-out
  curve (0.77, 0, 0.175, 1) for a Bud gliding between positions. Large glides
  about 0.6 s; text and controls 0.25 to 0.4 s; leaving is faster than arriving.
- Reduce Motion (system setting or the app's): no bob, orbit float, hop, glide
  or grow. Opacity changes only; positions jump.
- Nothing animates in response to a keyboard shortcut, and no animation blocks
  input.
- Light and dark themes both supported, using `theme.py` and `zen_theme` tokens.
- All controls are reachable by keyboard and named for screen readers; the
  progress marks announce "Step N of 4".
- Animations stop when the dialog is hidden.

## Left to the builder

- Exact widget structure, timers versus `QPropertyAnimation`, and how the stage
  paints orbit icons (connector SVGs already exist in `assets/connectors`).
- Final specialty sentences, within the product-writing rule.
- Window size, as long as all four screens fit the current minimum size.
- Updating or replacing the existing `test_bud_setup.py` tests that assume seven
  steps, keeping every behaviour listed above covered.

## Calls made by the designer (owner may override)

- The specialty pick replaces the separate look picker during creation.
- Color is not part of creation. The saved color is the specialty's base art
  color (`bud_art.BASE_COLORS`), so the sprite is never tinted. The glow colors
  are display-only and match each Bud's art.
- Navigator greets on step 1 regardless of which Bud is picked later.
- The handoff lands in the current conversation rather than a new one.
