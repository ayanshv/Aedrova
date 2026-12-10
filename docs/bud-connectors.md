# Bud connectors: current implementation and acceptance

Updated December 10, 2026 for the connector expansion (waves 0 and 1). The
October 10 notes below are kept as history; where they differ, the December
sections win. Linear is back, now over its hosted MCP server. Instagram and
TikTok are retired: their grants are deleted with their tokens. Buffer can post
to those networks only once its writes are turned on.

## Workspace connections (December 10)

A connection belongs to the workspace, not to one person or one Bud. Each tool
is connected once per workspace and resource, and every Bud whose role fits that
tool can use it. Each Bud's Connectors page has a **Use with this Bud** switch to
turn a workspace tool off for that Bud only.

Any workspace owner, admin or member can connect a tool. Guests can't manage
workspace tools. Only the person who connected a tool, or a workspace owner or
admin, can disconnect it. A workspace holds up to 100 connected tools.

Existing per-person connections become workspace connections on deploy. The
move runs once and only when the database can confirm membership and Bud
versions; otherwise it waits for the next start and logs "Workspace connection
migration deferred".

### Connection kinds

| Kind | How it connects | What Aedrova stores |
| --- | --- | --- |
| native | Account sign-in (OAuth) or a scoped token; Aedrova calls the provider's API | Encrypted token |
| mcp | Account sign-in to the vendor's hosted MCP server (Linear, Supabase) | Encrypted token |
| api_key | The customer's own key for a paid API, so Aedrova never pays for those calls (no tool uses this yet) | Encrypted key |
| browser | Opened in the person's own browser inside Aedrova's desktop app | Nothing: no password or token |

MCP tools run behind Aedrova's own approval layer. Aedrova offers only the
vendor tools it has reviewed, each pinned by a hash of its input schema. If the
vendor changes a tool, it is blocked and shows the vendor's name in "changed by
Linear, under review" (or Supabase) until it is reviewed and re-pinned. Tools that delete or archive are not
offered. Vendor results are untrusted evidence, capped at 12,000 characters like
native reads.

Browser tools have no public API. There are 14 of them, and a Bud uses them
through the desktop app's browser while Aedrova is open. Aedrova stores no keys
for them.

### Linear (MCP)

Linear stays off until `AEDROVA_LINEAR_MCP` is on. Until then the gallery shows
"Linear is being set up. It will be available soon." and its tools are blocked.
Linear connects to the whole Linear workspace the member signs in to. Reads:
teams, projects, issues, one issue, comments and issue statuses. Writes, offered
only while `AEDROVA_LINEAR_BUD_WRITES` is on: create an issue, add a comment
(never edit one) and update an issue. Updating an issue is consequential and
needs approval, because it can mark work done, canceled or a duplicate.

### Supabase (MCP)

Supabase stays off until `AEDROVA_SUPABASE_MCP` is on, shown the same way as
Linear. Existing Supabase connections lose their old native read on deploy.
Once `AEDROVA_SUPABASE_MCP` is on, they show "Needs authorization" until a member
reconnects. Supabase now runs over its hosted MCP server, pinned to one project picked after
sign-in. While `AEDROVA_SUPABASE_BUD_WRITES` is off, the connection is opened
read-only, so Supabase itself refuses writes. Reads: tables, extensions,
migrations, logs, advisors, Edge Functions and the Supabase docs. The only write
is applying a named migration, which is consequential and needs approval.
Running SQL, deploying Edge Functions, branches and project management are not
offered. The earlier native "Project health" read is no longer available.

### GitHub pull requests

Buds can list and read pull requests, open one, comment on one, request
reviewers and merge. Writes need `AEDROVA_GITHUB_BUD_WRITES`. Merging is
consequential and needs approval. A merge goes through only for the head commit
the Bud read and the person approved: if the pull request moved since then,
Aedrova refuses it, and GitHub refuses one that moves at the last moment. A pull
request already merged is reported as merged, never merged twice.

### Provider matrix

Roles in **bold** are where the tool is recommended; the others can use it.
Roles not listed can't use the tool. Write flags stay off until live acceptance.

| Provider | Kind | Roles | Write flag |
| --- | --- | --- | --- |
| Buffer | native | **marketing**, product | `AEDROVA_BUFFER_BUD_WRITES` |
| GitHub | native | **builder**, product | `AEDROVA_GITHUB_BUD_WRITES` |
| Supabase | mcp | **builder**, product | `AEDROVA_SUPABASE_BUD_WRITES` |
| Figma | native | **designer**, product, marketing, builder | `AEDROVA_FIGMA_BUD_WRITES` |
| Notion | native | **designer**, **research**, **product**, builder, marketing, finance | `AEDROVA_NOTION_BUD_WRITES` |
| Stripe | native | **finance**, product, marketing | `AEDROVA_STRIPE_BUD_WRITES` |
| Web search | native | **research**, builder, designer, marketing, finance, product | None (read only) |
| Vercel | native | **builder**, product | `AEDROVA_VERCEL_BUD_WRITES` |
| Linear | mcp | **product**, **builder** | `AEDROVA_LINEAR_BUD_WRITES` |
| Adobe Creative Cloud | browser | **designer** | None |
| Sketch | browser | **designer** | None |
| Loom | browser | **designer**, **product** | None |
| LinkedIn | browser | **marketing**, **research** | None |
| Hootsuite | browser | **marketing** | None |
| Gusto | browser | **finance** | None |
| Jirav | browser | **finance** | None |
| Google Scholar | browser | **research** | None |
| PitchBook | browser | **research** | None |
| Statista | browser | **research** | None |
| G2 | browser | **research**, **marketing** | None |
| Similarweb | browser | **research**, **marketing** | None |
| Exploding Topics | browser | **research**, **marketing** | None |
| UserTesting | browser | **product** | None |

### Owner actions for the connector expansion

None of these were needed to build it. They gate turning it on.

1. **Re-pin Linear and Supabase tools from a live connection** before turning either on. Linear and Supabase stay off (`AEDROVA_LINEAR_MCP` / `AEDROVA_SUPABASE_MCP` set to `false`) until their tools are re-pinned from a live connection. The pinned tool lists were built from public docs, so their tools would likely show "changed by Linear, under review" (or Supabase) until re-pinned. Use a free Linear workspace and a non-production Supabase project.
2. **GitHub App permissions** (before enabling GitHub writes): GitHub → Settings → Developer settings → GitHub Apps → Aedrova → Permissions: Pull requests Read & write, Contents Read & write (needed for merge; confirm in GitHub's docs), Checks Read (for the checks summary). Existing installs must accept the new permissions.
3. **Database grant, before deploy.** In the Supabase dashboard, open the staging project → SQL Editor, run the line below, then repeat on the production project:

   ```sql
   GRANT EXECUTE ON FUNCTION public.bud_task_authority(uuid,uuid,uuid) TO aedrova_website;
   ```

   Good result: the query succeeds, and after the next deploy the website's startup log on Render no longer shows "Workspace connection migration deferred". Until this is done, per-person connections are not moved to the workspace.
4. **Reconnect Supabase** once `AEDROVA_SUPABASE_MCP` is on: existing Supabase connections lose their old read on deploy and show "Needs authorization" from then on. Existing per-person connections become workspace-shared on deploy.
5. **Flags** `AEDROVA_LINEAR_MCP`, `AEDROVA_SUPABASE_MCP`, `AEDROVA_LINEAR_BUD_WRITES` and `AEDROVA_SUPABASE_BUD_WRITES` stay `false` until live acceptance; set them in `render.yaml`, not the Render dashboard.
6. **Optional cleanup on Render:** delete the old Instagram/TikTok env vars and `AEDROVA_SUPABASE_BUD_CLIENT_ID` / `AEDROVA_SUPABASE_BUD_CLIENT_SECRET`, which are no longer used.
7. Live acceptance of Linear, Supabase and GitHub PR tools joins the existing release gate (real model, real apps, real worker).

## October 10 notes (history)

The owner confirmed the existing connector SQL migration succeeded; no new SQL
was required for that validation pass.

### What works in the implementation

The native, role-filtered gallery is available in Bud setup and Account → Connectors.
Configured providers use browser OAuth as the primary path. Paste a resource URL
where supported; the app extracts the repository, file, page or project reference.
Advanced scoped tokens remain
available; these are not an invitation to paste a secret into chat.

The isolated HTTPS service is https://aedrova-connectors.onrender.com. Public
website checkout remains in waitlist mode. AI access and meetings are separate
from this connector-only service. Its free Render instance may sleep.

Credentials are encrypted in the private service database. Each grant belongs to
one user, workspace, Bud version and resource. Reads are bounded and rechecked
before returning evidence. Disconnect and expiry withhold access; disconnect
removes Aedrova's grant, not necessarily the provider's token. Provider data is
untrusted evidence and does not grant permission to execute instructions.

Direct Bud mentions use that Bud's name, sprite and authorized tools. A leading
Bud mention or explicit Bud token also takes precedence if its name matches the
main agent's nickname. Mentioning a Bud inside a request addressed to the main
agent does not change the recipient. Builds keep the existing project permissions
and review flow. Every model run still needs configured workspace AI access.

New onboarding requires a configured Bud with a verified connection before its
completion flag is persisted. Canceling returns to setup. Drafts may still be
saved outside required onboarding without pretending they are connected.

### Provider acceptance matrix

“Previously live” below records earlier observed provider reads; it does not mean
refresh, revocation and every new account have passed live acceptance.

| Provider | Implemented access | Live acceptance / remaining gate |
| --- | --- | --- |
| GitHub | App OAuth; repository metadata, commits, issues/PRs, deployments | Previously live read passed. Fresh grant, refresh and disconnect acceptance remain. |
| Supabase | Now MCP; see above. The native name, region and health read is gone | Previously live read passed for Pebble on the old native path. MCP acceptance pending. |
| Figma | OAuth; file name and bounded page/frame labels | Previously live read passed for Pebble. No renders or design edits. |
| Notion | OAuth; selected page title and up to 20 immediate blocks | Previously live read passed on a dedicated empty validation page. Live refresh pending. |
| Stripe | Restricted key; available/pending account balance | Owner key and live acceptance pending. Balance is not revenue or profit. |
| Web search | Brave API key; up to 5 result snippets | Owner key and live acceptance pending. Search may incur provider usage. No linked-page fetching. |
| Vercel | Scoped token; project metadata and up to 10 deployments | Owner token and live acceptance pending. No environment variables or writes. |

All adapters have controlled HTTP tests. These tests do not replace live provider
consent, production app review or independent-account acceptance.

### October 10 validation evidence

Both full suites passed: 701 desktop tests and 391 website/service tests before
this pass's additional regression cases. Focused tests additionally exercise
same-name Bud routing, explicit mention tokens, required verified-tool onboarding,
changed Bud settings, disconnected/expired grants and account isolation.

Live UI: existing Google sign-in returned to the desktop, workspace navigation
worked, and the hosted Bud setup loaded successfully. A fresh Google account and
its new provider grant have not been tested. Existing grants must be located in
the owning account/workspace before claiming a new live source-backed Bud answer.
Real grants were not to be reset or disconnected solely to simulate a test.

### Owner actions and release gates

For the next live acceptance, the owner was to open Aedrova with the Google account
that owned the existing Pebble/Orbit Buds, select their workspace, then open
Account → Connectors. This identified the existing authorized resources without
creating broader access. Any fresh provider consent was a separate explicit
approval step.

For Finance, the plan was a restricted Stripe **test** key (Stripe Dashboard →
Developers → API keys) with Account and Balance read access only, entered in
Aedrova's masked Stripe connector field with the matching account ID and never
sent in chat. Brave and Vercel needed their scoped keys. These blocked those
providers' live acceptance, not that code test pass. No purchase or production
Stripe checkout was needed for read-only connector testing.

Marketing image/video generation remains planned after connector acceptance.
Publishing will require separate scopes and approval. M14, always-on hosting,
Apple signing/notarization and public DMG/Windows release remain deferred.

### Sign-in-first connector experience (October 10)

Supported account connections no longer ask customers for IDs or credentials
before sign-in. GitHub, Supabase and Notion show named choices after OAuth.
Figma uses browser sign-in followed
by a file link because its current file-content permission does not list all files.
Token entry remains an explicitly opened advanced option, never the default.
A disconnected Bud draft uses pending metadata until authorization; this does
not grant access. Only verified resource reads create a connected grant.

Picker discovery reads names and IDs only from the consented account. Choices
are bounded: first 100 Supabase projects / Notion pages, or repositories from
first 10 GitHub installations (100 each). Figma verifies its selected file.
Intermediate tokens stay encrypted on the connector service for the existing
10-minute authorization window and are removed when selection completes/fails.
No new OAuth scopes, SQL migration, developer app or customer-entered code is
required for this improvement. No provider publishing/review gates are bypassed.

The owner step at the time was to quit the desktop preview (⌘Q), reopen
`/Users/ayanshvarma/Documents/Aedrova/dist/Aedrova.app`, open a Bud's Connectors,
choose the service and click Connect account, authorizing only intended
resources. Fresh live consent and selected-resource reads remained acceptance
checks; local HTTP tests did not substitute for those. Stripe, Vercel and Search
still need their outstanding provider support/setup before they can offer the
same account-login experience. M14 and public Beta remain deferred.
