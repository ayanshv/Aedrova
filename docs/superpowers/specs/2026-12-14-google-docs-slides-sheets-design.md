# Google Docs, Slides and Sheets for Buds: design

Date: December 14, 2026. Status: draft for owner approval.
Parent spec: `2026-12-10-connector-expansion-design.md` (Google section and Wave 2).

## Why

The owner wants Buds to do real document work in Google: the Product Bud writes product
docs and decks, the Marketer Bud drafts copy and decks, the Finance Bud keeps numbers in a
sheet. The work should look premium in the chat: the person sees the document or deck
itself, not a link and a sentence.

This is the first Google slice because it needs no Google app review. Docs, Slides and
Sheets can run on the per-file `drive.file` scope, which Google classes as non-sensitive.
Calendar, Meet, Search Console, Analytics and Ads need Google's app verification, which the
owner starts in parallel. Gmail and broad Drive need a yearly CASA assessment and wait for
it.

## Goals

- A Bud can create a Google Doc, Slides deck or Sheet, and read and edit it.
- A person can hand a Bud an existing file by picking it in Google's own file picker on
  aedrova.com. The Bud can then read and edit that file.
- Edits to a file the person picked always ask first. Creating a file, and editing a file a
  Bud created, do not ask (unless the Bud's profile is set to ask before every write).
- New and edited Docs and Slides show as premium preview cards in the chat, as in the
  approved mockup (v3, "preview first"), in light and dark.

## Non-goals

- Gmail, Calendar, Meet, Drive search, Search Console, Analytics, Ads. Later slices.
- Deleting, trashing, sharing or changing permissions on any file.
- Moving files between folders or renaming files the person picked.
- Preview cards for Sheets. Sheets get the plain file row only.
- Sharing the Bud folder or files from Aedrova. People share the folder in Google.
- Comments and Google suggestion mode. The Docs API cannot create suggestions; Aedrova
  shows its own marks instead.

## Anti-goals

- Broad Drive access. If a design choice needs the `drive` or `drive.readonly` scope, it is
  wrong for this slice.
- Storing document content or preview images on Aedrova's servers or disk. Previews pass
  through and live in the desktop app's memory only.
- A preview that misrepresents the file: an approval card must show exactly the text that
  will change.
- Any change to a picked file without the person's yes.

## Decisions the owner made

| Decision | Owner's choice |
| --- | --- |
| Order | Docs, Slides and Sheets first on `drive.file`; verification for sensitive scopes starts in parallel; Gmail and broad Drive wait for CASA |
| Existing files | Yes, through a Google Picker page on aedrova.com |
| Edits to picked files | Ask first (consequential) |
| Chat cards | Preview first (mockup v3): preview on top, file row below, minimal, Google identity |
| Preview build | Option 1: real Google images for files as they are; drawn previews for changes and approvals |
| Connection lifetime | 30 days, as for other tool connections |

Mockups: `outputs/mockups/google-cards-v3.html` in the desktop connectors worktree
(untracked). The v3 file is the visual reference for the cards.

## Approaches considered (previews)

1. **Real Google images for files as they are, drawn previews for changes.** Chosen.
   Shows the real file wherever it exists, and can show an edit before it happens, which an
   approval needs. Costs two preview paths.
2. **Google images everywhere.** Simplest and always faithful, but no change marks and no
   way to preview an edit before approval. Rejected: breaks the approval card.
3. **Draw everything in the app.** Full control, but slides look fake next to the real
   deck. Rejected: works against the Google identity the owner asked for.

## Scope and access

- One Google connection per workspace (provider key `google`), like other workspace
  connections, with the scopes `drive.file` plus `openid` and `email` for the account
  label. Incremental scopes come later for sensitive Google tools; this slice requests
  only these.
- Google tokens are refreshed with the refresh token. The connection lasts 30 days like
  other tool connections. Note: while the Google app is unverified and in testing, Google
  ends refresh tokens after 7 days and limits use to 100 test users. The connection card
  should say "Reconnect Google" when that happens, as for any expired connection.
- Role fit (`META["google_docs"]` and so on, see Catalog):
  - Docs: Product, Research, Marketing.
  - Slides: Product, Marketing.
  - Sheets: Finance, Product, Marketing.
  All three are recommended (`True`) for those roles. Other roles cannot use them.
- Picked files belong to the workspace. Every Bud whose role fits the file's app can use a
  picked file. Per-Bud switch-off works as for other providers.

### Catalog shape

Three catalog entries (Google Docs, Google Slides, Google Sheets) so the gallery, role fit
and per-Bud switches work as today, all backed by the single `google` workspace
connection. Connecting any one connects Google once; the others then show as connected.
Builder: pick the smallest change to `CATALOG`, `META` and `workspace_connections` that
gives this, and say how in the plan.

## The file list

Aedrova keeps a small list of Google files the workspace may use: file id, app (docs,
slides, sheets), title, how it got there (`picked` or `created`), who added it (member or
Bud) and when. No content. This list is the single source of truth for "may a Bud touch
this file" and "does an edit need approval":

- `created`: made by a Bud through Aedrova. Edits are low risk.
- `picked`: chosen by a person in the Picker. Edits are consequential.

A file not on the list is refused, even if `drive.file` would allow it. A file that a Bud
created and a person later also picked stays `created`.

Removing a file from the list (from the connection's settings on the website) stops Buds
using it. It does not touch the file in Google.

## Google Picker page

A page on aedrova.com, opened from the desktop ("Add files from Google") and from the
Google connection card on the website. It loads Google's Picker with the connection's
token, filtered to Docs, Slides and Sheets, multi-select on. Picking a file grants
`drive.file` access to it and adds it to the file list as `picked`. The page then says what
was added and that the person can close it.

Who may open it (owner, December 14): the member who connected Google and workspace
admins. Everyone else sees "Ask {name} to add files from Google." Because the Picker runs
with the connector's token, an admin who opens it browses the connector's Drive. To keep
that narrow: the page hands the browser only a short-lived access token (about an hour),
never the refresh token; the page says whose Drive is shown ("Showing {name}'s Google
Drive"); and the file list records which member added each file.

### The Bud folder

Owner, December 14: Bud-made files go into one Drive folder, so teammates the folder is
shared with can open them. The member who connected picks the folder once in the Picker
(folders only, or "Create a folder named Aedrova"), right after connecting. Picking a folder
under `drive.file` lets Aedrova create files in it; no wider scope. Sharing the folder stays
in Google, done by the person. Until a folder is picked, create tools are blocked with "Pick
a folder for Bud files first." The card's file row shows the folder name. Changing the
folder later affects new files only.

Owner setup needed: a Google Cloud project for connectors (separate from sign-in and FCM),
OAuth client, consent screen, the Docs, Slides, Sheets, Drive and Picker APIs turned on, a
Picker API key restricted to aedrova.com, and the app id for the Picker. Exact steps go in
`docs/bud-connectors.md`.

## Tools

All run on the website server inside the Bud task loop, like Notion's. Writes follow the
Notion pattern: an idempotency key stored on the file (Drive `appProperties` on create; a
marker the tool can find for edits), `verify` after the write and `find` on resume, so a
crashed or retried call never writes twice.

| Tool | Effect | Risk |
| --- | --- | --- |
| `google_docs.list_files`, `google_slides.list_files`, `google_sheets.list_files` | read | low |
| `google_docs.read` (text with headings, by section) | read | low |
| `google_docs.create` (title, markdown body) | write | low |
| `google_docs.replace_section` (section heading, new markdown) | write | low on `created`, consequential on `picked` |
| `google_docs.append` (markdown) | write | low on `created`, consequential on `picked` |
| `google_slides.read` (slide titles and text) | read | low |
| `google_slides.create` (title, slides as title plus bullets) | write | low |
| `google_slides.update_slide` (slide number, title, bullets) | write | low on `created`, consequential on `picked` |
| `google_slides.add_slides` | write | low on `created`, consequential on `picked` |
| `google_sheets.read_range` | read | low |
| `google_sheets.create` (title, header row) | write | low |
| `google_sheets.append_rows`, `google_sheets.update_range` | write | low on `created`, consequential on `picked` |

The registry's `risk` is fixed per tool today. These tools need risk decided per call from
the file list. My call: add an optional `risk_for(input, workspace)` on `Tool` that the loop
uses in `_needs_approval` when present; the registry still validates that it can only
return `low` or `consequential`. The builder may choose another shape with the same
effect, as long as the decision is made on the server from the file list, never by the
model.

A Bud's profile set to "ask before every write" still asks for all writes, as today.

## Chat cards

### What the server sends

- Every Docs and Slides write step's result carries a `card` object, and every approval for
  one carries the same object as `card` next to today's text `preview` (older desktops keep
  showing the text):
  - `app`: `docs` or `slides`; `file_id`; `title`; `url` (Google's own link);
    `meta` (for example "3 pages", "6 slides", "Slides 3 and 5 changed").
  - `kind`: `new`, `edited` or `proposed` (waiting for approval).
  - For Docs `edited` and `proposed`: `excerpt`, a short run of the changed section as
    paragraphs with spans marked `same`, `added` or `removed`, plus the section heading.
  - For Slides `edited` and `proposed`: `slides` (count), `changed` (slide numbers), and
    for `proposed`, the changed slide's title and bullets with marks as above.
  - For `new` and Slides `edited`: no image in the payload. The desktop asks the server
    for preview images when it shows the card.
- Image endpoint: the desktop asks for a file's first-page image (Docs: Drive
  `thumbnailLink`) or a slide's image (Slides: `presentations.pages.getThumbnail`, which
  accepts `drive.file`). The server fetches it with the connection's token and streams it
  back. It never stores it. Only files on the list, only for members of the workspace.
  Google's links are short-lived, so the desktop asks again when it shows the card again.

### What the desktop draws

Follow mockup v3. One new card class (for example `GoogleFileCard`) used both in the task
view's steps and inside the approval card:

- Preview on top, file row below. File row: Google's official product icon for Docs,
  Slides or Sheets (unchanged, per Google's brand rules), title, meta line, one text action:
  "Open" (Docs, Sheets) or "Present" (new decks), which opens Google's link in the browser.
- New Doc: the first-page image on a flat grey well, fading out at the bottom.
- New deck: the title slide image, a strip of slide markers under it.
- Edited deck (a Bud's own): the first changed slide's image, tagged "Changed", with green
  dots on the strip for every changed slide. Choosing a strip marker shows that slide.
- Edited Doc and every `proposed` change: drawn paper, not an image, with Google's
  suggestion colors: added text green with an underline, removed text red with a strike.
- Approval for a picked file: heading "Edit “{title}”?", the line "You picked this doc, so
  {Bud} asks before changing it." (deck, sheet as fits), the drawn preview, the file row,
  then "Not now" and "Allow edit" in Aedrova's accent. After the decision it shrinks to one
  quiet line, as `ApprovalCard` does today.
- Sheets: the file row only, no preview.
- While an image loads, show the well at its final size with no spinner; if it fails, show
  the file row alone. No layout jump.
- Light and dark themes from `theme.py`. Screen-reader names and keyboard focus as the
  existing cards. Respect reduced motion.

### Approvals show the whole change (my call)

The anti-goal says an approval shows exactly what will change, so approvals carry the whole
change, not an excerpt. The drawn preview scrolls inside the card when the change is long.
A single change to a picked file is capped (builder sets the cap, in the order of 20,000
characters of text or 500 cells); a Bud that needs more splits it into several approvals.

Picked Sheets have no preview card, but their approval still shows the change: the range,
then each changed cell as old value and new value (appended rows show new values only).
The server reads the range before asking and reads it again after the yes; if it no longer
matches, it does not write and asks again, as for Docs.

## Errors and edge cases

- File no longer reachable (deleted, access removed in Google): the tool says so plainly
  and the file is marked unavailable in the list; the card shows the file row with
  "No longer available".
- A picked file changed in Google between the approval request and the yes: re-read the
  section before writing. If it no longer matches what the card showed, do not write; ask
  again with a fresh preview.
- Connection expired (7-day testing limit or 30 days): tools are listed as blocked with
  "Reconnect Google", as for other providers.
- Large docs: `read` returns sections on demand, with a size cap the builder sets.
- Reconnecting Google with a different Google account (my call): the file list stores the
  Google account each file was added under. Files from another account show as "Added
  under another Google account" and are refused, but stay on the list, so reconnecting the
  original account brings them back. Removing them is the person's choice in the
  connection's settings.

## Rollout

- Behind `AEDROVA_GOOGLE_DOCS` (off by default). Unlike other providers' write flags, it
  hides everything Google in this slice while off (my call): the gallery entries, the
  connect flow, the Picker page, the image endpoint and every tool. Production shows
  nothing Google until live acceptance passes.
- Live acceptance with a real Google test account on staging before the flag is turned on:
  create, edit own, pick, edit picked with approval, decline, expired connection.
- Privacy and subprocessor pages name Google as a tool provider for Docs, Slides and
  Sheets, with the "Updated" date bumped in the same website PR.

## Testing

- Server: controlled HTTP tests for every tool, including retry and unknown-outcome cases,
  risk per call from the file list, refusal of files not on the list, the image endpoint's
  access checks and no-storage behavior, the Picker page's list writes.
- Desktop: offscreen tests for `GoogleFileCard` in every `kind`, both themes, image load
  failure, approval shrink, and an older payload without `card`.

## Left to the builder

- The exact catalog and connection change for one Google connection behind three catalog
  entries.
- How Docs markdown maps to Docs API requests, and how sections are found.
- The edit marker for idempotency on Docs, Slides and Sheets edits.
- Image size and caching in memory on the desktop.
- Exact copy outside the strings above, following `.cursor/rules/product-writing.mdc`.
