# Connector Expansion — Waves 0 and 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lay the foundation for ~75 startup tools (workspace-wide connections, a hosted-MCP connector kind proven on Linear, browser connectors, role-aware catalog), retire Instagram and TikTok, and deepen GitHub (pull requests) and Supabase (hosted MCP).

**Architecture:** Every connector still produces `Tool` entries in the backend registry (`aedrova_site/bud_tools/registry.py`), so approvals, the activity log, write flags and the Bud loop keep their shape. Connections move from per-Bud to per-workspace. A new `bud_tools/mcp/` package adds a small synchronous MCP client with OAuth 2.1 + PKCE + dynamic client registration and per-vendor allowlist mappings with pinned schema hashes. Browser connectors reuse the slice-4 `browser` function.

**Tech Stack:** Backend Python 3.12, FastAPI, SQLAlchemy, httpx, pytest (`/Users/ayanshvarma/Documents/Aedrova_site`). Desktop Python 3.12, PySide6, pytest (`/Users/ayanshvarma/Documents/Aedrova`).

**Spec:** `docs/superpowers/specs/2026-12-10-connector-expansion-design.md` (desktop repo). Read it first.

## Global Constraints

- Tokens are decrypted only in `BudConnections.access`; never logged, never sent to the model, never stored outside the encrypted `secret` column.
- Consequential = merge, delete, close/archive others' work, send or publish externally, move or charge money, change permissions/members, deploy to production, bulk changes. When unsure, consequential.
- Every new write tool is behind a `WRITE_FLAGS` entry, default off.
- An MCP vendor tool is offered only if it is in that vendor's mapping and its live input-schema hash equals the pinned hash.
- MCP and provider results are untrusted evidence; size-capped like native reads (`RESULT_LIMIT`-style cap, 12,000 chars).
- Connections belong to the workspace. Any member may connect; the member who connected or a workspace owner/admin may disconnect. A Bud may switch a workspace tool off for itself.
- Account-wide access is acceptable for MCP connections; Supabase stays pinned to one project.
- Paid APIs use the customer's own key (API-key connection kind). Aedrova never pays for those calls.
- Instagram and TikTok are removed everywhere; their grants are deleted with their tokens.
- Commits: no Claude co-author or attribution lines (owner rule).
- Desktop tests run offscreen: prefix with `QT_QPA_PLATFORM=offscreen`.
- Product copy follows `.cursor/rules/product-writing.mdc`.
- Do not turn on any write flag or the Bud worker; those are owner steps after live acceptance.

## Review Focus

1. **Two members connect the same tool and resource** — the second connect updates the single workspace connection (no duplicate, no orphaned token). Test in Task 2.
2. **A Bud whose role does not fit a tool** (Finance Bud and GitHub) — the tool is absent from its toolset with reason "not for this Bud", not "not connected". Test in Task 3.
3. **Vendor adds, renames or changes an MCP tool between connect and run** — the changed tool is blocked with reason "changed by <vendor>, under review" and an activity entry; unchanged tools keep working. Test in Task 7.
4. **MCP token expires mid-task** — one refresh is attempted under the row lock; failure blocks with "Needs authorization", never a retry loop. Test in Task 6.
5. **Merge of a pull request that was already merged or closed by a person** — `find` reports the merge so a resumed step settles instead of failing or re-merging; a closed-unmerged PR returns a plain refusal. Test in Task 10.

---

## Backend (repo `/Users/ayanshvarma/Documents/Aedrova_site`, branch `codex/connector-wave-0` from `origin/main`)

Test command for every backend task: `uv run pytest <test file> -q`. Before each commit also run `uv run pytest tests/test_bud_tool_registry.py tests/test_bud_connections.py tests/test_bud_oauth.py -q`.

### Task 1: Retire Instagram and TikTok (backend)

**Files:**
- Modify: `aedrova_site/bud_providers.py` (CATALOG, patterns, ReadProvider adapters), `aedrova_site/bud_oauth.py` (PROVIDERS, actor checks), `aedrova_site/bud_account_oauth.py`, `aedrova_site/bud_tools/scopes.py` (REQUESTED), `aedrova_site/bud_tools/review.py`, `aedrova_site/bud_connections.py` (access refresh actor check, startup cleanup), `aedrova_site/config.py`, `aedrova_site/connection_confirmation.py`, `aedrova_site/connector_service.py`, `aedrova_site/social/providers.py`, `aedrova_site/social/service.py`, templates `base.html`, `home.html`
- Delete: `aedrova_site/static/tools/instagram.svg`, `aedrova_site/static/tools/tiktok.svg`
- Test: `tests/test_bud_retired_providers.py`; update tests that reference either provider

**Interfaces:**
- Produces: `RETIRED = frozenset({"instagram", "tiktok"})` in `bud_providers.py`; `BudConnections.__init__` deletes rows whose provider is in `RETIRED` (and from `workspace_connections` once Task 2 lands).

- [ ] **Step 1: Write failing tests**
  - `test_catalog_has_no_retired_providers`: `assert not RETIRED & set(CATALOG)` and `not RETIRED & set(PROVIDERS)`.
  - `test_startup_deletes_retired_grants`: insert a `bud_connections` row with provider `"tiktok"`, construct `BudConnections(dots)`, assert the row count for `tiktok` is 0.
  - `test_connect_retired_provider_denied`: `connect(..., provider="instagram", ...)` raises `Denied`.
- [ ] **Step 2: Run, expect FAIL** (`RETIRED` undefined).
- [ ] **Step 3: Remove both providers from every listed file; add `RETIRED` and the startup `DELETE FROM bud_connections WHERE provider IN ('instagram','tiktok')`.** `grep -rn "instagram\|tiktok" aedrova_site` must then return only the `RETIRED` line and the cleanup statement.
- [ ] **Step 4: Run the full backend suite** `uv run pytest -q`; fix or delete tests that only existed for these providers.
- [ ] **Step 5: Commit** `git commit -m "Retire the Instagram and TikTok connectors and delete their grants"`

### Task 2: Workspace connections store and migration

**Files:**
- Create: `aedrova_site/workspace_connections.py`
- Modify: `aedrova_site/bud_connections.py` (use the new store for rows/connect/disconnect/listing), `aedrova_site/bud_oauth.py:474-476`, `aedrova_site/social/service.py:119-147,308,406`
- Test: `tests/test_workspace_connections.py`; update `tests/test_bud_connections.py`

**Interfaces:**
- Produces:
  - Table `workspace_connections(id TEXT PK, workspace TEXT, provider TEXT, resource TEXT, connected_by TEXT, kind TEXT, secret TEXT, expires BIGINT, synced BIGINT DEFAULT 0, status TEXT DEFAULT 'Connected', scopes TEXT DEFAULT '', UNIQUE(workspace, provider, resource))`. `kind` ∈ `{"oauth","api_key","token","mcp","browser"}`; `browser` rows have `secret=''`.
  - Table `bud_tool_off(workspace TEXT, dot TEXT, provider TEXT, PRIMARY KEY(workspace, dot, provider))`.
  - `WorkspaceConnections(store)` with `rows(workspace, *, prune=True) -> list[dict]`, `upsert(workspace, provider, resource, user, kind, secret, expires, scopes) -> str` (id), `remove(workspace, connection_id, user, *, is_admin: bool) -> None`, `set_off(workspace, dot_id, provider, off: bool) -> None`, `off(workspace, dot_id) -> set[str]`, `migrate_from_bud_connections(db) -> int`.
  - Row dicts keep the keys existing code reads (`id, provider, resource, secret, expires, status, scopes`) plus `workspace, connected_by, kind`. No `dot_version`.
  - Error copy: `"Only the person who connected this tool or a workspace admin can disconnect it."`

- [ ] **Step 1: Write failing tests**
  - `test_upsert_same_resource_twice_keeps_one_row` (Review Focus 1): two users upsert `("github","acme/app")`; `len(rows(ws)) == 1`, `connected_by` is the second user, secret is the second secret.
  - `test_remove_by_connector_or_admin_only`: third member without admin → `Denied` with the copy above; admin succeeds.
  - `test_migration_collapses_per_bud_grants`: two `bud_connections` rows for the same workspace/provider/resource on different Buds → one workspace row holding the newer secret (highest `expires`); migration is idempotent (second run returns 0).
  - `test_tool_off_per_bud`: `set_off(ws, dot, "notion", True)`; `off(ws, dot) == {"notion"}`; other Bud unaffected.
- [ ] **Step 2: Run, expect FAIL** (module missing).
- [ ] **Step 3: Implement `workspace_connections.py`.** Create tables under the existing advisory-lock pattern (`pg_advisory_xact_lock`, new key `73114013`). Migration runs once at startup inside that lock; it reads `bud_connections` and inserts with `ON CONFLICT DO NOTHING` ordered by `expires DESC`. Leave `bud_connections` in place (rollback safety); nothing reads it afterwards except the migration.
- [ ] **Step 4: Switch `BudConnections`** `rows`, `connect`, `listing`, `disconnect`, `access`, `execute` and the two other callers to the new store. `connect` drops the `dot_version` and 12-per-Bud limits; new limit: 100 connections per workspace (`"This workspace has reached 100 connected tools."`). `access` updates `workspace_connections`.
- [ ] **Step 5: Run** `uv run pytest tests/test_workspace_connections.py tests/test_bud_connections.py tests/test_bud_oauth.py -q` → PASS.
- [ ] **Step 6: Commit** `git commit -m "Share each connection across the workspace and migrate per-Bud grants"`

### Task 3: Role-aware catalog and registry

**Files:**
- Modify: `aedrova_site/bud_providers.py` (add metadata), `aedrova_site/bud_tools/registry.py` (`_state`, `toolset`), `aedrova_site/bud_connections.py:464-481` (catalog endpoint)
- Test: `tests/test_bud_tool_registry.py`, `tests/test_bud_catalog.py`

**Interfaces:**
- Consumes: `WorkspaceConnections.rows`, `.off` (Task 2).
- Produces:
  - `META: dict[str, Meta]` in `bud_providers.py`, `@dataclass(frozen=True) class Meta: kind: str; roles: dict[str, bool]; home: str = ""; domains: tuple[str, ...] = ()` — `roles` maps role key (`builder, designer, marketing, finance, research, product`) to recommended?; every CATALOG key has a META entry (assert at import).
  - `fits(provider: str, role: str) -> bool`.
  - Catalog endpoint adds `"kind"`, `"roles"`, `"home"` to each provider.
  - `toolset(connections, dot, user, ...)` reads workspace rows; blocked reasons add `"not for this Bud"` (role mismatch, fix `"Use a Bud whose role works with <Name>"`) and `"switched off for this Bud"`. Fix copy changes from "in this Bud's apps" to `"Reconnect <Name> in workspace apps"`.
- Role keys come from the Bud's stored role prefix; port desktop `role_for` logic into `aedrova_site/bud_roles.py: role_for(text: str) -> str` (same aliases and keyword fallbacks as `src/aedrova/dots/roles.py:52-70`).
- Initial `roles` per existing provider: github {builder: True, product: False}; supabase {builder: True, product: False}; vercel {builder: True}; figma {designer: True, product: False}; notion {designer: True, research: True, product: True, marketing: False, finance: False, builder: False}; stripe {finance: True, product: False}; buffer {marketing: True}; search {research: True, marketing: False, product: False}.

- [ ] **Step 1: Write failing tests**
  - `test_tool_blocked_when_role_does_not_fit` (Review Focus 2): Finance Bud, workspace GitHub connection → every `github.*` tool in `blocked` with reason `"not for this Bud"`.
  - `test_tool_shared_by_two_fitting_buds`: one Notion connection, Designer and Product Buds both get `notion.create_page` available.
  - `test_switched_off_tool_blocked`.
  - `test_every_catalog_provider_has_meta`.
  - `test_catalog_endpoint_includes_kind_and_roles`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** META, `fits`, `bud_roles.role_for`, registry changes (`_state` no longer checks `dot_version`).
- [ ] **Step 4: Run** registry, catalog and loop tests (`tests/test_bud_tool_registry.py tests/test_bud_catalog.py tests/test_bud_loop*.py`) → PASS.
- [ ] **Step 5: Commit** `git commit -m "Offer each workspace tool to the Buds whose role fits it"`

### Task 4: Workspace connection API, OAuth binding and API-key kind

**Files:**
- Modify: `aedrova_site/bud_connections.py` (`install` routes), `aedrova_site/bud_oauth.py` (state binds to workspace; Bud optional), `aedrova_site/connection_confirmation.py` (copy)
- Test: `tests/test_bud_connections.py`, `tests/test_bud_oauth.py`

**Interfaces:**
- Produces routes (existing per-Bud routes stay as thin wrappers for one release so older desktops keep working):
  - `GET /api/workspaces/{workspace}/connections` → `{"items": [...listing...]}`; each item adds `connected_by_me: bool`, `can_disconnect: bool`.
  - `POST /api/workspaces/{workspace}/connections` (body as `ConnectionBody` minus `dot`).
  - `DELETE /api/workspaces/{workspace}/connections/{id}`.
  - `PUT /api/workspaces/{workspace}/buds/{dot}/tools/{provider}` body `{"off": bool}`.
  - OAuth start accepts `{"workspace", "provider", "dot"?}`; `dot` only decides where the desktop returns afterwards.
  - API-key kind: providers with `META[p].kind == "api_key"` reject OAuth and store `{"kind":"api_key","key":...}`; `access` returns the key. Verification uses the provider's first read, as `connect` does today.
- Consent copy: `"Connect <Name> to this workspace. Buds that work with <Name> can use it."`

- [ ] **Step 1: Write failing tests** for each route (member connects; non-connector non-admin delete → 403 with Task 2 copy; off switch; old per-Bud routes still list the same items) and `test_api_key_provider_rejects_oauth` using a test-only provider registered in META with kind `api_key`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/test_bud_connections.py tests/test_bud_oauth.py tests/test_bud_account_oauth.py -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Add workspace connection routes, workspace OAuth and API-key connections"`

### Task 5: MCP client (transport and protocol)

**Files:**
- Create: `aedrova_site/bud_tools/mcp/__init__.py`, `aedrova_site/bud_tools/mcp/client.py`
- Test: `tests/test_mcp_client.py` (httpx.MockTransport)

**Interfaces:**
- Produces: `class McpClient: __init__(self, endpoint: str, token: str, client: httpx.Client)`, `list_tools() -> list[dict]` (follows `nextCursor`, max 5 pages), `call(name: str, arguments: dict) -> dict` (returns `{"content": [...], "structured": dict|None, "is_error": bool}`), `class McpError(Denied)`.
- Behavior: Streamable HTTP; `initialize` once per client (protocol version `"2025-06-18"`, client name `"Aedrova"`), store `Mcp-Session-Id` header if returned; accept `application/json` or `text/event-stream` responses (parse the JSON-RPC response with the matching id from the SSE stream); 401 → `McpError("Needs authorization")`; JSON-RPC error → `McpError` with the vendor message truncated to 300 chars; response body cap 512 KiB; no redirects (inherits `Toolset.client()`).
- Builder's call recorded: in-house sync client instead of the async `mcp` SDK, because the registry and loop are synchronous.

- [ ] **Step 1: Write failing tests:** JSON response; SSE response with a notification before the result; session id echoed on the second request; pagination; 401; JSON-RPC error; oversize body.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/test_mcp_client.py -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Add a small synchronous MCP client"`

### Task 6: MCP OAuth (discovery, dynamic registration, PKCE, refresh)

**Files:**
- Create: `aedrova_site/bud_tools/mcp/auth.py`
- Modify: `aedrova_site/bud_oauth.py` (providers whose META kind is `mcp` take endpoints from discovery), `aedrova_site/bud_connections.py` (`access` refresh for `mcp` rows)
- Test: `tests/test_mcp_auth.py`

**Interfaces:**
- Produces: `discover(endpoint: str, client) -> AuthServer` (`authorize`, `token`, `register` URLs from `/.well-known/oauth-protected-resource` then `/.well-known/oauth-authorization-server`); `registered_client(provider: str, server: AuthServer, redirect_uri: str) -> tuple[str, str|None]` cached in table `mcp_clients(provider TEXT, issuer TEXT, redirect_uri TEXT, client_id TEXT, client_secret TEXT, PRIMARY KEY(provider, issuer, redirect_uri))` (secret encrypted); falls back to config `AEDROVA_<P>_CLIENT_ID/SECRET` when the server has no `registration_endpoint`; PKCE S256 for every MCP authorization.
- Stored secret envelope: `{"kind":"mcp","access","refresh","token_expires","issuer"}`.

- [ ] **Step 1: Write failing tests:** discovery happy path; no registration endpoint and no configured client → `Denied("<Name> needs an app registration before it can connect.")`; registration cached (second authorize makes no register call); PKCE verifier sent on exchange; expired token refreshed once under the row lock, failed refresh → `Denied("Needs authorization")` and no second attempt (Review Focus 4).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/test_mcp_auth.py tests/test_bud_oauth.py -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Connect hosted MCP servers with OAuth discovery, dynamic registration and PKCE"`

### Task 7: MCP mappings, schema pinning and drift

**Files:**
- Create: `aedrova_site/bud_tools/mcp/mapping.py`
- Modify: `aedrova_site/bud_tools/registry.py` (drift-blocked entries), `aedrova_site/bud_tools/__init__.py`
- Test: `tests/test_mcp_mapping.py`

**Interfaces:**
- Consumes: `McpClient` (Task 5), `Tool`, `register`, `WRITE_FLAGS`.
- Produces:
  - `@dataclass(frozen=True) class McpTool: vendor: str; name: str; title: str; description: str; effect: str; risk: str; schema_hash: str; drop_args: tuple[str, ...] = ()`.
  - `register_vendor(provider: str, endpoint: str | Callable[[dict], str], tools: list[McpTool]) -> None` — registers one registry `Tool` per entry (`name = provider + "." + McpTool.name`, `find=None`, `verify` = `not result["is_error"]`), with `schema` taken from the live vendor definition at toolset time.
  - `schema_hash(input_schema: dict) -> str` = sha256 of `json.dumps(schema, sort_keys=True, separators=(",", ":"))`, first 16 hex chars.
  - `pin(provider, client) -> dict[str, str]` helper for maintainers (used in Task 8 step 1).
  - Live tool lists cached per connection id for 600 s.
  - Drift: a mapped tool missing from the live list or with a different hash → `blocked` entry reason `"changed by <Name>, under review"`, fix `"Aedrova will update this tool"`, and one activity record per task (`"tool_drift"`, details `{tool, expected, actual}`). Unmapped vendor tools never appear anywhere.
- MCP writes have `find=None`, so the loop's existing rule finishes an interrupted write as not confirmed and never repeats it (`loop.py:2137`).

- [ ] **Step 1: Write failing tests** (Review Focus 3): unmapped vendor tool not offered; hash mismatch blocks only that tool; removed tool blocks; write tool hidden while flag off; result capped at 12,000 chars and returned as untrusted; `is_error` result → not verified.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/test_mcp_mapping.py tests/test_bud_tool_registry.py -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Offer only reviewed MCP tools and block any the vendor changes"`

### Task 8: Linear over MCP (proves the foundation)

**Files:**
- Create: `aedrova_site/bud_tools/mcp/linear.py`, `tests/fixtures/mcp/linear_tools.json`, `aedrova_site/static/tools/linear.svg`
- Modify: `bud_providers.py` (CATALOG + META: kind `mcp`, roles {product: True, builder: True}), `bud_tools/registry.py` (`WRITE_FLAGS["linear"] = "linear_bud_writes"`), `config.py` (`AEDROVA_LINEAR_BUD_WRITES`, default false), `bud_tools/__init__.py`
- Test: `tests/test_mcp_linear.py`

**Interfaces:**
- Endpoint `https://mcp.linear.app/mcp`.
- Mapping (names are Aedrova's; vendor names confirmed in step 1): reads `list_teams`, `list_projects`, `list_issues`, `get_issue`, `list_comments`, `list_issue_statuses`; low-risk writes `create_issue`, `update_issue`, `create_comment`. Anything that deletes or archives is left unmapped.

- [ ] **Step 1: Capture the live tool list.** Sign in to a test Linear workspace through a local run of Task 6, call `pin("linear", client)`, save the vendor tool definitions to `tests/fixtures/mcp/linear_tools.json`. If no test Linear account is available, stop and report: this is an owner action (see "Owner actions" below).
- [ ] **Step 2: Write failing tests** replaying the fixture through MockTransport: every mapped name resolves; `update_issue` blocked while `linear_bud_writes` false; a Product Bud and a Builder Bud both see `linear.list_issues`; a Finance Bud does not.
- [ ] **Step 3: Run, expect FAIL.**
- [ ] **Step 4: Implement the mapping and catalog entry; record the pinned hashes from step 1.**
- [ ] **Step 5: Run** `uv run pytest tests/test_mcp_linear.py -q` → PASS, then `uv run pytest -q`.
- [ ] **Step 6: Commit** `git commit -m "Bring Linear back through its hosted MCP server"`

### Task 9: Browser connectors

**Files:**
- Modify: `aedrova_site/bud_providers.py` (CATALOG + META kind `browser`), `aedrova_site/bud_tasks/loop.py` (browser guidance near `loop.py:199`), `aedrova_site/bud_connections.py` (connect a `browser` row with no secret)
- Create: `aedrova_site/static/tools/<key>.svg` for each entry (use plain lettermarks if no licensed logo; note in `static/tools/LICENSE.md`)
- Test: `tests/test_browser_connectors.py`

**Interfaces:**
- Entries (key: home URL; roles):
  `adobe_cc`: https://creativecloud.adobe.com (designer); `sketch`: https://www.sketch.com (designer); `loom`: https://www.loom.com (designer, product); `linkedin`: https://www.linkedin.com (marketing, research); `hootsuite`: https://hootsuite.com (marketing); `gusto`: https://app.gusto.com (finance); `jirav`: https://app.jirav.com (finance); `google_scholar`: https://scholar.google.com (research); `pitchbook`: https://my.pitchbook.com (research); `statista`: https://www.statista.com (research); `g2`: https://www.g2.com (research, marketing); `similarweb`: https://pro.similarweb.com (research, marketing); `exploding_topics`: https://explodingtopics.com (research, marketing); `usertesting`: https://app.usertesting.com (product). All `recommended: True` for listed roles. `domains` = the home host plus its registrable parent.
- Loop: when a Bud has enabled browser connectors that fit its role, append to the browser function description: `"Tools this team uses in the browser: <Name> (<home>), ..."` (max 20). Nothing else changes: approvals, device channel and "Open Aedrova on your computer to use the browser." stay as they are.

- [ ] **Step 1: Write failing tests:** connecting `linkedin` stores `kind="browser"`, empty secret, no provider call; Marketer Bud's browser description lists LinkedIn; Finance Bud's does not; a browser connector never appears in `Toolset.functions()`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/test_browser_connectors.py tests/test_bud_loop*.py -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Add browser connectors for tools without a public API"`

### Task 10: GitHub pull requests (Wave 1)

**Files:**
- Modify: `aedrova_site/bud_tools/github.py`, `aedrova_site/bud_tools/scopes.py` (no change to synthetic scope; document permissions), `aedrova_site/bud_providers.py` (CATALOG tools text)
- Create: `tests/test_bud_tools_github.py`

**Interfaces:**
- New tools (all under existing `github_bud_writes` flag for writes):
  - `github.list_pull_requests` read; input `{state: enum[open, closed, all], max 30}`.
  - `github.read_pull_request` read; `{number}` → title, state, author, base/head, mergeable state, checks summary, changed files (name, additions, deletions; first 100), body (first 4,000 chars).
  - `github.open_pull_request` write low; `{title ≤256, head ≤255, base ≤255, body ≤20,000, draft: bool}`; body ends with the existing `<!-- aedrova:<key> -->` marker; `find` scans newest 50 PRs for the marker.
  - `github.comment_pull_request` write low; reuse the issue-comment implementation (PRs are issues).
  - `github.request_review` write low; `{number, reviewers: ≤10 logins}`; idempotent.
  - `github.merge_pull_request` write **consequential**; `{number, method: enum[merge, squash, rebase]}`; `find` returns the result when the PR is already merged (Review Focus 5); a closed-unmerged PR → `Denied("This pull request is closed without merging.")`; merge conflicts → `Denied("GitHub cannot merge this pull request: <reason>.")`.

- [ ] **Step 1: Write failing tests** for each tool with MockTransport, including the marker `find`, the already-merged `find`, closed-unmerged refusal, and `merge_pull_request.risk == "consequential"`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/test_bud_tools_github.py -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Let Buds read, open, review and merge pull requests"`

### Task 11: Supabase over MCP (Wave 1)

**Files:**
- Create: `aedrova_site/bud_tools/mcp/supabase.py`, `tests/fixtures/mcp/supabase_tools.json`
- Modify: `bud_providers.py` (META kind `mcp`), `bud_oauth.py` (Supabase moves to MCP auth), `bud_tools/registry.py` (`WRITE_FLAGS["supabase"] = "supabase_bud_writes"`), `config.py`
- Test: `tests/test_mcp_supabase.py`

**Interfaces:**
- Endpoint built per connection: `https://mcp.supabase.com/mcp?project_ref=<resource>` (resource is the existing 20-letter project ref; picker unchanged).
- Mapping: reads `list_tables`, `list_extensions`, `list_migrations`, `get_logs`, `get_advisors`, `list_edge_functions`, `search_docs`; consequential write `apply_migration`. `execute_sql`, `deploy_edge_function`, branch and project-management tools stay unmapped.
- Existing Supabase grants are OAuth tokens for the management API, not MCP tokens: mark them `status='Needs authorization'` during startup so people reconnect once.

- [ ] **Step 1: Capture the live tool list** as in Task 8 (owner test project; stop and report if unavailable).
- [ ] **Step 2: Write failing tests:** endpoint carries `project_ref`; `execute_sql` never offered; `apply_migration` is consequential and hidden while the flag is off; old grants show "Needs authorization".
- [ ] **Step 3: Run, expect FAIL.**
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run** `uv run pytest tests/test_mcp_supabase.py -q`, then `uv run pytest -q` → PASS.
- [ ] **Step 6: Commit** `git commit -m "Move Supabase to its hosted MCP server, pinned to one project"`

---

## Desktop (repo `/Users/ayanshvarma/Documents/Aedrova`, branch `codex/connector-wave-0` from `main`)

Test command: `QT_QPA_PLATFORM=offscreen uv run pytest <file> -q`.

### Task 12: Retire Instagram and TikTok (desktop)

**Files:**
- Modify: `src/aedrova/dots/roles.py` (ROLES, NAMES, SOURCE_SCOPE), `src/aedrova/desktop/connector_icons.py`, `src/aedrova/desktop/bud_connectors.py`, `src/aedrova/desktop/bud_intro_copy.py`, any other hits of `grep -rn "instagram\|tiktok" src`
- Delete: `src/aedrova/desktop/assets/connectors/instagram.svg`, `tiktok.svg`
- Test: `tests/test_bud_connectors.py`, `tests/test_connectors.py`

- [ ] **Step 1: Write failing test** `test_no_retired_providers_in_roles`: neither key in `NAMES`, `SOURCE_SCOPE` or any `recommendation_set(role)`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Remove both everywhere.**
- [ ] **Step 4: Run** `QT_QPA_PLATFORM=offscreen uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Remove the Instagram and TikTok connectors"`

### Task 13: Workspace connections in the gallery

**Files:**
- Modify: `src/aedrova/dots/roles.py` (role sets come from the server catalog `roles`; keep local fallback for offline), `src/aedrova/desktop/bud_connectors.py` (gallery groups, workspace routes, per-Bud off switch), `src/aedrova/connectors/service.py` client calls, `src/aedrova/desktop/connector_icons.py` + `assets/connectors/linear.svg` and browser-tool icons from Task 9
- Test: `tests/test_bud_connectors.py`, `tests/test_bud_oauth.py`

**Interfaces:**
- Consumes: Task 3 catalog fields `kind`, `roles`, `home`; Task 4 routes.
- Gallery for a Bud: section "Recommended for <Role>" (roles[role] true), "Also works with <Role>" (fits, not recommended), "Uses your browser" (kind `browser`). Each card shows "Connected for the workspace" when a workspace connection exists, with a switch "Use with this Bud" (off switch). Account → Connectors lists workspace connections with Disconnect shown only when `can_disconnect`.
- Copy: consent line from Task 4; browser card: `"Your Bud uses <Name> in your browser while Aedrova is open. You sign in yourself."`

- [ ] **Step 1: Invoke `impeccable` and `emil-design-eng`; read the project's PRODUCT.md and DESIGN.md.**
- [ ] **Step 2: Write failing tests:** grouping by role from a fake catalog; workspace connection shows on two Buds; off switch calls the PUT route; Disconnect hidden when `can_disconnect` is false; old servers without `roles` fall back to local sets.
- [ ] **Step 3: Run, expect FAIL.**
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run** `QT_QPA_PLATFORM=offscreen uv run pytest tests/test_bud_connectors.py tests/test_bud_oauth.py tests/test_bud_setup.py -q` → PASS; save light/dark offscreen captures of the gallery to `outputs/connector-wave-0/`.
- [ ] **Step 6: Commit** `git commit -m "Show workspace connections grouped by what each Bud does"`

### Task 14: Documentation and owner steps

**Files:**
- Modify: `docs/bud-connectors.md` (Linear restored, Instagram/TikTok retired, workspace connections, MCP connectors, browser connectors, provider matrix, owner actions)

- [ ] **Step 1: Update the doc**, replacing the "Linear is intentionally removed" line and the Instagram/TikTok matrix rows; add the owner actions below verbatim.
- [ ] **Step 2: Commit** `git commit -m "Document workspace connections, MCP and browser connectors"`

---

## Owner actions this plan creates (none are needed before building)

1. **Linear test workspace** (Task 8 step 1): a Linear workspace the builder can sign in to for capturing tools. Free plan is enough. Blocks Task 8 only.
2. **Supabase test project** (Task 11 step 1): a non-production project. Blocks Task 11 only.
3. **GitHub App permissions** (before enabling GitHub writes): GitHub → Settings → Developer settings → GitHub Apps → Aedrova → Permissions: Pull requests Read & write, Contents Read & write. Existing installs must accept the new permissions.
4. **Reconnect Supabase** once after deploy (old grants show "Needs authorization").
5. **Flags** `AEDROVA_LINEAR_BUD_WRITES`, `AEDROVA_SUPABASE_BUD_WRITES` stay off until live acceptance; set in `render.yaml`, not the dashboard.
6. Live acceptance of Linear, Supabase and GitHub PR tools joins the existing release gate (real model, real apps, real worker).
