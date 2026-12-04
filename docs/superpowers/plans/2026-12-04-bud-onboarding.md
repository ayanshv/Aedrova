# Bud Onboarding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the seven-step "create a Bud" wizard with a four-screen animated flow (meet, pick, connect, name) and a handoff that posts the new Bud's introduction to the conversation for everyone.

**Architecture:** A new `BudIntro` widget hosts the four screens inside the existing `DotDialog` whenever it is in wizard mode; editing an existing Bud keeps today's tab view untouched. Characters, glows and orbiting tool icons are painted by one `BudStage` widget; text, buttons, rows and fields stay real Qt widgets. OAuth logic moves out of `ConnectorsDialog` into a small `BudOAuth` object that both the gallery and the new connect rows use. The introduction is posted through a new `post_bud_introduction` database function.

**Tech Stack:** Python 3.12, PySide6 (QPainter, QVariantAnimation, QPropertyAnimation), pytest + pytest-qt, PGlite migration tests (`scripts/test_database.py`), Supabase SQL.

**Spec:** `docs/superpowers/specs/2026-12-04-bud-onboarding-design.md` (approved December 4, 2026). Visual reference: `work/bud-onboarding-mockup/index.html`.

## Global Constraints

- Run every pytest and render command with `QT_QPA_PLATFORM=offscreen` (otherwise Qt windows grab the owner's typing).
- Never add Claude co-author or attribution lines to commits (owner rule).
- Product copy: plain, short; em dashes sparingly (`.cursor/rules/product-writing.mdc`).
- Curves: `motion.EASE` (0.23, 1, 0.32, 1) for appearing; `motion.ease_in_out()` (0.77, 0, 0.175, 1) for a Bud gliding between positions. Large glides 600 ms; text/controls 250–400 ms; leaving faster than arriving (140–160 ms).
- Reduce Motion (`motion.reduced()`): no bob, orbit float, hop, glide or grow; opacity only, positions jump.
- Pick-step glow: only the selected Bud; about 620 × 480 before blur; old fades out in 350 ms, new fades in over 1100 ms (opacity) with a grow from 0.82 to 1.0 over 1500 ms; no sliding. Dark strength 0.55, light 0.38. The step-1 group glow is off on the pick step.
- Glow colors (display only): builder `#6FA8FF`, designer `#A88BEB`, marketing `#F2C14E`, finance `#A8D47F`, research `#70C8B7`, product `#F29E8A`.
- Saved Bud color on create: `bud_art.BASE_COLORS[LOOKS.index(look)]`, never a glow color.
- Never claim a tool is connected or a Bud ready before the service confirms it.
- Do not edit `aedrova.dots.roles.ROLES`.
- Do not change the edit view (tabs Look, Name and color, Purpose, Working style, Tools).
- No installer build or publish (owner hold).

## Review Focus

1. **Browser sign-in never returns** (person closes the tab): the row must return to Ready with "Sign-in expired. Try again." after the existing 600 s deadline or when the dialog hides, and polling must stop. Test in Task 3 and Task 5.
2. **Service rejects the draft save during connect** (name taken by an agent, capacity full): the row stays Ready, the dialog status shows the service error, and no browser opens. Test in Task 6.
3. **Introduction RPC missing on the hosted project** (migration not applied yet): handoff still completes, nothing extra is shown, no error dialog, and nothing is retried in a loop. Test in Task 7.
4. **Back from step 3 to step 2 after a tool connected, then another specialty picked**: the same Bud id is re-saved with the new specialty and the connected tool stays listed as Connected in step 3. Test in Task 6.
5. **Window resized or theme switched mid-flow**: stage re-lays out without animating from stale positions, and colors follow the theme. Test in Task 4.

---

### Task 1: Copy and tool choice

**Files:**
- Create: `src/aedrova/desktop/bud_intro_copy.py`
- Test: `tests/test_bud_intro_copy.py`

**Interfaces:**
- Produces:
  - `SPECIALTIES: dict[str, Specialty]` where `Specialty` is a frozen dataclass `(key: str, label: str, sentence: str, glow: str)`, keyed by `LOOKS` order. Labels come from `bud_art.LABELS`; sentences from the mockup's `ROLES` array (`what` field); glows from Global Constraints.
  - `ORDER: tuple[str, ...] = ("designer", "research", "builder", "marketing", "finance", "product")` (left-to-right lineup; Navigator third so it greets from near the centre).
  - `intro_tools(role: str, providers: list[dict]) -> list[str]`: up to 3 provider ids from `ROLES[role]` core then additional, dropping `"llm"` and ids not present in `providers` (the list from `/api/buds/connectors`).
  - `tool_reason(provider_id: str) -> str`: one-line reason per provider (mockup text; fallback `NAMES[id]`'s provider description).
  - `continue_label(connected_names: list[str], total: int) -> str`: `"Continue"`, `"Continue with Stripe"`, `"Continue with 2 tools"`, `"All set · Continue"`.
  - `introduction_text(owner_first_name: str, bud_name: str, label: str, connected_names: list[str]) -> str`.

- [ ] **Step 1: Write failing tests**

```python
def test_intro_tools_keeps_core_first_and_drops_llm_and_unknown():
    providers = [{"id": i} for i in ("notion", "search", "github")]
    assert intro_tools("research", providers) == ["search", "notion"]
    assert intro_tools("builder", [{"id": "github"}, {"id": "vercel"}]) == ["github", "vercel"]
    assert intro_tools("marketing", []) == []
    assert len(intro_tools("product", [{"id": k} for k in NAMES])) == 3

def test_continue_label_reflects_progress():
    assert continue_label([], 2) == "Continue"
    assert continue_label(["Stripe"], 2) == "Continue with Stripe"
    assert continue_label(["GitHub", "Vercel"], 3) == "Continue with 2 tools"
    assert continue_label(["Stripe", "Notion"], 2) == "All set · Continue"

def test_introduction_names_only_connected_tools():
    text = introduction_text("Ayansh", "Orbit", "Finance", [])
    assert "Stripe" not in text and "@Orbit" in text and "ask" in text
    assert "Stripe" in introduction_text("Ayansh", "Orbit", "Finance", ["Stripe"])

def test_every_look_has_copy_and_a_glow():
    assert set(SPECIALTIES) == set(LOOKS) == set(ORDER)
    assert all(s.sentence and s.glow.startswith("#") for s in SPECIALTIES.values())
```

- [ ] **Step 2:** Run `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_bud_intro_copy.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement the module. Introduction copy: `"Hi {first}, I'm {name}, your {label} Bud. Mention @{name} and I'll jump in{tool_part}. I'll always ask before I change anything."` where `tool_part` is `" with what I know from {A}"` / `"{A} and {B}"` when connected, else `". You can add tools from my settings"` (adjust punctuation so the sentence reads cleanly).
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat: add Bud onboarding copy and tool choice`.

### Task 2: Shared introduction in the database

**Files:**
- Create: `supabase/migrations/202612040001_bud_introductions.sql`
- Create: `supabase/tests/bud_introductions.sql`
- Modify: `scripts/test_database.py` (add both paths after `agent_names.sql`)
- Modify: `src/aedrova/identity/service.py` (new method beside `publish_chat_agent_reply`, around line 966)
- Test: `tests/test_bud_intro_service.py`

**Interfaces:**
- Produces SQL: `public.post_bud_introduction(p_id uuid, p_workspace uuid, p_channel uuid, p_dot uuid, p_body text, p_avatar jsonb) returns uuid`, security definer, granted to `authenticated` only.
- Produces Python: `IdentityService.post_bud_introduction(workspace: str, channel: str, dot: str, body: str, avatar: dict) -> str | None` (returns the reply id; returns `None` when the function does not exist on the server, PostgREST code `PGRST202`; re-raises anything else). Runs `credential_rules` on the body like `save_agent_reply`.

SQL behaviour:
- New table `public.bud_introductions(dot_id uuid primary key references public.workspace_dots(id) on delete cascade, reply_id uuid not null references public.agent_reply_history(id) on delete cascade, created_at timestamptz not null default clock_timestamp())`, RLS on, no direct grants.
- Caller must be `owner` or `admin` of `p_workspace`; the dot must belong to the workspace and not be deleted; caller must pass `aedrova_private.can_read_channel(p_channel)` and the channel must be in the workspace. Otherwise raise `42501`.
- Body 1–600 chars after trim, same credential regex as `save_agent_reply`; otherwise `22023`.
- If a row exists for `p_dot`, return its `reply_id` without inserting (idempotent).
- Insert into `agent_reply_history` with `prompt_id null`, `parent_id null`, `agent_name` = the dot's name, `source_channels = array[p_channel]`, `shared = true`, `author_id` = caller; insert into `bud_introductions`; `perform aedrova_private.wake_channel_peers(p_channel, caller)`.

- [ ] **Step 1: Write the SQL test** in the style of `supabase/tests/shared_chat_activity.sql`: an owner posts an introduction; a member reader sees it via `agent_reply_history` select (shared); a second call returns the same id and the count stays 1; a plain member calling it raises `42501`; a body containing `ghp_` plus 36 characters raises `22023`; a dot from another workspace raises `42501`.
- [ ] **Step 2:** Run `uv run python scripts/test_database.py`. Expected: FAIL (function missing). Also `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_database_coverage.py` fails until the runner lists the files.
- [ ] **Step 3:** Write the migration and add both runner entries.
- [ ] **Step 4: Write the Python test** with a stub `client.rpc` that (a) returns an id, asserting the parameter names `p_id, p_workspace, p_channel, p_dot, p_body, p_avatar`; (b) raises an error with `code == "PGRST202"`, asserting `None`; (c) a body with a credential raises `ValueError` before any RPC.
- [ ] **Step 5:** Implement the method. Run both test commands. Expected: PASS.
- [ ] **Step 6:** Commit `feat: post a shared introduction when a Bud is created`.

### Task 3: Move OAuth into `BudOAuth`

**Files:**
- Create: `src/aedrova/desktop/bud_oauth.py`
- Modify: `src/aedrova/desktop/bud_connectors.py:851-1054` (`stop_oauth`, `connect_oauth`, `poll_oauth`, `select_oauth_resource` delegate to `BudOAuth`)
- Test: `tests/test_bud_oauth.py`; existing `tests/test_bud_setup.py` OAuth tests must still pass unchanged.

**Interfaces:**
- Produces `class BudOAuth(QObject)` with signals `waiting()`, `choose_resource(list, bool)` (resources as `[{"id", "name"}]`, `requires_link`), `connected()`, `failed(str)`; constructor `BudOAuth(parent: QObject, run: Callable, workspace: str)` where `run` is the dialog's `run(operation, completed)`; methods `start(provider: dict, bud_id: str) -> None`, `select(resource: str) -> None`, `enable_search(bud_id: str, topic: str) -> None`, `stop() -> None`; attributes `state: str`, `deadline: float`, `timer: QTimer` (3000 ms), `active: bool` property.
- Keeps today's checks verbatim: state regex `[A-Za-z0-9_-]{40,100}`, URL must equal `connector_origin()/buds/authorize/<state>`, 600 s deadline, `QDesktopServices.openUrl`, `/api/buds/oauth/start|status|select`, `/api/buds/connections/search`.
- Failure messages (exact): `"Sign-in expired. Try again."`, `"Sign-in did not finish. Try again."`, `"Your browser could not open. Try again."`, `"The service returned an invalid sign-in link."`.

- [ ] **Step 1: Write failing tests** for: start opens the URL and arms the timer; poll `connected` emits `connected` and stops; poll `choose_resource` emits resources and keeps state; poll `failed` emits the failure message; deadline passed emits `"Sign-in expired. Try again."` and stops the timer; external redirect URL emits the invalid-link message and opens nothing; `stop()` stops the timer and clears state.
- [ ] **Step 2:** Run `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_bud_oauth.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `BudOAuth`, then make `ConnectorsDialog` own one (`self.oauth_flow`) and route its existing UI updates through the signals. Keep `ConnectorsDialog.oauth_state` and `oauth_timer` as read-only properties forwarding to the session, so existing tests keep working.
- [ ] **Step 4:** Run `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_bud_oauth.py tests/test_bud_setup.py tests/test_connected.py -q`. Expected: PASS.
- [ ] **Step 5:** Commit `refactor: share Bud OAuth between the gallery and onboarding`.

### Task 4: `BudStage`, the painted characters

**Files:**
- Create: `src/aedrova/desktop/bud_stage.py`
- Test: `tests/test_bud_stage.py`

**Interfaces:**
- Consumes: `SPECIALTIES`, `ORDER` (Task 1); `bud_art.paint_bud`, `sprite`, `blinking_sprite`; `motion`.
- Produces `class BudStage(QWidget)`:
  - signal `picked(str)` (look key), emitted on click or Space/Enter on the focused Bud during scene `"pick"`.
  - `set_scene(scene: str, chosen: str, *, animate: bool = True) -> None`, scene in `"meet" | "pick" | "connect" | "name" | "hidden"`.
  - `targets() -> dict[str, tuple[QPointF, float, float]]` (centre, size, opacity) for tests and the handoff.
  - `say(text: str) -> None` (empty hides the bubble); bubble anchors above the speaking Bud (Navigator in `"meet"`, chosen otherwise).
  - `set_tools(keys: list[str]) -> None`; `set_tool_state(key: str, state: str) -> None` with states `"ready" | "busy" | "connected" | "unavailable"`; `hop() -> None`.
  - `glow_level(key: str) -> float` (current pick-glow opacity, for tests).
- Layout per scene (fractions of widget height `H`, width `W`, centre `cx`), copied from the mockup's `layout()`:
  - meet: sizes 84, gap `min(96, (W-120)/6)`, `y = min(200, 0.3H) + off² × 5` with `off = k − 2.5`; entry stagger 70 ms starting at 120 ms, rising 26 px; greeting bubble 1150 ms after first show.
  - pick: chosen 92 lifted 10, others 70 at opacity 0.72; gap `min(104, (W-100)/6)`; `y = min(180, 0.27H)`; names painted under each Bud.
  - connect: chosen 96 at `y = min(150, 0.22H)`, others opacity 0; tools spring from the Bud centre (start scale 0.6) to angles −155°/−25° (two tools) or −160°/−20°/35° (three) at radius 92 (third 74), vertical squash 0.72, stagger 80 ms after 260 ms; on `connected` the icon moves to 0.84 × radius and shows a green `#3FB27F` check badge.
  - name: chosen 120 at `y = min(190, 0.28H)`.
- Bob ±5 px over 3.4 s with per-Bud phase; blinks every 3.2–5.8 s for 140 ms with eyes-only sprites. All timers stop on `hideEvent` and under `motion.reduced()`.
- Resize or theme change calls `set_scene(current, chosen, animate=False)`.

- [ ] **Step 1: Write failing tests**: meet places six Buds in `ORDER` left to right with the ends lower than the middle; pick makes the chosen Bud the largest and the only one with `glow_level > 0` once animations finish (use `animate=False`); picking another Bud switches `glow_level` without any glow position change; connect hides the other five (opacity 0); `picked` fires on click at a Bud's centre; `set_tool_state("github", "connected")` moves that icon closer to the Bud; with `QApplication.instance().setProperty("reduceMotion", True)` no timer is active after `set_scene`; resizing then reading `targets()` matches a fresh `set_scene(..., animate=False)`.
- [ ] **Step 2:** Run `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_bud_stage.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement. Animate positions with one `QVariantAnimation` (0→1) per scene change interpolating each Bud from its current to its target; glows with per-Bud opacity/scale animations per Global Constraints; tools with per-icon animations. Paint glows as radial gradients (no `QGraphicsBlurEffect`).
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat: add the animated Bud stage for onboarding`.

### Task 5: `ConnectRow`, one tool row

**Files:**
- Create: `src/aedrova/desktop/bud_connect_row.py`
- Test: `tests/test_bud_connect_row.py`

**Interfaces:**
- Consumes: `BudOAuth` (Task 3), `tool_reason` (Task 1).
- Produces `class ConnectRow(QFrame)`:
  - `ConnectRow(provider: dict, bud_label: str, start: Callable[[ConnectRow], None], parent=None)`; `start` is called when the person activates a Ready row (the flow saves the draft, then calls `row.begin(oauth)`).
  - `begin(oauth: BudOAuth) -> None`, `state: str` (`"ready" | "busy" | "choose" | "connected" | "unavailable"`), signal `state_changed(str, str)` (provider id, state).
  - Whole row is clickable and keyboard-activatable (Enter/Space); fixed-width button (116 px) whose label cross-fades.
- Copy (exact): Ready subtitle = `tool_reason(id)`; Busy = `"Finish in your browser. We'll pick up right here."`; Connected = `"Connected · {bud_label} asks before any change"`; Unavailable = `"Sign-in isn't available for this tool yet."` with button `"Not available yet"` disabled; Failure messages from `BudOAuth.failed`, then back to Ready with button `"Try again"`.
- Choose: the row grows in place with a `ChoiceBox` of resources or a link field (`requires_link`), plus a `"Use this"` button calling `oauth.select(...)`; managed web search (`provider["managed_available"]`) shows a topic field prefilled with `"{workspace name} research"` and calls `oauth.enable_search(...)`. (Builder call: the service requires a topic, so search cannot be a single click.)
- A provider already in the Bud's `connections` starts in `"connected"`.

- [ ] **Step 1: Write failing tests** with a fake `BudOAuth` (plain `QObject` with the same signals): each state's subtitle and button text; click on Ready calls `start` once and double-click does not call it twice; `choose_resource([...], False)` shows the picker and `"Use this"` calls `select` with the chosen id; `failed("Sign-in expired. Try again.")` returns to Ready with that subtitle; an unavailable provider ignores clicks; a provider with an existing connection starts Connected.
- [ ] **Step 2:** Run `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_bud_connect_row.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat: add frictionless tool rows for Bud onboarding`.

### Task 6: `BudIntro`, the four screens in `DotDialog`

**Files:**
- Create: `src/aedrova/desktop/bud_intro.py`
- Modify: `src/aedrova/desktop/bud_setup.py` (build `d.intro = BudIntro(d)` and add it beside `d.pages`; delete `BudLineup`, `StepDots` and the welcome, look, identity, purpose, personality and ready wizard pages only where the edit view does not use them; the edit view still needs pages 1–5)
- Modify: `src/aedrova/desktop/dots.py` (`new_dot` shows `d.intro` and hides the tab view; `select`/`pick` hide `d.intro`; `show_step` handles only edit pages; `continue_setup` no longer drives the wizard)
- Modify: `tests/test_bud_setup.py` (replace seven-step tests with the ones below; keep every behaviour test that applies to the edit view)
- Test: `tests/test_bud_intro.py`

**Interfaces:**
- Consumes: Tasks 1, 3, 4, 5; `DotDialog` members `job_role`, `appearance`, `color`, `name`, `providers`, `free_name()`, `save_dot(on_saved=...)`, `current()`, `has_changes()`, `admin()`, `finish_later()`, `capacity`.
- Produces `class BudIntro(QWidget)`: `BudIntro(dialog: DotDialog)`; `start() -> None` (step 1); `step: int` (0–3); `chosen: str`; signal `completed(dict)` (the saved row) emitted after step 4 saves.
- Screens follow the spec and mockup copy exactly ("Meet your Buds", "Who should join first?", "Give {label} its tools", "What should we call it?"); top bar Back / four progress marks (reuse `zen_onboarding.StepDots(4)`, accessible description "Step N of 4") / Finish later.
- Choosing a specialty sets `appearance` and `job_role` to the look key (via `bud_setup.choose_look`) and `color` to `BASE_COLORS[LOOKS.index(look)]` (add the item if missing).
- Connect: `start(row)` calls `dialog.save_dot(on_saved=...)` only when `dialog.has_changes()` or there is no current row, then `row.begin(oauth)`. A pending connection disables Back, Continue and Finish later (today's rule).
- Step 3 with no connectable tools shows `"Tools can be added later from your Bud's settings."` and Continue only.
- Step 4 Continue: `save_dot` with the typed name (trimmed, 1–32 chars; empty disables the button), then `completed.emit(row)`.
- Keyboard: Enter activates the primary button; Left/Right move the pick selection; no animation is triggered by these keys beyond the selection change itself.

- [ ] **Step 1: Write failing tests** (reuse the `editor` fixture): new Bud opens step 0 with six Buds and Navigator's greeting; Continue → step 1 with Navigator chosen and its card; picking Finance sets `job_role`/`appearance` to `finance` and `color` to Finance's base color, and the button reads `"Continue with Finance"`; step 2 lists `intro_tools("finance", providers)`; clicking a Ready row saves once (`len(saved) == 1`) then opens the browser; a save that raises (name taken) leaves the row Ready and opens nothing; Back from step 2 after a connection, pick Research, Continue: the second save has the same id and `role` starting `"Research"`, and the connected row is still Connected; pending connection blocks Back/Continue/Finish later; step 3 with an empty name disables the button; Finish later sets `deferred_setup` and closes; existing Bud opens the edit tabs, never `BudIntro`; a member who is not owner/admin cannot advance past step 1 and sees today's permission message; capacity full shows `BUD_LIMIT` and does not open step 0.
- [ ] **Step 2:** Run `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_bud_intro.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `BudIntro` and the `bud_setup.py`/`dots.py` changes. Step transitions: leaving content fades and moves 18 px left in 150 ms; entering children rise 10 px and fade in, 50 ms apart (reuse `bud_setup.slide_out` pattern or `motion.fade_in`).
- [ ] **Step 4:** Run `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_bud_intro.py tests/test_bud_setup.py tests/test_onboarding.py tests/test_connected.py -q`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: four-screen Bud onboarding replaces the seven-step wizard`.

### Task 7: Handoff into the conversation

**Files:**
- Create: `src/aedrova/desktop/bud_handoff.py`
- Modify: `src/aedrova/desktop/dots.py` (on `BudIntro.completed`: accept the dialog, then call `play_handoff`)
- Test: `tests/test_bud_handoff.py`

**Interfaces:**
- Consumes: `introduction_text` (Task 1), `IdentityService.post_bud_introduction` (Task 2), `BudStage` art via `bud_art.sprite`.
- Produces `play_handoff(window, row: dict, owner_first_name: str) -> None`:
  - If no conversation is open, open the workspace's first channel (the same call the sidebar uses).
  - Overlay a transparent child widget on `window` that draws the Bud sprite at the conversation's centre and glides it (600 ms, in-out curve) to where the next message avatar will sit, shrinking to 34 px; then fades out (150 ms) and removes itself. Under Reduce Motion, skip the overlay.
  - Post the introduction off the UI thread with `window`'s existing background-run helper: `post_bud_introduction(workspace, channel, row["id"], text, avatar)` where `avatar` is `{"appearance": look, "color": row["color"]}`; on success insert it through the same path that renders shared agent replies (`connected.py` around lines 509–520); on `None` (function missing) or any error, do nothing visible and log once.
  - The new Bud's sidebar row gets a brief tint in its glow color (fade in 400 ms, fade out over 1200 ms; skipped under Reduce Motion).
  - The greeting's first name comes from the signed-in user's display name (first word), falling back to no name ("Hi, I'm Orbit…").
  - Connected tool names come from `row["connections"]` with `status == "Connected"`, mapped through `NAMES`.

- [ ] **Step 1: Write failing tests**: with a fake service returning an id, the conversation shows one Bud message from the Bud's name with the introduction text; a second `play_handoff` for the same Bud shows still one message (server is idempotent; the fake returns the same id); a service returning `None` adds nothing and raises nothing; text names Stripe only when the row has a Connected Stripe connection; with Reduce Motion no overlay widget is created; with no open conversation the first channel opens before posting.
- [ ] **Step 2:** Run `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_bud_handoff.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat: Bud glides into the conversation and introduces itself`.

### Task 8: Verify, document, hand off

**Files:**
- Create: `scripts/render_bud_onboarding.py` (offscreen render of each step in light and dark to `work/bud-onboarding/`)
- Modify: `docs/milestones.md` (one short entry with the owner action below)
- Modify: `docs/bud-personality-and-motion.md` only if it describes the old wizard steps.

- [ ] **Step 1:** Run the full suite: `QT_QPA_PLATFORM=offscreen uv run pytest -q`. Expected: all pass, same count as before plus the new tests (record both numbers).
- [ ] **Step 2:** Run `uv run python scripts/test_database.py`. Expected: all migrations and SQL tests pass, including `bud_introductions.sql`.
- [ ] **Step 3:** Render with `QT_QPA_PLATFORM=offscreen uv run python scripts/render_bud_onboarding.py` and compare each PNG against the mockup screens (meet, pick with Finance chosen, connect with one Connected row, name, light and dark).
- [ ] **Step 4:** Run `uv run ruff check src tests scripts`. Expected: no errors.
- [ ] **Step 5:** Add the milestones entry. Owner action, required before release, not now: apply `supabase/migrations/202612040001_bud_introductions.sql` to the hosted Supabase project (SQL editor or `supabase db push`); until then Buds are created normally but the introduction is not posted. The installer remains on hold.
- [ ] **Step 6:** Commit `docs: record Bud onboarding and its migration`.
