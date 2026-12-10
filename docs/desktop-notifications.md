# Desktop notifications

Aedrova tells people about Agent, Bud, collaboration and workspace events through native
banners, a short sound library and an in-app notification center. This page records how it
works, what each platform can and cannot do, and the steps only the owner can take.

## How it fits together

| Part | Where |
| --- | --- |
| Event types, priorities, destinations | `src/aedrova/notifications/model.py` |
| Delivery rules (dedupe, grouping, quiet hours, privacy, targeting) | `src/aedrova/notifications/service.py` |
| Per-device settings | `src/aedrova/notifications/settings.py` (QSettings key `notifications/v1`) |
| Local records, offline outbox, delivered keys | `src/aedrova/notifications/store.py` |
| Sound library and custom sound checks | `src/aedrova/notifications/sounds.py`, `src/aedrova/desktop/assets/sounds/` |
| Native banners (macOS, Windows, tray fallback) | `src/aedrova/desktop/notify_native.py` |
| Controller: delivery, sound, sync, click-through | `src/aedrova/desktop/notifications.py` |
| Real event sources | `src/aedrova/desktop/notification_events.py` and the server triggers |
| Bell and notification center | `src/aedrova/desktop/notification_center.py` |
| Settings › Notifications | `src/aedrova/desktop/notification_settings.py` |
| Server records, feed, actions, triggers | `supabase/migrations/202612090001_desktop_notifications.sql` |

Rules, in order: only registered event types exist (tool calls and step updates are never
notifications); one idempotency key is delivered once; nobody hears about their own actions
or about a workspace they cannot see; nothing is shown for the place the person is already
looking at; a burst of one kind in one place within 8 seconds becomes one banner (a summary
replaces it) and at most one sound plays every 4 seconds; quiet hours either silence banners
and sounds or hold them for one summary afterwards, except for categories the person allows.
Critical priority is never grouped, but it never bypasses quiet hours or the operating
system's Focus and Do Not Disturb either.

## Event sources that are wired

| Event | Source |
| --- | --- |
| Build finished (with check results), plan ready, build stopped, nothing built | `BuildDialog.finished` |
| Agent needs approval for an action | the build permission card |
| Agent has a question | the build clarification card |
| Agent replied, or could not finish replying | `AedrovaWindow.finish_conversation_response` |
| Bud needs approval, is blocked, or could not finish | the followed Bud task (`BudTaskView`) |
| Bud finished a background task | server trigger on the Bud task worker's reply |
| Bud posted its daily update (findings) | server trigger on `bud_monitor_reports`, for the person who added the Bud |
| Mention, direct message, thread reply, channel message | existing `chat_notifications`, joined into the feed |
| Invitation to a workspace | server trigger on `workspace_invitations` (existing accounts only) |
| Workspace role changed | server trigger on `workspace_members` |

Event types defined but with no source in the product yet, so nothing is sent for them:
deploy finished or failed, integration needs attention, important decision, assignment,
review request between people, and long operation finished as a separate type. There is no
deploy pipeline, no assignment or review-request feature, and connector authorization
problems are only detected while the connector dialog is open. No placeholder or mock
notifications stand in for them.

## Platform behaviour and limits

### macOS (native: UNUserNotificationCenter through PyObjC)

- Works only inside the packaged, signed `Aedrova.app` (bundle identifier
  `com.aedrova.desktop`, or `com.aedrova.desktop.preview` for unsigned previews). Apple's
  framework aborts the process when called outside an app bundle, so a source run
  (`uv run aedrova`) never calls it and shows no banners. The notification center, sounds
  and Dock bounce still work there.
- The permission prompt appears the first time something is worth a banner, or when the
  person presses Send test notification. If they decline, Settings says so and offers
  System Settings › Notifications.
- Name and icon come from the bundle. Banners show Open and Mark as read actions.
- Sounds: bundled sounds are copied into `Contents/Resources` as `Aedrova-<name>.wav` by
  `scripts/package_desktop.py`; macOS plays them as the banner's own sound, so Focus silences
  them. A custom sound is copied once into `~/Library/Sounds` as `Aedrova-<id>.wav`, which is
  the only other place macOS looks.
- Interruption level is always Active, never Time Sensitive or Critical, so Focus always wins.
- A click on a banner after Aedrova has quit opens Aedrova but cannot yet jump to the
  destination; while Aedrova is running, a click opens the exact place.
- Unverified on a real signed build in this change: permission prompt, banner, sound from
  Resources, action buttons and click-through. These need the owner's signed build (below).

### Windows (native: WinRT toast notifications)

- Toasts use the AppUserModelID `Aedrova.Desktop`. Aedrova registers its display name and
  icon for the current user under
  `HKCU\Software\Classes\AppUserModelId\Aedrova.Desktop`, and the installer's Start menu
  shortcut now carries the same ID.
- There is no permission prompt on Windows. If the person turned notifications off for
  Aedrova (or all apps), Settings reports it and offers Windows Settings › Notifications.
- Toasts are silent; Aedrova plays its own sound, except when Windows reports the person is
  presenting, running a full-screen app or in quiet time (`SHQueryUserNotificationState`).
  That check does not see every Focus Assist rule on Windows 11, so in rare cases a sound may
  play while Focus hides the banner.
- Open and Mark as read buttons work while Aedrova is running. Clicking a toast after Aedrova
  has quit needs a COM activator, which this build does not register.
- If the WinRT bindings cannot load, Aedrova falls back to a tray icon message: native
  rendering, Aedrova's tray icon, no buttons.
- Unverified in this change: everything above ran only through unit tests on macOS. Windows
  CI runs the same tests headless, which never shows a real toast.

### Both

- Banner previews: full text, sender only, or hidden ("Aedrova · New activity"). The
  in-app center always shows full details.
- Settings are per device. Records, read state and dismissals sync across the person's
  devices through the server once the migration is applied; banners for Agent and Bud events
  appear only on the device where they happened.
- Without the migration, everything works locally and nothing syncs.
- Records are kept 30 days on the device (500 at most) and 90 days on the server.

## Sounds

Seven original sounds (general, agent done, build success, failure, mention, approval,
important), synthesized by `scripts/generate_notification_sounds.py`, CC0. See
`src/aedrova/desktop/assets/sounds/LICENSE.md`. Custom sounds: WAV (PCM) only, mono or
stereo, 8 to 96 kHz, 0.05 to 5 seconds, 1 MB at most.

## Owner actions

Done (December 9, 2026): the owner applied the migration on staging, then production, and
verified the table, RLS, function permissions, the dismissal column and all four triggers.
`scripts/test_database.py` passed, including `supabase/tests/desktop_notifications.sql`.

Still required before release (they block shipping native banners, not this code change):

1. macOS: build a signed app with `scripts/package_desktop.py` (release identity), open it,
   press Settings › Notifications › Send test notification, allow the prompt, and check the
   banner, its sound, the Open and Mark as read buttons, and that clicking opens Aedrova.
2. Windows: build with `scripts/package_windows_preview.py`, install, run Send test
   notification, and check the toast shows "Aedrova" with the Aedrova icon, that its buttons
   work, and that Focus Assist hides it.

Not needed: no new keys, accounts, entitlements or paid services. Time Sensitive and Critical
alerts were deliberately not used, so no Apple entitlement request is needed.
