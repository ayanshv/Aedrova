# Work step merge note (slice 4, Task 6)

The Work step (`src/aedrova/desktop/bud_work_step.py`) is self-contained. It does not import
anything that exists only on `codex/premium-design`. This note says how to add it to the
Dec 4 onboarding on that branch (`bud_setup.py`, `bud_intro.py`, `bud_handoff.py`) when the
two branches meet.

## Where to call it

The Dec 4 flow ends in `BudDialog.intro_done(row)` in `dots.py` on `codex/premium-design`:
`BudIntro` emits `completed(row)` after the "name" screen saves the Bud, `intro_done` accepts
the dialog and then calls `bud_handoff.play_handoff(window, row, owner_first_name)`.

Show the Work step between those two moments: the Bud must already exist (the step needs
`row["id"]`), and the introduction should post after the step so it is not hidden behind it.

```python
from aedrova.desktop.bud_work_step import build_work_step
from aedrova.desktop.bud_chat import monitor_client, profile_client, task_client

def intro_done(self, row):
    tasks = task_client(self.window.account_dialog.service)
    if tasks is None:  # Bud tasks are off: no profile or daily update service yet
        return self.finish_intro(row)
    clients = {
        "workspace": self.workspace,
        "profiles": profile_client(tasks),
        "monitors": monitor_client(tasks),
        "admin": self.admin(),  # owners and admins; the server still checks every save
    }
    step = build_work_step(self.intro, row, clients, lambda _result: self.finish_intro(row))
    # Show `step` as the intro's last page (BudIntro.Pages.addWidget + setCurrentIndex),
    # or in the dialog's own outer layout in place of the intro.

def finish_intro(self, row):
    self.intro_finished = True
    self.accept()
    bud_handoff.play_handoff(self.window, row, self.owner_first_name())
```

`task_client` does network I/O (`enabled()`); on that branch call it off the GUI thread or
reuse a client the dialog already holds. `row["connections"]` from `BudIntro.finished_row`
already lists the apps connected during onboarding, which is what the monitor form shows.

The step has its own scroll area and its own Finish / Skip for now row, so it should not be
placed inside the intro's `scroller` with the intro's Continue button also showing. Hide
`BudIntro.primary`, `skip` and `back` while it is shown. "Finish later" in the intro's top bar
can stay; it rejects the dialog and nothing from the step is sent.

`admin()` on `codex/premium-design` returns True until the member snapshot has synced, so a
member may briefly see the profile part. If they press Finish, the server answers 403 and the
step hides that part with "Only workspace owners and admins can change <Bud>’s profile."

## What `finished(result)` carries

`build_work_step(parent, bud, clients, on_done)` calls `on_done(result)` once:

- Finish: `{"bud": <bud id>, "profile": <saved profile dict or None>, "monitor": <created
  monitor dict, {"existing": True}, or None>}`. `monitor` is `{"existing": True}` when the
  server answered 409: this person already had a daily update for the Bud, most likely from an
  earlier Finish whose answer was lost. The step says "The daily update is already set up."
  and never resends it. `profile` is None for a member who is not an owner or admin, or
  when the server refused the profile with 403. `monitor` is None when the person chose No.
- Skip for now with nothing saved: `None` (the widget's `skipped()` signal).
- Skip for now after part was saved (one part failed, the person gave up): the same dict as
  Finish, with the failed part None. Nothing saved is ever reported as skipped.

`on_done` is never called after the widget is closed or deleted.

## Shared strings and widgets

- From `bud_profile_dialog.py`: `STYLES` (the two working-style labels),
  `CONSEQUENTIAL_NOTE`, `LIMIT` (600), `calm()` (server sentences only for 400/409/422;
  5xx, 429 and unknown errors read as the step's own "Try again" copy), `one_line()`.
- `monitor_form.MonitorForm` is the form the Daily update dialog now uses too (two columns
  there, `stacked=True` here). It also holds `LIMIT` (500 for goals), `RECONNECT`,
  `source_name()`; `bud_monitor_dialog` re-exports them under the old names.
- "Tell <Bud> what to watch." and "Finish the time first." are the same sentences as the
  Daily update dialog.
- The intro's "You can change its look, color and working style later." line on the name
  screen is still true; the profile dialog changes the style later.
- The step uses the app-wide `QRadioButton` style from `theme.py` and the transparent scroll
  rule `QScrollArea#BudWork, QWidget#BudWorkBody` next to the profile's.

## Migration order

Apply `202612040001_bud_introductions.sql` before `202612070001_bud_monitor_reports.sql`.
`202612070001` rewrites the `agent_reply_history_read` policy and adds the introduction clause
only when `aedrova_private.is_bud_introduction(uuid)` already exists. If `202612040001` runs
after it, its own `alter policy agent_reply_history_read` replaces that policy and daily
update reports stop being readable. If that order cannot be kept, `202612040001` on
`codex/premium-design` needs one added clause in its policy for monitor reports (the
`or aedrova_private.is_bud_monitor_report(agent_reply_history.id)` clause that `202612070001` writes) before it is applied.
