# Connector expansion — design

Date: December 10, 2026. Status: draft for owner approval.

## Intent

Startups run on a few dozen well-known tools. Aedrova's Buds should work inside
those tools the way a teammate would: read the team's real data, answer questions
from it, and carry out real tasks there (open and merge a pull request, update a
deal, draft an invoice, file a ticket). Each tool brings its own set of actions,
and a tool is available to every Bud it suits rather than to one Bud only.

The owner's directory lists about 75 tools across six Buds (Builder, Designer,
Marketer, Finance, Researcher, Product) and a recommended first set.

## Goals

- Every supported tool has its own named actions, read and write, specific to
  that platform (for example `github.merge_pull_request`, `hubspot.update_deal`),
  not a generic "call the API" tool.
- Buds answer questions from live data in the connected account.
- Low-risk actions (comment, draft, label) run directly. Consequential actions
  (merge, send, publish, pay, delete, deploy to production, change permissions)
  wait for approval from the assigner or a workspace owner/admin, through the
  existing autonomous-Buds approval flow.
- A connection belongs to the workspace, not to one Bud. Connect a tool once and
  every Bud whose role fits can use it. The gallery shows each role's
  recommended tools first.
- Tools without a usable public API are still reachable: the Bud uses them
  through the desktop browser.

## Non-goals

- A unified-API aggregator (Composio, Merge, Nango or similar).
- New publishing paths that bypass provider review (Meta, TikTok, LinkedIn).
- Background browser use. Browser tools work only while the desktop app is open,
  as slice 4 already decided.
- Building the remaining ~55 tools in one release. This is delivered in waves.

## Retired connectors

Instagram and TikTok are dropped (owner, December 10). Social posting already goes
through Buffer. Wave 0 removes both from the gallery, role sets, scope text, icons,
OAuth providers and read adapters. Existing grants (for example the Orbit Bud's
TikTok grant) stop being offered to Buds and are deleted with their encrypted
tokens; the provider-side authorization is left for the account holder to revoke.
Builder's call: deletion rather than hiding, so no unused tokens stay stored.

## Anti-goals (failure even if it technically works)

- Customer tokens held by a third party, or decrypted anywhere other than the
  connections service at call time.
- A Bud taking a consequential action without a person's approval.
- A vendor-added or vendor-changed tool reaching a Bud without being reviewed.
- A tool shown as "connected" in the gallery that has no working actions.
- A retried task writing twice (two PRs, two invoices, two emails).

## Constraints from the current system

- Backend `aedrova_site/bud_tools/registry.py` defines `Tool` (name, provider,
  schema, effect read/write, risk low/consequential, scopes, run, verify, find,
  review). All Bud actions must go through it; approvals, activity log and
  resume logic depend on it.
- Write access is switched per provider by `WRITE_FLAGS` / `AEDROVA_<P>_BUD_WRITES`.
  All are off today; the Bud worker is suspended.
- `aedrova_site/bud_providers.py` `CATALOG` and `bud_oauth.py` `PROVIDERS` hold
  provider descriptors and OAuth endpoints. Desktop `src/aedrova/dots/roles.py`
  holds role sets, names and scope text; `src/aedrova/desktop/assets/connectors/`
  holds icons.
- 2026-12-08 release gate: no desktop release until the live end-to-end Bud
  scenarios pass with a real model, real connected apps and the real worker.
  Every new provider joins that gate.
- Each provider needs owner setup: a developer app or, for hosted MCP servers
  with dynamic client registration, at least a reviewed consent screen. Several
  providers require app review or certification before more than a few accounts
  can connect (HubSpot marketplace, Intuit production keys, Xero certification
  above 25 connections, Google OAuth verification, Meta/LinkedIn partner review).
- Some APIs are paid (Crunchbase, Semrush, Ahrefs, Similarweb, Perplexity).
- `docs/bud-connectors.md` records Linear as "intentionally removed". The owner
  brought Linear back on December 10; that note is to be updated.
- Today each grant belongs to one Bud: `bud_connections` is unique on
  (dot, user_id, provider, resource) and grants are checked against `dot_version`.

## Approaches considered

**A. Hand-built tools for every provider.** One module per provider in
`bud_tools/`, as GitHub, Notion and Stripe have today. Full control over every
action, its risk and retry safety; matches today's security model. Slowest:
roughly 300–600 lines plus tests per provider and a developer app each.

**B. Vendor-hosted MCP servers behind Aedrova's approval layer.** One generic MCP
client; per vendor, a short curated mapping that chooses which vendor tools are
allowed and marks each read/write and low/consequential. Several times faster and
often needs no app registration (dynamic client registration). The vendor controls
tool shapes, so changes can break actions, and retry safety is weaker.

**C. Aggregator.** Covers hundreds of apps at once, but a third party holds
customer tokens and charges per customer. Rejected: breaks the token anti-goal.

**Chosen by the owner (December 10): a mix.** B wherever a vendor runs a solid
official hosted MCP server; A where none exists or where the action is too
consequential to trust a vendor's shape (GitHub merge, Stripe money actions,
accounting writes); the desktop browser for tools with no usable public API.

## Design

### Three kinds of connector, one tool registry

Every connector produces `Tool` entries in the existing registry, so approvals,
activity, scopes, flags and the Bud loop do not change shape.

1. **Native** — hand-built module in `bud_tools/<provider>.py`, as today.
2. **Hosted MCP** — `bud_tools/mcp/` adds:
   - a client for Streamable HTTP (and legacy SSE where a vendor still needs it),
     OAuth 2.1 with PKCE, dynamic client registration when the server offers it,
     otherwise an owner-registered client;
   - tokens stored and refreshed exactly like native grants (encrypted, decrypted
     only in `connections.access`);
   - one mapping file per vendor (`bud_tools/mcp/<provider>.py`) listing allowed
     vendor tools, each with an Aedrova name, effect, risk, title and a pinned
     hash of the vendor's input schema.
   At connect time and before each run the client lists the vendor's tools. A
   tool that is unmapped, or whose schema hash changed, is not offered and is
   reported in the activity log for review. Results are size-capped and treated
   as untrusted evidence, like native reads.
3. **Browser** — a catalog entry (name, icon, home URL, allowed domains, roles)
   for no-API tools. The Bud uses the slice-4 desktop browser: only while the app
   is open, asking before opening any new site and, in "ask before every change",
   before every click/type. No credentials are stored by Aedrova; the user signs
   in to the site themselves.

### Workspace connections (owner decision, December 10)

One connection per workspace, shared by every Bud whose role fits.

- Schema: connections move from per-Bud to per-workspace (workspace, provider,
  resource, connected_by). A Bud's access is decided by its role and the tool's
  roles, not by a per-Bud grant. Existing per-Bud grants migrate to workspace
  connections; two Buds holding the same provider and resource collapse into one.
- `registry` grant lookup and the `dot_version` check change accordingly; the
  approval flow, activity log and write flags do not.
- Consent wording changes from "connect to this Bud" to "connect to this
  workspace — Buds that work with <tool> can use it".
- Builder's calls: any workspace member can connect a tool; the member who
  connected it or a workspace owner/admin can disconnect it. A Bud's settings can
  still switch a workspace tool off for that Bud.

### Access breadth (owner decision, December 10)

Account-wide access is acceptable. A hosted MCP connection covers whatever the
signed-in account can reach; no per-call project pinning is required. Native
connectors keep their current resource choice for now. Supabase remains limited
to one project because its server supports it and its SQL tools are dangerous.

### Paid APIs (owner decision, December 10)

Customers bring their own key for paid APIs (Perplexity, Crunchbase, later
Semrush, Ahrefs, Similarweb). This adds an API-key connection kind: entered in a
masked field, verified with one cheap read, stored encrypted like OAuth tokens,
never shown again. Aedrova does not pay for these calls.

### Browser tools in Bud tasks

Browser tools run through the existing slice-4 `browser` function, which already
hands each step to the assigner's open desktop app through the device channel,
with approvals, the activity log and the never-repeat rule for unconfirmed steps.
A browser connector is a workspace connection with no secret; enabling one adds
the tool's name, home URL and allowed domains to the Bud's browser guidance. If the
desktop app is closed, the existing "Open Aedrova on your computer to use the
browser" result applies. Builder's call (December 10): reuse the browser function
rather than registering one `Tool` per browser site, since it already carries
every guarantee this section asks for.

### Vendor changes

When a vendor's tool definition changes, the tool stays blocked until its
mapping is reviewed, the pinned hash updated, and the change shipped. There is no
in-app override; this keeps unreviewed vendor changes away from Buds, at the cost
of a tool being unavailable until the next release.

### Risk and retry rules

- Consequential: merge, delete, close or archive others' work, send or publish
  externally, move or charge money, change permissions or members, deploy to
  production, bulk changes. Everything else that writes is low risk. When unsure,
  consequential.
- Native writes keep the existing marker/`find` resume pattern.
- MCP writes: resumable only when the vendor result returns an ID that a mapped
  read can check. Otherwise, if a run is interrupted after the call was sent, the
  task stops with "outcome unknown — check <tool>" for a person instead of retrying.
  The Bud loop already does this for any write tool without `find`: an open step
  is finished as not confirmed and never repeated.

### Catalog and roles

`roles.py` changes from a fixed core/additional pair per role to: each provider
lists the roles it serves and whether it is recommended for that role. The gallery
shows a role's recommended tools first, then everything else that fits, then
browser-only tools in their own group. Display names, icons and one-line scope
text are added for every provider.

### Tool routes (to verify per provider before building)

Route is the planned kind. "Verify" means the endpoint, sign-in method and tool
list must be confirmed from the vendor's own docs as the provider's first task.

| Bud | Tool | Route | Notes |
| --- | --- | --- | --- |
| Builder | GitHub | Native | Add PR read/open/review-comment/merge; GitHub's hosted MCP has no DCR |
| Builder | GitLab | Native (verify MCP) | |
| Builder | Supabase | MCP | mcp.supabase.com; restrict to one project; SQL execution consequential or excluded |
| Builder | Vercel | MCP (keep native deployments) | mcp.vercel.com |
| Builder | Sentry | MCP | verify current endpoint (was /sse) |
| Builder | Cloudflare | MCP (verify) | |
| Builder | Postman, Railway, AWS, Google Cloud, Docker | Verify; later waves | |
| Builder | Cursor, VS Code, Claude Code, Codex | Covered by Aedrova build agents | Not connectors |
| Designer | Figma / FigJam | Native (existing) | Figma MCP is design-context focused; verify |
| Designer | Canva | MCP | mcp.canva.com |
| Designer | Webflow | MCP | verify current endpoint |
| Designer | Framer | Verify API; else browser | |
| Designer | Miro, Penpot, Maze | Verify; native or browser | |
| Designer | Adobe CC, Sketch, Loom | Browser | |
| Designer | Notion | Native (existing) | |
| Marketer | HubSpot | MCP (verify auth) | |
| Marketer | Apollo | Native (verify MCP) | |
| Marketer | Clay | Verify; likely browser | |
| Marketer | LinkedIn | Browser | API is partner-only |
| Marketer | Mailchimp, Brevo, Customer.io, Typeform | Native (verify MCP) | Mailchimp's MCP searches docs only |
| Marketer | Buffer | Native (existing) | Hootsuite: browser |
| Marketer | Semrush, Ahrefs | Verify; paid API | |
| Marketer | Google Ads, Meta Ads, Google Analytics | Native | Provider review gates |
| Finance | Stripe | Native (existing) | Money writes stay native |
| Finance | QuickBooks, Xero | Native | Official open-source MCP servers exist as reference; writes consequential |
| Finance | Ramp | MCP | verify |
| Finance | Mercury | MCP | read-only |
| Finance | Brex, Bill.com, Expensify, Puzzle | Verify | |
| Finance | Gusto, Jirav | Browser | Gusto API is partner-gated |
| Finance | Excel, Google Sheets | Native (Microsoft Graph, Google) | |
| Researcher | Perplexity | Native (API key) | Paid per call |
| Researcher | Crunchbase | Native (API key) | Paid plan |
| Researcher | ChatGPT, Claude | Not connectors | Buds already have a model |
| Researcher | Google Scholar, PitchBook, Statista, G2, Similarweb, Exploding Topics | Browser | |
| Researcher | Reddit | Native (read) | |
| Researcher | Google Drive, Notion | Native | |
| Researcher | Feedly | Verify | |
| Product | Linear | MCP | mcp.linear.app/mcp, OAuth 2.1 + DCR |
| Product | Jira | MCP (Atlassian) | verify current endpoint |
| Product | PostHog | Verify MCP; else native | |
| Product | Amplitude, Mixpanel | MCP | mcp.amplitude.com, mcp.mixpanel.com |
| Product | Intercom | MCP | |
| Product | Zendesk | Native (MCP is early access) | |
| Product | Productboard, LaunchDarkly, Pendo, Canny, Dovetail | Verify | |
| Product | UserTesting | Browser | |

### Google Workspace and Google tools (owner, December 10)

All Google tools are in scope, each offered to the Buds it suits. Examples from the
owner: the Marketer Bud uses Gmail to check mail and scout leads; the Product Bud
uses Docs and Slides to write product docs and decks.

| Google tool | Recommended for | Example actions | Scope class |
| --- | --- | --- | --- |
| Gmail | Marketer (also Finance, Researcher) | search/read threads, draft, send (consequential) | Restricted: CASA assessment |
| Calendar | All Buds | read schedule, create/move events (invites to others consequential) | Sensitive |
| Docs | Product (also Researcher, Marketer) | read, create, edit documents | Per-file scope where possible |
| Slides | Product (also Marketer) | read, create decks | Per-file scope where possible |
| Drive | Researcher, Designer, Product | search, read, organize files | Restricted if broad; prefer per-file |
| Sheets | Finance (also Product, Marketer) | read ranges, append/update rows | Sensitive |
| Meet | Product (all Buds) | create meeting links, read transcripts | Sensitive |
| Search Console | Marketer | site search performance | Sensitive |
| Analytics, Ads | Marketer | reports; ad changes consequential | Sensitive; Ads needs a developer token |
| Cloud | Builder | see Builder row above | Verify |

Route: native, one Google connection per workspace with incremental scopes (each
app asks for its own scopes the first time a Bud needs it). Google tools are built
in Wave 2 with their own short plan. Owner gates: Google OAuth app verification for
sensitive scopes, and a yearly CASA security assessment for Gmail and broad Drive
access before public use (testing works with up to 100 test users before that).

### Waves

- **Wave 0 — foundation.** MCP client, OAuth/DCR, schema pinning and drift
  handling, per-vendor mapping format, browser catalog entries, role catalog
  rework, gallery groups, Instagram/TikTok removal, workspace connections and
  their migration, API-key connection kind. Proven with Linear (simplest DCR
  server).
- **Wave 1 — deepen what exists.** GitHub pull requests (list, read diff
  summary, open, comment, request review, merge as consequential); Supabase via
  MCP with a strict allowlist.
- **Wave 2 — the owner's recommended set, new providers:** Canva, Framer,
  HubSpot, Apollo, Clay, LinkedIn (browser), QuickBooks, Xero, Perplexity,
  Crunchbase, Linear, PostHog, Jira.
- **Wave 3+ — the rest, grouped by Bud,** in an order the owner sets.

Each provider ships behind its own write flag, off by default, and joins the live
acceptance gate before its flag is turned on in production.

### Per-provider definition of done

Verified route and endpoint; mapping or module with every tool classified;
scope text and icon; controlled HTTP tests (native) or recorded-session tests
(MCP) including drift and unknown-outcome cases; owner setup steps written into
`docs/bud-connectors.md`; live acceptance recorded before its flag is enabled.

### Planning scope

The first implementation plan covers Waves 0 and 1 in full. Each Wave 2 provider
gets its own short plan when its owner setup (developer app, provider review,
paid key) is ready, since those gate live acceptance.

## Left to the builder

- Exact MCP client library (or a small in-house client) and transport details.
- Per-tool risk calls inside the rules above, listed in each mapping for review.
- Recorded-session test harness for MCP.
- Gallery layout details, within the existing design system.
