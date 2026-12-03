# Beta installer update, 2026-12-03

Product code: `16b575e` on `codex/agent-builds`. It contains the engineering agent upgrade
(`docs/engineering-agent.md`) and the fix that stopped a request's checklist from opening a
second AI run (`ad06fb8`). That second run took the workspace's only slot and refused the
request itself. Later commits up to `4c57a3b` change tests only.

## Windows: published

- Built by GitHub Actions run 47191577498 from `16b575e`. Windows desktop checks passed in
  that run and in run 47201274615 (`4c57a3b`).
- The packaged app opened and saved its screenshot, with the staging settings bundled.
- `Aedrova-windows.zip` SHA-256 `433df017e09e63d9b4d7ae3af73465a177c2f8c98d2d7844b6f8f560a7942a25`,
  493,400,692 bytes. It was downloaded back from R2 and matched.

## Mac: built, waiting for notarization

- Packaged and signed from `16b575e`.
- The packaged launch smoke test passed, and the browser, run and workspace tool servers all
  answer.
- Notarization could not start because the Mac was locked: the `Aedrova-Notary` profile is
  readable only while the Mac is unlocked. A script in
  `work/installer-release-2026-12-03b/finish_mac.sh` waits for that. It then notarizes,
  staples, checks Gatekeeper and publishes the DMG and manifest. It verifies each upload by
  downloading it back.
- Until then the live DMG is the December 3 morning build (`5d552c50`).

## CI notes

- macOS desktop checks were unstable on GitHub's runners in this release.
- `test_agent_scroll.py` was fixed to scroll again while rows arrive.
- `isolated_browser_checks::test_reading_marks_page_text_untrusted_and_numbers_the_controls`
  failed twice on CI, but passes locally. Neither the browser code nor that test changed. It
  needs its own look: the page title or text is missing when it is read on the runner.

## Rollback

`work/installer-release-2026-12-03b/rollback/` holds the previous DMG (`5d552c50`), Windows
zip (`796b4712`) and manifest. Upload them back with `r2_release.py publish`.
