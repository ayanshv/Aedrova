# Functionality and speed audit, 2026-11-29

Desktop app. Run on one Mac. Windows, iPhone, Android and the website were not audited.

## Fixed

| Problem | Cause | Fix |
| --- | --- | --- |
| Build fails with a page of HTML, code 403 | A firewall page from the hosting in front of the AI gateway (it is titled "Blocked"; the gateway never forwards such pages itself) | Plain message with the page's reference, one automatic retry, no error page's HTML is ever shown, and the reason is kept in build history |
| "Sign-in didn't finish" in first-run setup | A click while the app was reconnecting was ignored, and that reconnect's failure was reported as the sign-in's. Every cause showed one sentence | The click waits and runs next; the message names the real cause; retries no longer wire up twice |
| Files and People slow to open | Asked the server from nothing on every visit; a duplicate request was dropped and left the screen loading | Last answer shown at once, fetched early, one request answers everyone who asked, ahead of background work |
| Agent steps beyond scroll reach | The message was sized before newly added rows were shown | Sized again once they are |
| "Signal source has been deleted" | Background work finishing after its screen closed | Ends quietly |

## Not solved

- **The firewall block itself.** The app can explain it, retry and record it. It cannot stop the
  hosting from blocking a request, and the content of a blocked request is not visible from here.
  Test requests with ordinary code, patches, 300 KB of text and system paths were all let through.
- One test, the new-channel form, has failed occasionally in full runs. Not reproduced alone.
- Files and People: the server query still reads channels, people and messages for each call. A
  narrower query would need a database migration.

## Checked

- Every visible control on the tabs, menus and first-level dialogs, demo and signed-in test
  windows: 364 presses, no errors. Controls that sign out, delete or install were skipped.
- Timings with 400 messages: tab switches about 1 ms, a new message about 2 ms, theme change
  about 145 ms, Settings about 80 ms, app start about 1.4 s. Network time is not included.
