# Build verification and model rollout

## What the desktop checks

The build controller requires changed files and a successful test or build command. The
latest result for every recognized check must apply to the current file fingerprint.
Version probes, test collection, inspecting files and known zero-test output do not count.
A run can still have unmet product requirements after its checks pass. Review the changes
and the agent's explanation of what it tested.

The main agent can make up to four additional repair attempts within the run window.
Repeated evidence without progress stops the loop. The local history stores check kinds,
exit codes and fingerprints. It does not save command contents in the repair history.
Builds distinguishes an available saved session from a fresh attempt. A cancelled run
starts fresh. Changed permissions, a missing session or a different checked-out branch
can prevent recovery.

A failed, incomplete, stale or missing check keeps automatic Git delivery off.
Authorized users can still review the files and explicitly approve a Git action.
The same hold applies to unresolved specialist assignments. The agent should read each
result with bud_task and call it again with a reconciliation explaining the decision.
Use revision_of to request a related revision from the same Bud. Assignment status
survives a supported session resume. The agent's explanation is a review claim.

Workspace search can refresh permitted evidence during a build. A changed source scope
requires a fresh build. Explicitly isolated runs remain isolated. Large project files are
searched for relevant excerpts within a 256 KiB file limit.

## Server and desktop acceptance

The local backend changes are in the website-model-choice-live and included-ai-staging
Aedrova_site checkouts. No release, database migration or change to server secrets is
part of this work.

1. Before deploying, review the model policy and outage tables with the existing
   scripts/check_postgres_schema.py checks. Keep current plan limits, approval gates
   and provider restrictions in place.
2. In the staging Render service, verify existing OpenRouter funding and the approved
   catalog. Keep the server key in Render's secret settings. Check that the paid
   catalog returns catalog_version 1. Check Free with Auto and test a manual paid
   selection against the actual model reported by the provider.
3. Qualify optional capabilities per approved model in an isolated staging workspace
   using AEDROVA_OPENROUTER_EXTENSIONS in the service environment. Its value is a JSON
   object mapping router IDs to arrays of the strings screenshots and encrypted_reasoning.
   The default is an empty object. Only test models with advertised support. Remove any
   feature that fails its test. Do not enable untested combinations in production.
4. For screenshots, use a non-sensitive test app and allow Screen Recording for Aedrova
   in macOS System Settings under Privacy & Security if prompted. Confirm the agent can
   identify a planted visual defect, correct it and inspect the new screenshot. Confirm
   remote image URLs and unsupported routes remain denied.
5. For reasoning continuity, check a multi-turn tool task against the same approved
   route, including the response items returned to the next turn. Check usage, fallback
   visibility, a manually pinned model outage and cancellation.
6. Exercise a meeting decision and two simultaneous specialist tasks with distinct
   test accounts. Test revocation, a revision, recovery after restart and a failing
   build on a disposable repository. Confirm that unresolved work remains local.
7. Validate the packaged desktop on supported platforms before release. Follow the
   existing Apple signing and authentication checklist separately.

Local test doubles confirm wire behavior and local state transitions. They do not
measure model quality, provider availability, live deployment state or Apple signing.
