# Before the free, private beta

**This is the final gate before the beta launches.** Every ★ item must be Done before anyone
is invited (owner decision, November 23, 2026).

Scope: invited testers only, access behind a password or invite, no payments. Billing, tax,
refunds and Stripe live mode are out of scope. Written November 22, 2026. Status key: **Done**,
**Partial**, **Open**, **Owner** (only you can do it). Items marked ★ block the beta.

November 23 owner update: after the Mac VM test, track three remaining gates. Gate 9 covers
the OpenAI spending cap, Render alert and backups for the selected beta database. Gate 10
covers counsel review and deployment of the policies. Gate 12 covers the monitored feedback
address, invite message and known issues. The live Slack export test is waived for this beta.

November 24: the owner reported the private beta launched and the remaining setup completed.
The [live download](https://aedrova-beta-staging.onrender.com/download) presents the beta
password form to signed-out visitors, and the staging readiness endpoint passed. The gated
installer itself was not re-tested. The owner confirmed that contact@aedrova.com is monitored.

## 1. Getting people in

| Item | Status | Notes |
|---|---|---|
| ★ Decide the gate: a shared password on the download page, per-person invite codes, or an email allowlist in the database | Owner | Recommended: password on the download page plus an allowlist so a leaked link or password is not enough to sign in. |
| ★ Enforce the allowlist at sign-in | Partial | The database check, the desktop sign-in screen and `docs/beta-allowlist.md` exist. November 25: Aedrova Staging has the gate on with 9 emails listed. The migration was applied to the production project the same day. The 12 live testers were listed there and the production gate was turned on that day. The iPhone and Android apps now check right after sign-in and show "Not on the list yet" (built, not yet tried against a live unlisted account). Needs: try one listed and one unlisted account on each platform. |
| ★ A way to give a workspace AI capacity without Stripe | Partial | Done and verified on staging November 23: Pro-sized gift, $100 shared pool, Free workspace upgraded by the app; the same web summary used 3% of the five-hour window instead of 81%. Production still needs the same settings and deploy, and the gift should be checked once the invite gate exists. |
| Invite email and a one-page install guide | Partial | Draft below. Add the verified private download link and access instructions before sending. |
| Tester list with name, email, OS and version | Owner | A simple sheet is enough. |

## 2. A build testers can install

| Item | Status | Notes |
|---|---|---|
| ★ Mac: Developer ID signing, notarization, a clean-machine install test | Partial | November 23 staging DMG and app passed signature, stapling and Gatekeeper checks. The exact DMG also passed checksum and Gatekeeper in the cloned Mac VM. A separate installation reached the account screen with fresh app settings and showed both sign-in options. Complete the authenticated walkthrough and verify the gated website download before release. |
| ★ Packaging check with the new browser engine | Partial | The bundled Qt WebEngine helper passed deep signature validation. Launch the browser panel from the installed signed app in the VM to verify it runs. |
| Windows build | Partial | A preview installer exists. For a private beta an unsigned build with SmartScreen instructions is workable; say so in the guide, or limit the first cohort to Mac. |
| ★ One environment for the beta | Done | Owner selected Aedrova Staging in Supabase and aedrova-beta-staging in Render. |
| Update path | Partial | The app checks for updates but does not install them. Plan on "download the new build" and tell testers. |

## 3. The database and services

| Item | Status | Notes |
|---|---|---|
| ★ Apply every migration to the beta project, in order | Owner | Includes join codes, shared chat activity, chat safety, shared pins, Slack history and Slack channels. Run the embedded test script first (`scripts/test_database.py`). |
| ★ Backups you control | Partial | Supabase showed seven scheduled backups for Aedrova Staging, most recent November 23, 2026 at 08:15 UTC. An isolated restore and coverage of Storage files still need verification. Confirm the selected project before release. |
| ★ Render capacity and a spend limit | Partial | Staging has its own failure notification override and the workspace destination is Email. Render lists 512 MB RAM and 0.15 CPU on the current Free instance. |
| ★ AI spending cap at the provider | Owner confirmed | OpenAI showed an enforced $100 monthly limit and a $50 alert in Aedrova Beta. Owner reported the remaining setup complete. Live requests billed to that project were not checked after handoff. |
| Kill switches | Partial | The browser has `browser/enabled`. Make sure you can also switch off AI, web search and Slack import quickly. |
| Monitoring that reaches a person | Partial | Render emails exist. Send them somewhere you will see them. |

## 4. Safety and privacy

| Item | Status | Notes |
|---|---|---|
| ★ Beta terms and a privacy notice that match the product | Done | Owner confirmed counsel reviewed the browser additions. PR #81 merged after CI and the updated sections were verified at www.aedrova.com. The staging-domain copies still used the earlier text at the November 24 check. |
| ★ Test web content steering an agent | Partial | November 25: 110 attack-style checks (`tests/test_prompt_injection.py`) found and fixed six gaps in the browser rules; see `docs/prompt-injection-check-2026-11-25.md`. No live model run yet: this Mac's Codex login cannot use its configured model. Needs: a working model, then `scripts/live_injection_check.py`; the first cohort keeps the default Ask for approval (decided November 25). |
| Account deletion and data export | Partial | The privacy page promises both. A documented manual process is enough for a beta. |
| Confirm the browser, Slack import and web search defaults for testers | Owner | Decide what is on for the first cohort. |

## 5. Does it work for a stranger

| Item | Status | Notes |
|---|---|---|
| ★ Run the real flows once on a signed build | Partial | The November 23 VM installation signed in to a staging workspace and displayed the active AI allowance. Verify automatic Zen onboarding on the replacement installer, then workspace creation, mention to build, delivery review and apply, and a real pull request. |
| Real Slack export | Waived for beta | Owner waived this launch gate on November 23 because no real export is available. Live import remains unverified. |
| ★ Measured reply speed | Open | Added December 14 (owner decision). The reply-latency work (desktop PR 51, website PR 133) is live on aedrova.com; simulated before/after numbers are in `docs/agent-latency.md`, but no real provider timings exist yet. Needs: (1) OpenRouter funded; (2) staging serving the new code: a request with `task_kind` "context" is accepted, not refused with 422, and `AEDROVA_OPENROUTER_KEY` set on aedrova-beta-staging; (3) Aedrova quit, then `uv run python scripts/latency_bench.py --live --app-session --workspace <pilot workspace> --runs 10`, with the median and 95th-percentile time to first words recorded here for each scenario; (4) an installer that includes PR 51, so testers get the faster app. |
| ★ Agent run through the browser | Open | Needs a working model account (the Codex login hit its usage limit today). |
| Two accounts | Open | Second-account isolation for chat, Slack archive and files. |
| Meetings | Partial | The meeting health check returned 503 earlier. Either fix it or turn meetings off for the first cohort. |
| First-run permission prompts on a clean Mac | Open | Microphone, camera and screen, and the setup step that explains them. |

## Connectors

Added December 14, 2026. The owner made these three items launch gates.

| Item | Status | Notes |
|---|---|---|
| ★ GitHub writes work on staging | Open | The owner granted the GitHub App Pull requests and Contents read and write and Checks read on December 14. Needs: turn the GitHub write switch on in staging only, connect a test repository, and have a Bud open a pull request and then merge it. Production stays off until this passes. |
| ★ Connector work lands on the beta branch | Open | Desktop PR #50 targets `main`, but the beta build comes from `codex/engineering-staging`. Needs: merge the connector branch into engineering-staging, resolve conflicts, fix the two failing tests there (model panel corner radius and the app event filter) and run the full suite. |
| ★ Linear and Supabase checked against live accounts | Owner | Both stay off (`AEDROVA_LINEAR_MCP`, `AEDROVA_SUPABASE_MCP`) because their pinned server settings come from public docs. Needs: the owner signs in to both, the settings are confirmed against the live servers, both are turned on in staging, and Supabase is reconnected afterwards. |
| ★ Google Docs, Slides and Sheets checked live | Owner | Google stays off (`AEDROVA_GOOGLE_DOCS_ENABLED`) until this passes. Needs, on staging with the flag on: connect Google; pick the Bud folder; Product Bud creates a doc and a deck and the cards show real previews; pick an existing doc; the Bud edits it and the approval shows the whole change; decline once, then approve; edit the doc in Google between the card and the yes, and the Bud asks again; append to a sheet with approval, including past the last row of a small sheet; a plain member who opens the Picker is refused; the Picker opened while signed out shows the sign-in page; disconnect, reconnect with another Google account, and the old files are refused. Also confirm live: a new Drive deck starts with one empty slide; the Drive marker update does not move the Docs or Slides revision; Sheets developer metadata works with the `drive.file` scope; a sheet write keeps cell formats and leading quotes; the Picker page loads under its content security policy (style and `gstatic` hosts). Record the results here. Only then turn the flag on in production. |
| ★ Decide how a section replacement treats formatting | Owner | Decide before the flag goes on in production. Replacing a doc section or updating a slide writes its text again, so links, colors and comments on lines the card marks unchanged are lost. Options: change only the lines that changed, or say on the card that the section's formatting is replaced. |

## 6. Support and learning

| Item | Status | Notes |
|---|---|---|
| ★ A feedback and bug channel | Done | Owner confirmed contact@aedrova.com is monitored. The desktop support action links to this address. Ask for version and OS and keep private message content out of reports. |
| Crash and error reports | Open | Optional for a dozen testers if you can ask them to send the log. |
| A short list of known issues | Partial | Draft below. Confirm against the final beta installer before sending. |

### Draft Mac beta invitation

**Subject:** Your Aedrova Mac beta invitation

Hi [first name],

We’d like you to try Aedrova with your team. Download the [Mac beta](https://aedrova-beta-staging.onrender.com/download)
and follow the access instructions in this invite. Open the DMG, drag Aedrova to
Applications, then open Aedrova and click **Get started**. You can create a workspace or
join your team with a workspace code.

This is a free private beta. If something gets in your way, email contact@aedrova.com.
Tell us what you tried, what happened, and your Aedrova and macOS versions. Leave out
private messages and files.

**Known issues**

- To update Aedrova, download the new installer from the same private link.
- Slack import has yet to be verified with a live export. Keep the original archive and retain access to Slack while trying it.

## Not needed for this beta

Stripe live mode, tax, refunds, dunning, plan upgrade and cancellation flows, a public download
page, SOC 2, a third-party penetration test, a status page, load testing at scale, Windows
code-signing certificates (optional), localization beyond English and Hindi, an iPhone or
Android app, trademark filing, and incorporation (decide this before any paid launch, not
before an invited beta).

## Suggested order

1. Choose the gate and the environment, and write the beta plan grant.
2. Apply migrations, set backups and the provider spending cap.
3. Signed Mac build with the browser engine, and a clean-machine run.
4. A pull request and an agent browser run.
5. Terms, privacy and the install guide, then invite five people first.
