"""Creating a Bud: four calm screens inside the Bud dialog, with real saves and real sign-in."""

import pytest
from test_bud_setup import editor  # noqa: F401  (shared fixture)

from aedrova.desktop import bud_intro, bud_oauth
from aedrova.desktop.bud_art import BASE_COLORS, LOOKS
from aedrova.desktop.bud_intro import CONNECT, NAME, WORK
from aedrova.desktop.dots import BUD_LIMIT, DotDialog

ORIGIN, STATE = "http://127.0.0.1:8090", "b" * 43


@pytest.fixture
def intro(editor, monkeypatch):  # noqa: F811
    dialog, rows, saved, window = editor
    dialog.intro.load_connectors()  # the pick screen loads these; tests set them up first
    assert dialog.intro.connectors
    for provider in dialog.intro.connectors:
        provider["oauth_available"] = True
    status = {"value": {"status": "pending"}}
    opened, calls = [], []

    class API:
        def request(self, path, body=None, **kwargs):
            calls.append(path)
            if path == "/api/buds/oauth/start":
                return {"url": ORIGIN + "/buds/authorize/" + STATE, "state": STATE}
            if path.startswith("/api/buds/oauth/status"):
                return status["value"]
            raise AssertionError(path)

    monkeypatch.setattr(bud_oauth, "client", lambda service: API())
    monkeypatch.setattr(bud_oauth, "connector_origin", lambda: ORIGIN)
    monkeypatch.setattr(bud_intro, "find_tasks", lambda service: None)  # Bud tasks off
    monkeypatch.setattr(
        bud_oauth.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True
    )
    return dialog, rows, saved, window, status, opened


def to_name(dialog, look):
    flow = dialog.intro
    flow.primary.click()
    flow.stage.picked.emit(look)
    flow.primary.click()
    assert flow.step == NAME


def to_connect(dialog, look, name=None):
    to_name(dialog, look)
    flow = dialog.intro
    if name is not None:
        flow.name.setText(name)
    flow.primary.click()
    assert flow.step == CONNECT, (flow.status.text(), dialog.status.text())


def connect(dialog, key, status):
    row = dialog.intro.rows[key]
    row.activate()
    status["value"] = {"status": "connected"}
    row.oauth.poll()
    return row


def test_new_bud_opens_the_meet_screen(intro):
    dialog, *_ = intro
    flow = dialog.intro
    assert flow.isVisible() and flow.step == 0 and not dialog.setup_panel.isVisible()
    assert flow.stage.scene == "meet"
    assert flow.heading.text() == "Meet your Buds"
    assert flow.primary.text() == "Continue"


def test_stage_spans_the_whole_dialog_so_glows_reach_the_edges(intro, qtbot):
    dialog, *_ = intro
    stage = dialog.intro.stage
    assert stage.parentWidget() is dialog.surface
    qtbot.waitUntil(lambda: stage.geometry() == dialog.surface.rect())
    area = stage.layout_rect()
    assert area.width() < stage.width() and area.top() > 0
    dialog.intro.hide_flow()
    assert not stage.isVisible()


def test_pick_screen_names_the_choice(intro):
    dialog, *_ = intro
    flow = dialog.intro
    flow.primary.click()
    assert flow.step == 1 and flow.chosen == "builder"
    assert flow.card_name.text() == "Navigator"
    assert flow.primary.text() == "Continue with Navigator"
    flow.stage.picked.emit("finance")
    assert dialog.job_role.currentData() == "finance"
    assert dialog.appearance.currentData() == "finance"
    assert dialog.color.currentData() == BASE_COLORS[LOOKS.index("finance")]
    assert flow.primary.text() == "Continue with Finance"


def test_connect_lists_tools_the_service_can_connect(intro):
    dialog, *_ = intro
    to_connect(dialog, "designer")
    assert list(dialog.intro.rows) == ["figma", "notion"]
    assert dialog.intro.heading.text() == f"Give {dialog.intro.bud_name()} its tools"


def test_no_connectable_tool_says_so_plainly(intro):
    dialog, *_ = intro
    dialog.intro.connectors = [p for p in dialog.intro.connectors if p["id"] == "github"]
    to_connect(dialog, "designer")
    assert not dialog.intro.rows
    assert dialog.intro.empty_tools.isVisible()


def test_connecting_saves_the_draft_once_then_opens_sign_in(intro):
    dialog, rows, saved, window, status, opened = intro
    to_connect(dialog, "designer")
    row = connect(dialog, "figma", status)
    assert len(saved) == 1 and opened == [ORIGIN + "/buds/authorize/" + STATE]
    assert row.state == "connected"
    name = dialog.intro.bud_name()
    assert dialog.intro.primary.text() == f"Add {name} to the workspace"
    assert not dialog.intro.skip.isVisible()


def test_naming_first_keeps_connected_tools_valid(intro, qtbot):
    """Every save moves the Bud's settings version on, which leaves earlier sign-ins needing
    authorization again. The name is saved before any tool connects, never after."""
    dialog, rows, saved, window, status, opened = intro
    to_connect(dialog, "finance" if "finance" in LOOKS else "designer", name="Wren")
    flow = dialog.intro
    key = next(iter(flow.rows))
    connect(dialog, key, status)
    assert len(saved) == 1 and saved[0]["p_name"] == "Wren"
    with qtbot.waitSignal(flow.completed) as signal:
        flow.primary.click()
    assert len(saved) == 1  # finishing saved nothing, so the connection stays valid
    assert signal.args[0]["name"] == "Wren"


def test_failed_save_on_the_name_screen_keeps_it_open_and_says_why(intro, monkeypatch):
    dialog, rows, saved, window, status, opened = intro

    def failing(self, operation, completed, **kwargs):
        self.status.setText("That name is already used by an agent.")
        self.request_failed()

    to_name(dialog, "designer")
    monkeypatch.setattr(DotDialog, "run", failing)
    flow = dialog.intro
    flow.name.setText("Wren")
    flow.primary.click()
    assert flow.step == NAME and opened == []
    assert "already used" in flow.status.text()
    assert flow.primary.isEnabled() and flow.primary.text() == "Continue"


def test_back_and_a_new_specialty_resave_the_same_bud(intro):
    dialog, rows, saved, window, status, opened = intro
    to_connect(dialog, "designer")
    connect(dialog, "notion", status)
    flow = dialog.intro
    flow.back.click()
    flow.back.click()
    assert flow.step == 1
    flow.stage.picked.emit("research")
    flow.primary.click()
    flow.primary.click()
    assert flow.step == CONNECT, (flow.status.text(), dialog.status.text())
    assert saved[-1]["p_id"] == saved[0]["p_id"] or saved[-1]["p_id"] == "bud-1"
    assert saved[-1]["p_role"].startswith("Research")
    assert flow.rows["notion"].state == "connected"


def test_pending_sign_in_holds_the_screen(intro):
    dialog, rows, saved, window, status, opened = intro
    to_connect(dialog, "designer")
    dialog.intro.rows["figma"].activate()
    flow = dialog.intro
    assert not flow.back.isEnabled() and not flow.primary.isEnabled()
    assert not flow.later.isEnabled()


def test_name_screen_needs_a_name_and_saves_it(intro, qtbot):
    dialog, rows, saved, window, status, opened = intro
    to_name(dialog, "designer")
    flow = dialog.intro
    assert flow.name.text()
    flow.name.setText("   ")
    assert not flow.primary.isEnabled()
    flow.name.setText("Wren")
    assert flow.primary.text() == "Continue"
    flow.primary.click()
    assert flow.step == CONNECT and flow.heading.text() == "Give Wren its tools"
    assert flow.primary.text() == "Add Wren to the workspace"
    with qtbot.waitSignal(flow.completed) as signal:
        flow.primary.click()
    assert saved[-1]["p_name"] == "Wren"
    assert signal.args[0]["name"] == "Wren"


def test_finishing_closes_setup_and_hands_the_bud_to_the_conversation(intro, monkeypatch, qtbot):
    dialog, rows, saved, window, status, opened = intro
    handed = []
    monkeypatch.setattr(
        "aedrova.desktop.bud_handoff.play_handoff",
        lambda window, row, first: handed.append((row["name"], first)),
    )
    to_connect(dialog, "designer", name="Wren")
    flow = dialog.intro
    flow.primary.click()
    qtbot.waitUntil(lambda: not dialog.isVisible())  # once it knows Bud tasks are off
    assert not dialog.isVisible() and dialog.result() == dialog.DialogCode.Accepted
    assert handed == [("Wren", dialog.owner_first_name())]


def test_finish_later_keeps_today_s_behaviour(intro):
    dialog, *_ = intro
    dialog.intro.later.click()
    assert dialog.deferred_setup and not dialog.isVisible()


def test_members_cannot_get_past_the_pick(intro, monkeypatch):
    dialog, *_ = intro
    monkeypatch.setattr(DotDialog, "admin", lambda self: False)
    flow = dialog.intro
    flow.primary.click()
    flow.primary.click()
    assert flow.step == 1
    assert flow.status.text() == "Only workspace owners or admins can configure Buds."


def test_full_workspace_does_not_open_the_flow(intro):
    dialog, *_ = intro
    dialog.intro.hide()
    dialog.intro.step = -1
    dialog.capacity = {"plan": "pro", "limit": 5, "used": 5, "remaining": 0}
    dialog.new_dot()
    assert dialog.intro.step == -1 and dialog.status.text() == BUD_LIMIT


def test_existing_bud_never_shows_the_flow(intro, qtbot):
    from test_bud_setup import existing_bud

    from aedrova.desktop.dots import open_dots

    first, rows, saved, window, *_ = intro
    first.close()
    existing_bud(rows, window)
    open_dots(window, "bud-1")
    dialog = window.dots_dialog
    qtbot.addWidget(dialog)
    assert dialog.editing and not dialog.intro.isVisible() and dialog.setup_panel.isVisible()


def fits(widget):
    return widget.height() >= widget.heightForWidth(widget.width()) - 1


def test_wrapped_words_are_never_cut_off(intro, qtbot):
    dialog, *_ = intro
    dialog.resize(900, 680)
    flow = dialog.intro
    flow.primary.click()
    qtbot.wait(20)
    assert fits(flow.lede) and fits(flow.card_what)
    flow.primary.click()
    qtbot.wait(20)
    gap = flow.primary.geometry().top() - flow.extras.geometry().bottom()
    assert gap < 40  # the name screen is not padded to the tallest screen
    flow.primary.click()
    qtbot.wait(20)
    for row in flow.rows.values():
        row.set_state("connected")
    qtbot.wait(20)
    assert all(fits(row.subtitle) for row in flow.rows.values())


def test_connect_while_the_dialog_is_busy_says_so(intro):
    dialog, rows, saved, window, status, opened = intro
    to_connect(dialog, "designer")
    dialog.pending = True
    row = dialog.intro.rows["figma"]
    row.activate()
    dialog.pending = False
    assert row.state == "ready" and row.subtitle.text() == "Still loading. Try again."
    assert not dialog.intro.pending() and len(saved) == 1  # only the name step's save


def test_finishing_unchanged_reads_the_latest_connections(intro, qtbot):
    dialog, rows, saved, window, status, opened = intro
    to_connect(dialog, "designer")
    connect(dialog, "figma", status)
    rows[0]["connections"] = [{"provider": "figma", "status": "Connected"}]
    flow = dialog.intro
    with qtbot.waitSignal(flow.completed) as signal:
        flow.primary.click()  # the default name is kept: nothing new to save
    assert signal.args[0]["connections"] == [{"provider": "figma", "status": "Connected"}]


def test_a_second_new_bud_starts_with_a_clean_tool_list(intro, qtbot):
    from PySide6.QtCore import QCoreApplication, QEvent

    from aedrova.desktop.bud_connect_row import ConnectRow

    dialog, *_ = intro
    to_connect(dialog, "designer")
    dialog.intro.start()
    to_connect(dialog, "builder")
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    rows = dialog.intro.findChildren(ConnectRow)
    assert [row.provider["id"] for row in rows] == ["github"]


def test_tools_still_load_when_the_dialog_was_busy_at_the_pick_screen(editor, qtbot):  # noqa: F811
    dialog, *_ = editor
    flow = dialog.intro
    flow.connectors = []
    dialog.connectors = None  # the dialog's own load did not bring the tool list
    dialog.job = object()  # the Bud list is still loading when the person reaches the pick
    flow.primary.click()
    assert flow.step == 1 and not flow.connectors
    dialog.job = None
    qtbot.waitUntil(lambda: bool(flow.connectors), timeout=3000)
    flow.stage.picked.emit("designer")
    flow.primary.click()
    flow.primary.click()
    assert list(flow.rows) == ["figma", "notion"]


def test_tools_arrive_with_the_dialogs_first_load(editor, qtbot):  # noqa: F811
    dialog, *_ = editor
    # No separate request: the list comes back with the Buds, so it never waits its turn.
    qtbot.waitUntil(lambda: bool(dialog.intro.connectors), timeout=3000)
    assert [p["id"] for p in dialog.intro.connectors] == ["github", "figma", "notion"]


def test_tools_screen_says_it_is_loading_instead_of_empty(editor, qtbot):  # noqa: F811
    dialog, *_ = editor
    flow = dialog.intro
    flow.connectors = []
    dialog.connectors = None
    dialog.job = object()
    flow.primary.click()
    dialog.job = None
    flow.connectors = []
    flow.show_screen(CONNECT)
    assert flow.empty_tools.text() == "Loading tools…"


def test_finishing_closes_without_reloading_every_bud(intro, qtbot, monkeypatch):
    dialog, rows, saved, window, status, opened = intro
    to_connect(dialog, "designer", name="Wren")
    flow = dialog.intro
    reloads = []
    monkeypatch.setattr(dialog, "refresh", lambda: reloads.append(True))
    with qtbot.waitSignal(flow.completed, timeout=3000) as signal:
        flow.primary.click()
    assert signal.args[0]["name"] == "Wren" and reloads == []


def test_add_while_the_dialog_is_busy_waits_then_finishes(intro, qtbot):
    dialog, rows, saved, window, status, opened = intro
    to_connect(dialog, "designer", name="Wren")
    flow = dialog.intro
    dialog.job = object()  # a reload is still running
    flow.primary.click()
    assert flow.primary.text() == "Adding Wren…" and not flow.primary.isEnabled()
    with qtbot.waitSignal(flow.completed, timeout=3000) as signal:
        dialog.job = None
    assert signal.args[0]["name"] == "Wren"


def test_the_note_under_continue_has_room_to_breathe(intro, qtbot):
    dialog, *_ = intro
    flow = dialog.intro
    qtbot.waitUntil(lambda: flow.quiet.isVisible() and flow.quiet.height() > 0)
    button = flow.primary.geometry()
    note = flow.quiet.geometry()
    assert note.top() - button.bottom() >= 20


def test_a_refused_request_is_shown_not_hidden(intro):
    dialog, *_ = intro
    dialog.status.setText("Could not verify your workspace. Sign in again or retry shortly.")
    dialog.request_failed()
    assert dialog.intro.status.text() == (
        "Could not verify your workspace. Sign in again or retry shortly."
    )


def test_the_name_field_is_tall_enough_for_its_words(intro, qtbot):
    dialog, *_ = intro
    to_name(dialog, "designer")
    flow = dialog.intro
    qtbot.waitUntil(lambda: flow.name.isVisible())
    assert flow.name.height() >= flow.name.sizeHint().height()
    assert flow.name.height() >= 44


def test_a_late_first_load_never_sends_the_person_back_to_the_start(intro, qtbot):
    dialog, rows, *_ = intro
    flow = dialog.intro
    flow.primary.click()
    assert flow.step == 1
    rows.clear()
    dialog.refresh()
    qtbot.waitUntil(lambda: not dialog.job and not dialog.pending)
    assert flow.step == 1 and flow.isVisible()


def test_continue_can_always_be_reached_on_a_short_window(intro, qtbot):
    dialog, *_ = intro
    to_connect(dialog, "builder")
    flow = dialog.intro
    dialog.resize(dialog.width(), 520)
    qtbot.waitUntil(lambda: flow.height() <= 520)
    flow.scroller.ensureWidgetVisible(flow.primary)
    qtbot.wait(20)
    top = flow.primary.mapTo(flow.scroller.viewport(), flow.primary.rect().topLeft()).y()
    assert 0 <= top and top + flow.primary.height() <= flow.scroller.viewport().height()


def test_the_bud_glides_between_screens_instead_of_jumping(intro, qtbot):
    dialog, *_ = intro
    flow = dialog.intro
    dialog.resize(dialog.width(), 560)  # short enough that the tools screen has to scroll
    flow.primary.click()
    flow.stage.picked.emit("finance")
    qtbot.wait(1200)  # let the pick settle
    flow.primary.click()
    qtbot.wait(60)  # the next screen lays out and the canvas resizes
    bud = flow.stage.buds["finance"]
    assert bud["y"].moving(flow.stage.now()) or bud["x"].moving(flow.stage.now())


@pytest.mark.parametrize("height", [600, 640])
def test_screens_three_and_four_glide_when_the_scrollbar_comes_and_goes(
    intro, qtbot, monkeypatch, height
):
    dialog, *_ = intro
    flow = dialog.intro
    dialog.resize(dialog.width(), height)
    flow.primary.click()
    flow.stage.picked.emit("finance")
    qtbot.wait(1200)
    # The stage clock is held still while a screen lays out, so a slow test machine cannot
    # run the 600 ms glide out before we look at it.
    stage = flow.stage
    now = [stage.now()]
    monkeypatch.setattr(stage, "now", lambda: now[0])
    for _step in (2, 3):
        flow.primary.click()
        qtbot.wait(100)  # the next screen lays out and the canvas resizes
        now[0] += 300
        bud = stage.buds["finance"]
        assert any(bud[name].moving(now[0]) for name in ("x", "y", "size"))
        now[0] += 1200
        qtbot.wait(50)


def test_a_named_bud_can_be_mentioned_by_its_new_name_at_once(intro, monkeypatch):
    dialog, rows, saved, window, status, opened = intro
    monkeypatch.setattr("aedrova.desktop.bud_handoff.play_handoff", lambda *args: None)
    to_connect(dialog, "designer", name="Wren")
    flow = dialog.intro
    flow.primary.click()
    for composer in (window.composer, window.thread_composer):
        names = [entry[1] for entry in composer.mention_entries() if entry[0] == "Buds"]
        assert "Wren" in names
    assert any(r["name"] == "Wren" for r in window.account_dialog.snapshot["dots"])


def test_naming_creates_the_bud_so_connect_goes_straight_to_sign_in(intro):
    """Connect must open the browser after one request, not a save and a full reload."""
    dialog, rows, saved, window, status, opened = intro
    to_connect(dialog, "designer", name="Wren")
    assert len(saved) == 1 and saved[0]["p_name"] == "Wren"
    assert dialog.current() is not None and not dialog.has_changes()
    reloads = []
    dialog.refresh = lambda: reloads.append(True)
    dialog.intro.rows["figma"].activate()
    assert len(saved) == 1 and reloads == []
    assert opened == [ORIGIN + "/buds/authorize/" + STATE]


class Tasks:
    api = object()


def with_work(monkeypatch, dialog):
    from test_bud_work_step import FakeMonitors, FakeProfiles

    profiles, monitors = FakeProfiles(), FakeMonitors()
    monkeypatch.setattr(bud_intro, "find_tasks", lambda service: Tasks())
    monkeypatch.setattr(bud_intro, "profile_client", lambda tasks: profiles)
    monkeypatch.setattr(bud_intro, "monitor_client", lambda tasks: monitors)
    dialog.intro.check_tasks()  # the intro asked when it opened, before this patch
    return profiles, monitors


def to_work(dialog, qtbot):
    to_connect(dialog, "finance", name="Wren")
    flow = dialog.intro
    qtbot.waitUntil(lambda: flow.tasks_known)
    flow.primary.click()
    qtbot.waitUntil(lambda: flow.step == WORK)
    return flow


def test_with_bud_tasks_on_adding_opens_the_work_screen(intro, qtbot, monkeypatch):
    dialog, rows, saved, *_ = intro
    with_work(monkeypatch, dialog)
    flow = to_work(dialog, qtbot)
    assert flow.heading.text() == "What should Wren take care of?"
    assert flow.marks.count == 5 and flow.primary.text() == "Finish"
    assert flow.skip.isVisible() and not flow.back.isVisible()
    assert flow.work.watch_yes.isVisible()  # the daily update is offered here
    assert not flow.work.finish.isVisible()  # one set of buttons: the intro's


def test_finishing_the_work_screen_saves_it_then_the_bud_arrives(intro, qtbot, monkeypatch):
    dialog, rows, saved, *_ = intro
    profiles, monitors = with_work(monkeypatch, dialog)
    flow = to_work(dialog, qtbot)
    flow.work.responsibilities.setText("Watch the revenue numbers")
    with qtbot.waitSignal(flow.completed, timeout=3000) as signal:
        flow.primary.click()
    assert profiles.saves and signal.args[0]["name"] == "Wren"
    assert len(saved) == 1  # the work screen never re-saves the Bud's settings


def test_skipping_the_work_screen_still_brings_the_bud_in(intro, qtbot, monkeypatch):
    dialog, *_ = intro
    profiles, monitors = with_work(monkeypatch, dialog)
    flow = to_work(dialog, qtbot)
    with qtbot.waitSignal(flow.completed, timeout=3000):
        flow.skip.click()
    assert not profiles.saves and not monitors.created


def test_closing_on_the_work_screen_still_brings_the_bud_in(intro, qtbot, monkeypatch):
    dialog, *_ = intro
    with_work(monkeypatch, dialog)
    flow = to_work(dialog, qtbot)
    with qtbot.waitSignal(flow.completed, timeout=3000):
        flow.later.click()
    assert dialog.intro_finished


def test_with_bud_tasks_off_adding_finishes_at_once(intro, qtbot):
    dialog, *_ = intro
    to_connect(dialog, "finance", name="Wren")
    flow = dialog.intro
    with qtbot.waitSignal(flow.completed, timeout=3000):
        flow.primary.click()
    assert flow.step == CONNECT and flow.marks.count == 4


class SlowServer:
    """Holds every Bud request until `flush`, the way a real round trip keeps it waiting."""

    def __init__(self, dialog, monkeypatch):
        self.dialog, self.waiting = dialog, []
        self.service = dialog.window.account_dialog.service
        server = self

        def run(self, operation, completed, **kwargs):
            if self.job:
                return
            self.job = object()
            server.waiting.append((operation, completed))

        monkeypatch.setattr(DotDialog, "run", run)

    def flush(self):
        dialog = self.dialog
        while self.waiting:
            operation, completed = self.waiting.pop(0)
            dialog.job = None
            try:
                value = operation(self.service)
            except ValueError as error:
                dialog.status.setText(str(error))
                dialog.request_failed()
                continue
            completed(value)


def test_naming_moves_to_the_tools_at_once_while_the_bud_saves(intro, monkeypatch):
    dialog, rows, saved, *_ = intro
    to_name(dialog, "designer")
    server = SlowServer(dialog, monkeypatch)
    flow = dialog.intro
    flow.name.setText("Wren")
    flow.primary.click()
    assert flow.step == CONNECT and flow.heading.text() == "Give Wren its tools"
    assert saved == []  # still on its way
    server.flush()
    assert len(saved) == 1 and saved[0]["p_name"] == "Wren"
    assert dialog.current()["name"] == "Wren"


def test_a_tool_chosen_while_the_bud_saves_opens_sign_in_when_it_lands(intro, monkeypatch):
    dialog, rows, saved, window, status, opened = intro
    to_name(dialog, "designer")
    server = SlowServer(dialog, monkeypatch)
    flow = dialog.intro
    flow.name.setText("Wren")
    flow.primary.click()
    row = flow.rows["figma"]
    row.activate()
    assert row.state == "busy" and opened == []  # it answers at once
    server.flush()
    assert opened == [ORIGIN + "/buds/authorize/" + STATE]


def test_a_failed_background_save_returns_to_the_name_with_the_reason(intro, monkeypatch):
    dialog, rows, saved, window, status, opened = intro
    to_name(dialog, "designer")
    server = SlowServer(dialog, monkeypatch)

    def refuse(parameters):
        raise ValueError("That name is already used by an agent.")

    window.account_dialog.service.save_bud = refuse
    flow = dialog.intro
    flow.name.setText("Wren")
    flow.primary.click()
    row = flow.rows["figma"]
    row.activate()
    server.flush()
    assert flow.step == NAME and "already used" in flow.status.text()
    assert row.state == "ready" and opened == []
    assert flow.primary.isEnabled()


def test_keeping_the_preselected_specialty_saves_its_own_color(intro):
    """Continuing past the pick screen without clicking must not keep another Bud's color."""
    dialog, rows, saved, *_ = intro
    green = BASE_COLORS[LOOKS.index("finance")]
    if dialog.color.findData(green) < 0:
        dialog.color.addItem("Finance", green)
    dialog.color.setCurrentIndex(dialog.color.findData(green))  # left over from another Bud
    flow = dialog.intro
    flow.primary.click()  # meet → pick, Navigator preselected
    assert flow.chosen == "builder"
    flow.primary.click()  # keep it
    flow.name.setText("Orbit")
    flow.primary.click()
    assert saved[0]["p_color"] == BASE_COLORS[LOOKS.index("builder")]
    assert saved[0]["p_appearance"] == "builder"


def test_a_failed_reload_after_the_save_does_not_send_the_bud_back_to_naming(intro, monkeypatch):
    """The Bud is already saved by then. Going back to naming made the next Continue fail with
    "already used in this workspace", because the name now belonged to the Bud just saved."""
    dialog, rows, saved, window, status, opened = intro

    def reload_fails(self, *args, **kwargs):
        self.status.setText("Could not display Bud configuration. Retry loading to refresh it.")
        self.request_failed()

    monkeypatch.setattr(DotDialog, "refresh", reload_fails)
    flow = dialog.intro
    to_name(dialog, "finance")
    flow.name.setText("Ledger")
    flow.primary.click()
    assert len(saved) == 1
    assert flow.step == CONNECT, (flow.step, flow.status.text())


def test_continuing_again_from_naming_updates_the_bud_it_just_saved(intro, monkeypatch):
    dialog, rows, saved, window, status, opened = intro

    def reload_finishes_without_listing(self, *args, **kwargs):
        callback, self.after_save = self.after_save, None
        if callback:
            callback(self.created_row)

    monkeypatch.setattr(DotDialog, "refresh", reload_finishes_without_listing)
    flow = dialog.intro
    to_name(dialog, "finance")
    flow.name.setText("Ledger")
    flow.primary.click()
    assert len(saved) == 1 and flow.step == CONNECT
    window.account_dialog.snapshot.setdefault("dots", []).append(
        {"id": "bud-1", "workspace_id": dialog.workspace, "name": "Ledger"}
    )
    flow.show_screen(NAME)
    flow.name.setText("Ledger")
    flow.primary.click()
    assert flow.step == CONNECT, flow.status.text()
    assert "already used" not in flow.status.text()
