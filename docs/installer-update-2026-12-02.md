# Installer update, December 2

The Mac installer is updated on the password-protected beta site. Windows still
serves the previous November 24 ZIP. The owner requested wrapping up while the
Windows fixes were being validated; the new Windows artifact was not published.

## Published Mac installer

- Object: `aedrova-beta/Aedrova.dmg`, 540,254,960 bytes.
- SHA-256: `92633cadcc6ef21e0b5de625429967a1ebff3e86c031eb3af5abebaa3a90d2fc`.
- Runtime source: `a1ac3dc89dac6250912560190820bffb8c3f2177`.
- Developer ID signing, app and DMG notarization, stapling, Gatekeeper and packaged
  account-screen smoke checks passed. The bundled config names staging Supabase
  project `scvmvqlzcqhwrrsiahpj` and the beta managed/connector service.
- R2 download-back checksum passed. The unlocked website Mac link delivered
  `Downloads/Aedrova-7.dmg`; its full checksum matched too.
- The published file is also saved in the desktop checkout's `dist/Aedrova.dmg`.

This Mac build predates the later queue-completion fixes on the release branch.
The subsequent Mac rebuild was not published. Its notarization wait was stopped
during wrap-up; an already submitted app can still finish processing at Apple.

## Windows state and fixes

The current live object is `Aedrova-windows.zip`, 351,144,575 bytes, SHA-256
`2def807115499e95f58d4017947d22e692c3ffa1ad7cb11ad52697cf2dfcf560`.
An intermediate update was withdrawn after Windows CI exposed a date-format
failure. The original object was restored and downloaded back for checksum
verification. Do not distribute the withdrawn intermediate build.

The release branch is `codex/agent-builds`, built from the clean `/tmp/wt-all`
checkout. The owner's original working directories were left intact. Committed
fixes include portable message/reset dates, configured staging settings for the
Windows packaging job, retained bottom-follow intent, bounded scroll correction,
and build-queue advancement from completion/review events. Queue wake-ups are
deferred with a QObject context so they cannot start another build from inside a
review callback or survive destruction of their owner. Test fixtures no longer
require POSIX shell launchers or an installed Codex binary for permission tables.

Validation boundaries:

- An earlier full local run passed 2,204 tests. A later full run plus its completion
  run covered 2,205 unique passing cases before the final queue changes.
- The final queue changes passed 112 focused local checks. The preceding related
  regression group passed 124 checks; portability checks passed 57, and native
  tool-detection fixture checks passed 8. Ruff and diff checks passed.
- A broad local run after the first queue changes terminated in Qt teardown with
  a segmentation fault. The cause was not conclusively established. Deferred
  callbacks passed the focused follow-up, but a full rerun is still required.
- Windows CI reproduced a completed build stuck as `running` with a second request
  still queued. The isolated queue tests passed; full-suite failures prompted the
  completion-event and timer fixes. A green full Windows run is not claimed.
- Several Windows package jobs passed their packaged startup/browser MCP/runtime
  checks, but these artifacts are not certification of real project builds.
- Latest in-flight verification at wrap-up:
  https://github.com/ayanshv/Aedrova/actions/runs/47040433349
  This run predates the final deferred-callback commit; rerun the workflow on the
  final release-branch HEAD before publishing a new Windows artifact.

Next: finish full regression validation on the final release HEAD, rebuild the
Windows artifact with the four staging settings, verify its packaged public config
and executable hash, ZIP the `Aedrova` folder, overwrite only the Windows R2 object,
download it back for SHA-256 comparison, and verify the unlocked website download.
The existing local R2 helper keeps credential values out of output.

Windows is unsigned: testers use **More info**, then **Run anyway** when SmartScreen
warns. Agent project build/edit support and running apps from the agent must not
be advertised as verified. A person on a real Windows PC still needs to perform
the nine checks in [the Windows checklist](windows-builds-2026-11-28.md), including
administrator consent, sandbox denials, cancellation and browser/editor actions.
The beta checklist retains open acceptance items; this update does not close them.

## Rollback and history cleanup

Both original R2 objects and checksum receipts are under
`work/installer-release-2026-12-02/rollback` in the original desktop checkout.
The same release directory holds publication receipts and CI evidence. Never
commit the credential file or private environment snapshots.

Desktop history no longer has reachable co-author trailers. Website cleanup was
prepared with identical file trees and rollback bundles, but GitHub rejected the
atomic push: protected `main` prohibits force pushes and requires a PR plus the
`verify` check. No website branch changed. Five historical website commits still
have trailers. Removing them requires a repository administrator to arrange an
approved one-time history rewrite at GitHub **Aedrova-website → Settings → Rules →
Rulesets**. This does not block the installer objects; no protection was disabled.

## Second update, December 2 (both installers from `1f22241`)

Both beta objects were replaced with builds from release commit `1f22241`, which adds the
Windows root-path fix for remembered rules and the CI-safe widget tests on top of `a7a65c8`.

- Mac: `aedrova-beta/Aedrova.dmg`, 540,250,340 bytes, SHA-256
  `b844d4c491279d2c983ab74b7dc63037ec97242c8de7280a62c33458f93b1148`. Developer ID signed,
  notarized and stapled; Gatekeeper accepts the app and the DMG; the bundled config names the
  staging project and included AI; the packaged smoke launch passed.
- Windows: `aedrova-beta/Aedrova-windows.zip`, 493,323,801 bytes, SHA-256
  `6d86962d645b614379fdb95f5a620f57e85385ada3eeece30d0903b7e0eb887b`, from CI run
  https://github.com/ayanshv/Aedrova/actions/runs/47054355688 (artifact `15694523451`).
  The packaged config names staging, the executable hash matches the build manifest and the
  packaged startup smoke passed.
- Both uploads were downloaded back from R2 and matched. The objects they replaced (Mac
  `92633cad…`, Windows `2def8071…`) are saved under
  `work/installer-release-2026-12-02b/rollback` in the original checkout.
- Local full suite on `1f22241`: 2,213 passed. Windows CI desktop checks had one failure,
  `test_commit_follows_the_agent_allowance[auto-True]` (the test repository stayed on `main`),
  and stopped there. The owner chose to publish anyway because Windows agent builds are already
  unverified. The website click-through on `/plans` still needs the owner, because it is behind
  the beta password.
- Staging received the three missing push migrations on December 2; all four new migrations
  are now present there.
