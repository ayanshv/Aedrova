# Google Docs, Slides and Sheets for Buds Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Buds create, read and edit Google Docs, Slides and Sheets on the per-file
`drive.file` scope, with picked files that ask before every edit and preview cards in the
desktop chat.

**Architecture:** One `google` workspace connection on the website backs three catalog
providers (`google_docs`, `google_slides`, `google_sheets`). Tools run in the Bud task loop
like Notion's. A per-workspace file list decides what a Bud may touch and whether an edit
asks. Write results and approvals carry a structured `card`; the desktop draws it as a
`GoogleFileCard`, fetching Google's images on demand through a pass-through endpoint.

**Tech Stack:** Website: Python, FastAPI, SQLAlchemy, httpx, pytest. Desktop: Python,
PySide6, pytest (offscreen). Google: OAuth 2.0, Drive v3, Docs v1, Slides v1, Sheets v4,
Picker.

**Spec:** `docs/superpowers/specs/2026-12-14-google-docs-slides-sheets-design.md`

## Global Constraints

- Scopes requested: `openid email https://www.googleapis.com/auth/drive.file`. Nothing wider.
- One flag, `AEDROVA_GOOGLE_DOCS` (config `google_docs_enabled`, default False), hides
  everything Google while off: gallery entries, connect flow, Picker page, folder and file
  APIs, image endpoint, every tool.
- Roles (all recommended, `True`): Docs: product, research, marketing. Slides: product,
  marketing. Sheets: finance, product, marketing.
- Connection lifetime: 30 days, as other tool connections.
- No document content or preview image is stored on the server or on disk. Images pass
  through; the desktop keeps them in memory only.
- A file not on the workspace's file list is refused, whatever Google would allow.
- Edits to `picked` files are consequential, always. Edits to `created` files are low.
- Approvals show the whole change. Cap per change on a picked file: 20,000 characters of
  text, or 500 cells.
- Picker: open to the member who connected Google and workspace admins only. The browser
  gets an access token only (never the refresh token).
- Google's official Docs, Slides and Sheets icons, unchanged.
- Copy follows `.cursor/rules/product-writing.mdc`. Exact strings below are fixed.
- Desktop tests run with `QT_QPA_PLATFORM=offscreen`. Website tests:
  `.venv/bin/python -m pytest -q -p no:cacheprovider`.
- No Co-Authored-By or other Claude attribution in commits.

## Review Focus

1. A picked file edited in Google between the approval card and the yes: nothing is
   written; the Bud asks again with a fresh preview (Task W5, W6, W7, W8 tests).
2. A Bud names a file id that is not on the list (from an old chat or guessed): refused
   with "That file isn't shared with Aedrova. Add it from Google first." (Task W6).
3. Google reconnected under a different account: files added under the old account are
   refused with "Added under another Google account", not deleted (Task W3, W6).
4. Image fetch fails or Google's link expired: the card shows the file row alone, no
   layout jump, no error dialog (Task D2).
5. An older desktop without `GoogleFileCard`: approvals and steps still show today's text
   `preview` and summary (Task W5 keeps both fields; Task D3 test).

## Owner actions this plan needs (not code)

- Google Cloud project for connectors (separate from sign-in and FCM): OAuth client (Web),
  consent screen in Testing with the owner's test accounts, APIs on: Drive, Docs, Slides,
  Sheets, Picker. Picker API key restricted to `https://aedrova.com/*` and the staging host.
  Project number (the Picker app id). Put `GOOGLE_BUD_CLIENT_ID`,
  `GOOGLE_BUD_CLIENT_SECRET`, `GOOGLE_PICKER_API_KEY`, `GOOGLE_PICKER_APP_ID` in Render for
  `aedrova-website` and `aedrova-bud-worker` (staging first). Redirect URI:
  `https://<host>/api/buds/oauth/callback`. Steps go into `docs/bud-connectors.md` (Task W10).
- Approve downloading Google's official Docs, Slides and Sheets icons from Google's
  Workspace brand resources (Task W10 and D2 wait on this; use placeholders until then).
- Live acceptance on staging before turning the flag on in production (Task F1).

---

## Website (worktree `/Users/ayanshvarma/Documents/Aedrova_site-wt-connectors`)

Before Task W1: `git fetch origin && git switch -c codex/google-docs-slides origin/main`.

### Task W1: Flag, catalog entries and the shared Google connection

**Files:**
- Modify: `aedrova_site/config.py` (flag and four Google settings)
- Modify: `aedrova_site/bud_providers.py` (CATALOG, META, `connection_provider`, `is_google`)
- Modify: `aedrova_site/bud_tools/registry.py` (row lookup through `connection_provider`)
- Modify: `aedrova_site/bud_connections.py` (catalog hides Google while the flag is off)
- Test: `tests/test_google_catalog.py`

**Interfaces:**
- Produces: `config.google_docs_enabled: bool` (env `AEDROVA_GOOGLE_DOCS`),
  `config.google_bud_client_id`, `google_bud_client_secret`, `google_picker_api_key`,
  `google_picker_app_id` (str, default "").
- Produces: `GOOGLE_APPS = ("google_docs", "google_slides", "google_sheets")`;
  `connection_provider(provider: str) -> str` ("google" for the three, else the provider);
  `is_google(provider: str) -> bool`.
- Produces: `CATALOG["google"]` entry for the connection itself (name "Google"), not shown
  in the gallery (`shows_in_catalog` False); `META["google"] = Meta("native", {})`.

- [ ] **Step 1: Write the failing tests**

```python
def test_google_apps_fit_their_roles():
    assert fits("google_docs", "research") and fits("google_slides", "marketing")
    assert fits("google_sheets", "finance") and not fits("google_slides", "finance")
    assert not fits("google_docs", "builder")

def test_google_apps_share_one_connection():
    assert {connection_provider(p) for p in GOOGLE_APPS} == {"google"}
    assert connection_provider("notion") == "notion"

def test_google_tools_use_the_google_row(fake_connections, product_bud):
    # one "google" row connected; a registered google_docs read tool is available
    ts = toolset(fake_connections, product_bud, user, live=False)
    assert any(t.name == "google_docs.list_files" for t, _ in ts.available)

def test_flag_off_hides_everything_google(client_flag_off):
    providers = client_flag_off.get("/api/buds/connectors").json()["providers"]
    assert not any(p["provider"].startswith("google") for p in providers)
    # and toolset offers and blocks no google tool
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_google_catalog.py`
Expected: FAIL (ImportError on `connection_provider`).

- [ ] **Step 3: Implement**

Add the three catalog entries (names "Google Docs", "Google Slides", "Google Sheets"; one
line each of scope text: "Files you pick or Buds create. Nothing else in your Drive."),
META with the roles in Global Constraints, and the hidden `google` entry. In `toolset`,
match `r["provider"] == connection_provider(tool.provider)`; skip every Google tool
entirely (neither available nor blocked) while `google_docs_enabled` is False. In
`offered`, Google writes need only the main flag. Per-Bud switch-off and refusals keep
using the app provider (`google_docs` and so on).

- [ ] **Step 4: Run the new tests and the connection suites**

Run: `.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_google_catalog.py tests/test_bud_connections.py tests/test_bud_tools.py`
Expected: all pass.

- [ ] **Step 5: Commit** — "Add Google Docs, Slides and Sheets to the catalog behind one Google connection"

### Task W2: Connect Google (OAuth)

**Files:**
- Modify: `aedrova_site/bud_oauth.py` (PROVIDERS entry, authorize extras, account label)
- Modify: `aedrova_site/bud_tools/scopes.py` (`REQUESTED["google"]`)
- Test: `tests/test_google_oauth.py`

**Interfaces:**
- Consumes: W1 config and `connection_provider`.
- Produces: starting OAuth for any of the three apps connects provider `google`; the stored
  row has `provider="google"`, `resource=<Google account email>`, scopes as granted,
  `expires` 30 days out (desktop-sent hours, as for other providers).

- [ ] **Step 1: Failing tests**: start for `google_slides` redirects to
  `https://accounts.google.com/o/oauth2/v2/auth` with `scope` exactly
  `openid email https://www.googleapis.com/auth/drive.file`, `access_type=offline`,
  `prompt=consent`, `include_granted_scopes=true`, PKCE; callback exchanges at
  `https://oauth2.googleapis.com/token` and stores one `google` row whose resource is the
  email from the `id_token` claims (verify `aud` equals the client id and `iss`); a second
  connect from `google_docs` updates the same row; refresh uses the refresh token and keeps
  it when Google omits a new one; the flag off returns "Google tools are not available
  yet."
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** following the GitHub and Figma entries. Decode the `id_token`
  payload only after the token response came over TLS from Google's token endpoint (no
  signature fetch needed for a token received directly from Google; check `aud`, `iss`,
  `exp`).
- [ ] **Step 4: Run** `tests/test_google_oauth.py tests/test_bud_oauth.py`, expect pass.
- [ ] **Step 5: Commit** — "Connect Google for Buds with per-file Drive access"

### Task W3: The workspace's Google file list and Bud folder

**Files:**
- Create: `aedrova_site/google_files.py`
- Test: `tests/test_google_files.py`

**Interfaces:**
- Produces: `class GoogleFiles(store)` creating, inside its own transaction like
  `WorkspaceConnections`:
  `google_files(workspace TEXT, file_id TEXT, app TEXT, title TEXT, origin TEXT, account TEXT, added_by TEXT, added BIGINT, available INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(workspace,file_id))`
  with `origin IN ('picked','created')`, `app IN ('docs','slides','sheets')`, and
  `google_folders(workspace TEXT PRIMARY KEY, folder_id TEXT, name TEXT, account TEXT, set_by TEXT, updated BIGINT)`.
- Methods:
  `add(workspace, file_id, app, title, origin, account, added_by) -> dict` (a `created`
  row is never downgraded to `picked`); `get(workspace, file_id) -> dict | None`;
  `list(workspace, app=None) -> list[dict]`; `mark_unavailable(workspace, file_id)`;
  `remove(workspace, file_id)`; `folder(workspace) -> dict | None`;
  `set_folder(workspace, folder_id, name, account, user)`;
  `usable(workspace, file_id, account) -> dict` raising `Denied` with the exact messages:
  not listed: "That file isn't shared with Aedrova. Add it from Google first.";
  other account: "Added under another Google account. Reconnect that account to use it.";
  unavailable: "That file is no longer available in Google.".

- [ ] **Step 1: Failing tests** for each method and message, including: re-adding a
  `created` file as `picked` keeps `created`; a different account is refused but the row
  stays; `remove` deletes only the row.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Wire one `GoogleFiles` instance into the services container
  next to `WorkspaceConnections`.
- [ ] **Step 4: Run, expect pass.**
- [ ] **Step 5: Commit** — "Keep the list of Google files a workspace's Buds may use"

### Task W4: Picker page, file and folder APIs

**Files:**
- Create: `aedrova_site/google_picker.py` (routes)
- Create: `aedrova_site/templates/google-picker.html`
- Modify: `aedrova_site/app.py` (register routes; CSP allows `https://apis.google.com` and
  `https://docs.google.com` frames on this page only)
- Test: `tests/test_google_picker.py`

**Interfaces:**
- Consumes: W1, W2 (connection row, `connections.access(row)` for a fresh token), W3.
- Produces routes (all 404 while the flag is off):
  - `GET /buds/google/picker?workspace=<id>&mode=files|folder` — page.
  - `POST /api/buds/google/picker/token {workspace}` → `{token, expires_in, api_key, app_id, owner_name}`;
    only the connector (`row["user"]`) or an admin (`connections.is_admin`); others get
    403 "Ask {name} to add files from Google."
  - `POST /api/buds/google/files {workspace, ids: [..]}` → `{added: [{file_id, app, title}]}`;
    each id checked with Drive `files.get?fields=id,name,mimeType` using the connection's
    token; only Docs, Slides, Sheets mime types; origin `picked`, account = row resource.
  - `POST /api/buds/google/folder {workspace, folder_id}` (mime must be folder) and
    `POST /api/buds/google/folder/create {workspace}` creating "Aedrova" with
    `drive.files.create` (mimeType folder) → `{folder_id, name}`.
  - `GET /api/buds/google/files?workspace=` → list; `DELETE /api/buds/google/files/{file_id}?workspace=`.
- Page copy: heading "Add files from Google"; line "Showing {owner}'s Google Drive";
  after adding: "Added {n} files. You can close this page."; folder mode heading
  "Pick a folder for Bud files", button "Create a folder named Aedrova".

- [ ] **Step 1: Failing tests**: token route refuses a plain member and returns no
  `refresh` field for an admin; files route refuses a non-Google mime and an id Drive
  returns 404 for; folder route refuses a non-folder; all routes 404 with the flag off;
  page has `Content-Security-Policy` allowing only the Google hosts above.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** The page loads `https://apis.google.com/js/api.js`, builds a
  `DocsView` filtered to the three mime types with multi-select (files mode) or
  `setSelectFolderEnabled(true)` with the folder mime type (folder mode), and posts the
  picked ids.
- [ ] **Step 4: Run, expect pass.**
- [ ] **Step 5: Commit** — "Let the connector and admins pick Google files and the Bud folder"

### Task W5: Per-call risk, stale guards and cards in the task loop

**Files:**
- Modify: `aedrova_site/bud_tools/registry.py` (`Tool` fields, `Stale`)
- Modify: `aedrova_site/bud_tasks/loop.py` (`_needs_approval`, `_ask`, `_approved`, `_execute`)
- Modify: `aedrova_site/bud_tasks/store.py` (`card TEXT` on `bud_task_steps` and
  `bud_approvals`, `guard TEXT` on `bud_approvals`; `finish_step(..., card=None)`,
  `request_approval(..., card=None, guard=None)`)
- Modify: `aedrova_site/bud_tasks/api.py` (step and approval views include `card`)
- Test: `tests/test_bud_loop_google.py`

**Interfaces:**
- Produces on `Tool`: `risk_for: Callable | None = None` —
  `risk_for(workspace, input) -> "low" | "consequential"`; `propose: Callable | None = None` —
  `propose(client, token, resource, input) -> (card: dict, guard: str)`.
- Produces `class Stale(Exception)` in registry; `run(..., guard=str)` raises it when the
  file moved on.
- Loop: `_needs_approval(tool, input)` uses `risk_for` when present (result validated to be
  one of the two values, else "consequential"); for a consequential call with `propose`,
  the loop calls it, saves `card` and `guard` on the approval and on the
  `approvals[call_id]` record, and `_ask` passes the card; text `preview` is still set.
  After a yes, run receives `guard=`; on `Stale` the loop calls `propose` again and asks
  again (new approval), never writes. A run result with a `card` key stores it on the step.
- API: `GET /api/buds/tasks/{id}` returns `card` (parsed JSON or null) on each step and on
  the approval.

- [ ] **Step 1: Failing tests** with a fake Google tool: low risk on a `created` file runs
  without asking; consequential on `picked` asks and the approval carries `card` and the
  text `preview`; a yes runs with the stored guard; `Stale` on the yes creates a second
  pending approval with a fresh card and no step marked done; a `risk_for` returning
  junk asks; the step's card is returned by the API; a card containing a credential-like
  string is refused like other task data.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** Add columns with the existing `ALTER TABLE ... ADD COLUMN`
  pattern in `TaskStore.__init__`. Store cards with `_json`.
- [ ] **Step 4: Run** the new file plus `tests/test_bud_loop.py tests/test_bud_tasks*.py`, expect pass.
- [ ] **Step 5: Commit** — "Decide approval per call and carry file cards on steps and approvals"

### Task W6: Google client helper and Docs tools

**Files:**
- Create: `aedrova_site/bud_tools/google.py` (shared HTTP, file-list checks, markers, cards)
- Create: `aedrova_site/bud_tools/google_docs.py`
- Modify: `aedrova_site/bud_tools/__init__.py` (import to register)
- Test: `tests/test_google_docs_tools.py`

**Interfaces:**
- Consumes: W3 `GoogleFiles.usable/add/folder`, W5 `risk_for`, `propose`, `Stale`.
- Produces in `google.py`: `call(client, token, method, url, body=None) -> dict` (maps 401
  to `Denied("Needs authorization")`, 404 to unavailable + `mark_unavailable`);
  `marked(client, token, file_id, key) -> bool` and `mark(client, token, file_id, key)`
  using Drive `appProperties` key `aedrova_edit` (creates use `aedrova_create`);
  `card(app, file_id, title, url, meta, kind, **parts) -> dict` (shape below);
  `risk(app)` returning a `risk_for` that reads the file list; `CAP_TEXT = 20000`,
  `CAP_CELLS = 500`.
- Card shape (exact keys): `{"app": "docs"|"slides"|"sheets", "file_id", "title", "url",
  "meta", "kind": "new"|"edited"|"proposed", "heading"?: str, "excerpt"?: [{"text": str,
  "mark": "same"|"added"|"removed"}], "slides"?: int, "changed"?: [int], "slide"?: {"title":
  str, "bullets": [{"text", "mark"}]}, "cells"?: [{"cell": "B4", "old": str|None, "new": str}]}`.
- Tools (names, effect, risk): `google_docs.list_files` read low; `google_docs.read`
  read low (input `file_id`, optional `section`; returns headings outline or one section's
  text, at most 20,000 characters); `google_docs.create` write low (input `title`,
  `markdown`; needs a Bud folder, else Denied "Pick a folder for Bud files first."; file
  created in the folder, added as `created`; result card kind `new`, meta "Google Docs",
  since Drive reports no page count); `google_docs.replace_section` and
  `google_docs.append` write with `risk_for=risk("docs")` and `propose` (card kind
  `proposed` with the whole change as excerpt marks, `guard` = sha256 of the section's
  current text; over `CAP_TEXT` raises Denied "That change is too long to approve at once.
  Split it into smaller edits."). Edited results return card kind `edited` with the
  changed section's marks.
- Supported markdown: `#`, `##`, `###` headings, paragraphs, `-` bullets, `**bold**`.
  A section is a heading paragraph up to the next heading of the same or higher level.

- [ ] **Step 1: Failing tests** with `httpx.MockTransport`: every tool's happy path;
  unlisted file refused with the W3 message; other-account file refused; create without a
  folder refused; retry after a crash finds the marker and does not write twice; append on a
  picked file is consequential, on a created file low; propose returns the whole change and
  a guard; run with a stale guard raises `Stale`; a 21,000-character change is refused;
  Google 404 marks the file unavailable.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement**, following `bud_tools/notion.py` for `_tool`, `verify`, `find`.
- [ ] **Step 4: Run, expect pass.**
- [ ] **Step 5: Commit** — "Let Buds read, create and edit Google Docs"

### Task W7: Slides tools

**Files:**
- Create: `aedrova_site/bud_tools/google_slides.py`
- Test: `tests/test_google_slides_tools.py`

**Interfaces:**
- Consumes: W6 `google.py`.
- Tools: `google_slides.list_files`, `google_slides.read` (slide titles and text) read low;
  `google_slides.create` (input `title`, `slides: [{title, bullets: [str]}]`, 1 to 30
  slides; title slide first) write low, card `new` with `slides` count and meta
  "{n} slides"; `google_slides.update_slide` (`file_id`, `slide` 1-based, `title`,
  `bullets`) and `google_slides.add_slides` (`file_id`, `slides`) write with
  `risk_for=risk("slides")` and `propose` (card `proposed` with `slide` marks, guard = sha256
  of the slide's current text). Edited result card `edited` with `slides` and `changed`,
  meta "Slide 3 changed" / "Slides 3 and 5 changed".

- [ ] **Steps 1–5** as W6: tests for each tool, marker retry, risk by origin, stale guard,
  cap; commit "Let Buds read, create and edit Google Slides decks".

### Task W8: Sheets tools

**Files:**
- Create: `aedrova_site/bud_tools/google_sheets.py`
- Test: `tests/test_google_sheets_tools.py`

**Interfaces:**
- Tools: `google_sheets.list_files`, `google_sheets.read_range` (A1 range, at most 500
  cells) read low; `google_sheets.create` (`title`, `header: [str]`) write low;
  `google_sheets.append_rows` (`file_id`, `sheet`, `rows: [[str]]`) and
  `google_sheets.update_range` (`file_id`, `range`, `values: [[str]]`) write with
  `risk_for=risk("sheets")` and `propose` (card `proposed` with `cells`: old and new for
  updates, new only for appends; guard = sha256 of the range's current values; over 500
  cells Denied "That change is too large to approve at once. Split it into smaller
  edits."). Result cards have no preview parts (Sheets show the file row only).

- [ ] **Steps 1–5** as W6; commit "Let Buds read, create and edit Google Sheets".

### Task W9: Preview images

**Files:**
- Modify: `aedrova_site/google_picker.py` (route)
- Test: `tests/test_google_preview.py`

**Interfaces:**
- Produces: `GET /api/buds/google/preview?workspace=&file=&slide=` →
  `{"mime": "image/png", "data": <base64>}`. Docs: Drive `files.get?fields=thumbnailLink`
  then a credentialed GET of that link (ask for `=s800`). Slides: `presentations.get` for
  page ids, then `pages/{id}/thumbnail?thumbnailProperties.thumbnailSize=MEDIUM`, then GET
  `contentUrl`. Members of the workspace only; file must pass `usable`. No caching headers
  beyond `Cache-Control: no-store`. Max 2 MB, else 404.

- [ ] **Step 1: Failing tests**: a member gets base64 PNG; a guest, a non-member and an
  unlisted file are refused; nothing is written to the database or disk (assert no new
  rows, patch `open`); oversize returns 404; flag off returns 404.
- [ ] **Steps 2–5**; commit "Serve Google preview images without keeping them".

### Task W10: Pages, docs and icons

**Files:**
- Modify: `aedrova_site/templates/policies/privacy.html`, `aedrova_site/templates/trust.html`
  (Google as a tool provider for Docs, Slides and Sheets; "Updated" date bumped to the
  merge day), matching tests in `tests/test_trust_pages.py`, `tests/test_public_pages.py`.
- Modify: `docs/bud-connectors.md` (owner setup from "Owner actions" above, step by step).
- Create: `aedrova_site/static/tools/google-docs.svg`, `google-slides.svg`,
  `google-sheets.svg` (official icons once the owner approves the download; until then
  plain placeholders and a test marked `xfail` with reason "Official Google icons pending
  owner approval"), `LICENSE.md` line naming Google's brand terms.

- [ ] **Steps:** failing page tests for the new text and date; implement; run the full
  website suite `.venv/bin/python -m pytest -q -p no:cacheprovider` (expect all pass);
  commit "Name Google in the privacy and subprocessor pages and document Google setup".

---

## Desktop (worktree `/Users/ayanshvarma/Documents/Aedrova-wt-connectors`, branch `codex/google-docs-slides`)

### Task D1: Task client calls

**Files:**
- Modify: `src/aedrova/dots/tasks.py`
- Test: `tests/test_bud_tasks_client.py`

**Interfaces:**
- Produces: `preview_image(workspace: str, file_id: str, slide: int | None = None) -> bytes | None`
  (None on any error); `google_files(workspace) -> list[dict]`;
  `google_picker_url(workspace, mode="files") -> str`.

- [ ] **Steps 1–5**: tests for decoding, error to None, URL building; commit
  "Fetch Google previews and the picker link from the task client".

### Task D2: `GoogleFileCard`

**Files:**
- Create: `src/aedrova/desktop/google_cards.py`
- Create: `src/aedrova/desktop/assets/google/` (icons; placeholders until owner approval)
- Modify: `src/aedrova/desktop/theme.py` (styles for `GoogleCard*` object names, both themes)
- Test: `tests/test_google_cards.py`

**Interfaces:**
- Consumes: W6 card shape; D1 `preview_image` passed in as `load(file_id, slide) -> bytes | None`
  and run off the UI thread with the existing `Call` runnable pattern.
- Produces: `class GoogleFileCard(QFrame)` with `__init__(card: dict, *, load, bud_name: str, approval: bool = False)`;
  signals `open_requested(str url)`, `decided(bool)` (approval mode only);
  `settle(approved: bool)` shrinking to one line.
- Layout per mockup v3 (`outputs/mockups/google-cards-v3.html`): preview on top, file row
  below (icon 20 px, title 13.5 px semibold, meta 12 px muted, one text action). Well:
  flat, `#F1F3F4` light / `#2A2A2A` dark, fixed height 190 px (docs) and 16:9 slide plus
  strip (slides); bottom fade. Marks: added `#188038` with 1 px underline, removed
  `#D93025` struck; dark `#81C995` / `#F28B82`. Strip markers: current slide outlined
  `#F4B400`, changed slides a 5 px `#188038` dot; choosing a marker loads that slide.
- Exact copy: actions "Open" (docs, sheets, edited decks) and "Present" (new decks);
  "Changed" tag; approval heading "Edit “{title}”?"; line "You picked this {doc|deck|sheet},
  so {bud} asks before changing it."; buttons "Not now" and "Allow edit"; settled lines
  "You allowed the edit to {title}." and "You didn't allow the edit to {title}.";
  unavailable "No longer available".
- Sheets: file row only; approval shows a cell table "Cell · Before · After".
- Image: well shown at final size while loading, no spinner; on None, hide the well and
  keep the file row.

- [ ] **Step 1: Failing tests** (offscreen): each `kind` for docs and slides builds the
  right parts; marks get the right colors in both themes; failed load hides the well with
  no size change of the file row; approval mode emits `decided(True)` on "Allow edit" and
  settles to the exact line; accessible names: "Google Docs file {title}", approval
  "Approval needed: Edit {title}"; Tab reaches the action and both buttons; marker click
  calls `load` with that slide.
- [ ] **Step 2: Run** `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_google_cards.py`, expect FAIL.
- [ ] **Step 3: Implement.** Reuse `motion.rise_in` and `announce()` as `Card` does;
  respect reduced motion.
- [ ] **Step 4: Run, expect pass.**
- [ ] **Step 5: Commit** — "Show Google Docs and Slides as preview cards in the chat"

### Task D3: Cards in the Bud task view

**Files:**
- Modify: `src/aedrova/desktop/bud_task_view.py`
- Test: `tests/test_bud_task_view.py`

**Interfaces:**
- Consumes: D2, W5 API fields `step["card"]`, `approval["card"]`.
- Behaviour: a finished step with a `card` adds a `GoogleFileCard` instead of the
  `ActivityRow`; an approval with a `card` shows the card in approval mode in place of the
  text preview and wires `decided` to `decide`; without `card` everything stays as today.

- [ ] **Steps 1–5**: tests for step card, approval card, decide path, and the no-card
  fallback (Review Focus 5); commit "Use Google file cards for Bud steps and approvals".

### Task D4: Add files from Google

**Files:**
- Modify: `src/aedrova/desktop/bud_connectors.py` (Google connection row actions)
- Test: `tests/test_bud_connectors.py`

**Interfaces:**
- Behaviour: when the `google` connection is connected and the person is the connector or
  an admin, the row shows "Add files from Google" and "Bud folder: {name}" (or "Pick a
  folder for Bud files"), each opening `google_picker_url` in the browser; others see
  "Ask {name} to add files from Google." Hidden entirely when the website reports the
  feature off (`/api/buds/features`).

- [ ] **Steps 1–5**: tests for connector, admin, member and flag-off; run the full desktop
  suite `QT_QPA_PLATFORM=offscreen uv run pytest -q` (expect all pass); commit
  "Add Google files and the Bud folder from the desktop".

---

### Task F1: Live acceptance (owner, staging)

- [ ] Add a ★ row "Google Docs, Slides and Sheets checked live" to
  `docs/free-private-beta-checklist-2026-11-22.md` under Connectors, owner-gated.
- [ ] Owner runs on staging with the flag on: connect Google; pick the Bud folder; Product
  Bud creates a doc and a deck (cards show real previews); picks an existing doc; Bud edits
  it (approval shows the whole change); decline; approve; edit the doc in Google between the
  card and the yes (Bud asks again); sheet append with approval; Picker opened by a plain
  member is refused; disconnect and reconnect with another account (old files refused).
- [ ] Record the result in the checklist. Only then may the flag be turned on in production.
