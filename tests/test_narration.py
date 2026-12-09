"""Short running updates while the agent builds, like Codex or Claude Code give."""

import sys

import pytest
from test_agent_permissions import fake_server
from test_connected import setup

from aedrova.agents import craft, narration
from aedrova.agents.runtime import LocalRunner, instructions


def test_an_update_is_kept_to_two_short_sentences():
    long = (
        "I added the welcome step. It has a name field and a progress bar. "
        "Next I will wire up Back. After that the review step."
    )
    assert (
        narration.clip(long) == "I added the welcome step. It has a name field and a progress bar."
    )


def test_a_very_long_sentence_is_cut_not_dumped():
    clipped = narration.clip("word " * 200)
    assert len(clipped) <= narration.LIMIT and clipped.endswith("…")


def test_blank_and_code_heavy_messages_are_not_updates():
    assert narration.clip("   ") == ""
    assert narration.clip("```python\nprint(1)\n```") == ""


def test_the_marker_round_trips():
    line = narration.mark("Starting the layout.")
    assert narration.unmark(line) == "Starting the layout."
    assert narration.unmark("Running: ls") is None


def test_the_agent_is_asked_for_short_updates_in_both_phases(tmp_path):
    context = tmp_path / "c.jsonl"
    for plan in (True, False):
        text = instructions("Make it", context, plan=plan, approved_plan="Plan")
        assert craft.UPDATES_BRIEF in text
    assert "one or two" in craft.UPDATES_BRIEF.lower()


PROTOCOL = """
import sys,json
def read(): return json.loads(sys.stdin.readline())
def send(v): print(json.dumps(v),flush=True)
def event(method, **p): send({'method':method,'params':{'threadId':'thread','turnId':'turn',**p}})
x=read(); send({'id':x['id'],'result':{}}); read()
x=read(); send({'id':x['id'],'result':{'thread':{'id':'thread'}}})
x=read(); send({'id':x['id'],'result':{'turn':{'id':'turn'}}})
texts = ['I will start with the layout.', 'The layout is done. Now the logic.', 'All finished.']
for i, text in enumerate(texts):
    event('item/completed', item={'id':'m%d' % i,'type':'agentMessage','text':text})
send({'method':'turn/completed','params':{'threadId':'thread','turn':{'id':'turn','status':'completed'}}})
sys.stdin.read()
"""


def test_each_agent_message_reaches_the_feed_as_an_update(tmp_path, monkeypatch):
    import subprocess

    fake_server(tmp_path, monkeypatch)
    (tmp_path / "fake-server").write_text(f"#!{sys.executable}\n{PROTOCOL}")
    project = tmp_path / "copy"
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    events = []
    runner = LocalRunner(events.append, timeout=10)
    runner.permission_mode = "full"
    runner.evidence_project = project
    result = runner.run("codex", project, "build", plan=False)
    updates = [narration.unmark(e) for e in events if narration.unmark(e) is not None]
    assert updates == [
        "I will start with the layout.",
        "The layout is done. Now the logic.",
        "All finished.",
    ]
    assert result == "All finished."  # the last message is still the report


def test_updates_stay_in_the_feed_in_order_and_are_not_repeated(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.add_narration("I will start with the layout.")
    feed.add_narration("I will start with the layout.")
    feed.add_narration("The layout is done. Now the logic.")
    texts = [row.text() for row in feed.rows if hasattr(row, "is_update")]
    assert texts == ["I will start with the layout.", "The layout is done. Now the logic."]


def test_updates_clear_when_the_finished_answer_replaces_the_live_status(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.set_status("Aedrova", "Making changes")
    feed.add_narration("Working on it.")
    assert any(hasattr(row, "is_update") for row in feed.rows)
    feed.retire_status()
    assert not any(hasattr(row, "is_update") for row in feed.rows)


@pytest.mark.parametrize("busy", [True])
def test_an_update_from_a_running_build_appears_in_the_conversation(qtbot, tmp_path, busy):
    from types import SimpleNamespace

    window, _ = setup(qtbot, tmp_path)
    window.build_dialog = SimpleNamespace(
        workspace=window.workspace_id,
        job=object(),
        pending=True,
        background_transition=False,
        clarification=None,
        teammate=None,
        bud=None,
        invalidated=False,
    )
    window.agent_event(window.workspace_id, narration.mark("I added the welcome step."))
    assert any(
        hasattr(row, "is_update") and row.text() == "I added the welcome step."
        for row in window.agent_feed.rows
    )
    del window.build_dialog


def test_the_agents_internal_markers_are_never_shown_as_updates():
    question = 'AEDROVA_CLARIFICATION\n{"title":"Which one?","fields":[]}'
    assert narration.clip(question) == ""
    assert narration.clip("AEDROVA_BUILD") == ""
    assert (
        narration.clip('Which do you prefer?\nAEDROVA_CHOICES ["A","B"]') == "Which do you prefer?"
    )


def test_a_clarifying_question_is_not_narrated_by_the_runner():
    events = []
    runner = LocalRunner(events.append)
    runner.say('AEDROVA_CLARIFICATION\n{"title":"Which one?","fields":[]}')
    assert events == []


def test_the_instant_acknowledgement_says_what_is_about_to_happen():
    plain = narration.acknowledgement()
    assert plain.startswith("Got it") and "reading your request" in plain
    named = narration.acknowledgement("forma")
    assert "“forma”" in named and "project" in named
    assert len(narration.clip(named).split(". ")) <= 2  # it is a real two sentence update


def test_the_agent_is_asked_to_open_with_a_sentence_before_it_reads_anything():
    assert "very first message" in craft.UPDATES_BRIEF.lower()


def update_rows(feed):
    from aedrova.desktop.agent_components import UpdateRow

    return [row for row in feed.rows if isinstance(row, UpdateRow)]


def test_updates_have_real_room_between_them_and_a_clear_gap_after_the_checklist(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.set_status("Aedrova", "Making changes")
    feed.add_narration("First thing I did.")
    feed.add_narration("Second thing I did.")
    first, second = update_rows(feed)
    between = first.layout().contentsMargins().bottom() + second.layout().contentsMargins().top()
    assert between >= 18  # not the cramped 4px it was
    after_checklist = first.layout().contentsMargins().top()
    assert after_checklist >= 18  # the first update is set apart from the task list
    assert second.layout().contentsMargins().top() < after_checklist  # later ones follow on


def test_an_older_update_steps_back_so_the_newest_stands_out(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.add_narration("First thing I did.")
    feed.add_narration("Second thing I did.")
    first, second = update_rows(feed)
    assert first.label.property("update") == "older"
    assert second.label.property("update") != "older"
    feed.add_narration("Third thing I did.")
    assert second.label.property("update") == "older"


def test_update_text_is_shown_as_written_and_never_read_as_markup(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    window.agent_feed.add_narration("I changed <b>index.html</b> & styles.")
    (row,) = update_rows(window.agent_feed)
    assert row.text() == "I changed <b>index.html</b> & styles."
    assert "&lt;b&gt;" in row.label.text()  # escaped for the rich-text label
    assert "line-height" in row.label.text()  # set in comfortable lines, not packed


def test_updates_are_readable_in_dark_mode_and_the_older_ones_only_soften(qtbot, tmp_path):
    from aedrova.desktop.theme import DARK, LIGHT

    window, _ = setup(qtbot, tmp_path)
    window.resize(900, 700)
    window.show()
    feed = window.agent_feed
    feed.add_narration("First thing I did.")
    feed.add_narration("Second thing I did.")
    first, second = update_rows(feed)
    for mode, theme in (("light", LIGHT), ("dark", DARK)):
        window.set_theme(mode, persist=False)
        for row in (first, second):
            row.label.ensurePolished()
            row.label.style().polish(row.label)
        newest = second.label.palette().color(second.label.foregroundRole()).name().upper()
        older = first.label.palette().color(first.label.foregroundRole()).name().upper()
        assert newest == theme.text.upper(), (mode, newest)  # the newest is full strength
        assert older == theme.secondary.upper(), (mode, older)  # the older one softens


def finished_feed(qtbot, tmp_path, updates):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.set_status("Aedrova", "Checking workspace access…")
    feed.status_row.checklist.observe("Reading shared work…")
    feed.status_row.checklist.observe("Making changes")
    for line in updates:
        feed.add_narration(line)
    feed.finish_with_result("All done.")
    return feed


def test_the_story_the_agent_told_is_kept_with_the_finished_answer(qtbot, tmp_path):
    feed = finished_feed(qtbot, tmp_path, ["I read the project first.", "Then I built the layout."])
    summary = feed.reply_row.step_summary
    assert "I read the project first." in summary.said.text()
    assert "Then I built the layout." in summary.said.text()
    assert not any(hasattr(row, "is_update") for row in feed.rows)  # nothing live is left over


def test_the_story_stays_folded_until_asked_for(qtbot, tmp_path):
    feed = finished_feed(qtbot, tmp_path, ["I read the project first."])
    summary = feed.reply_row.step_summary
    assert not summary.said.isVisibleTo(summary)
    summary.toggle.setChecked(True)
    assert summary.said.isVisibleTo(summary)


def test_a_build_with_updates_but_one_step_still_keeps_its_story(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    feed = window.agent_feed
    feed.set_status("Aedrova", "Making changes")
    feed.add_narration("Only one thing happened.")
    feed.finish_with_result("Done.")
    assert "Only one thing happened." in feed.reply_row.step_summary.said.text()


def test_a_run_with_no_updates_has_no_story_section(qtbot, tmp_path):
    feed = finished_feed(qtbot, tmp_path, [])
    summary = feed.reply_row.step_summary
    assert summary.said.text() == "" and not summary.said.isVisibleTo(summary)


def test_the_story_does_not_leak_into_the_next_run(qtbot, tmp_path):
    feed = finished_feed(qtbot, tmp_path, ["An old update."])
    feed.clear()
    feed.set_status("Aedrova", "Checking workspace access…")
    feed.status_row.checklist.observe("Making changes")
    feed.finish_with_result("Next run done.")
    summary = getattr(feed.reply_row, "step_summary", None)
    assert summary is None or "An old update." not in summary.said.text()


def test_citation_tags_never_reach_the_person():
    text = (
        "The outcome is a small calculator. "
        "(message:cdb084a6-d337-46a5-ba13-93e958e8c0f8, "
        "message:9f1c2b3a-1111-2222-3333-444455556666)"
    )
    assert narration.clip(text) == "The outcome is a small calculator."
    assert narration.clip("Read the brief [meeting:ab12cd34ef] first.") == "Read the brief first."


def test_a_cut_off_citation_is_removed_too():
    text = "Plain HTML only, so it runs anywhere. (message:cdb084a6-d337-46a5-ba13, message…"
    assert narration.clip(text) == "Plain HTML only, so it runs anywhere."


def test_the_story_drops_repeated_updates():
    told = narration.story(
        [
            "I'll read the workspace evidence now.",
            "I'll read the workspace evidence now.",
            "I found an empty repo.",
            "  I found an empty repo. ",
        ]
    )
    assert told == ["I'll read the workspace evidence now.", "I found an empty repo."]


def test_code_in_an_update_is_set_as_code_not_backticks():
    shown = narration.rich("Writing `index.html` and <b>bold</b> now.")
    assert "`" not in shown
    assert "index.html</code>" in shown
    assert "<b>" not in shown and "&lt;b&gt;" in shown


def test_the_kept_story_sets_code_as_code(qtbot, tmp_path):
    feed = finished_feed(qtbot, tmp_path, ["I'm writing `script.js` now."])
    shown = feed.reply_row.step_summary.said.text()
    assert "script.js</code>" in shown and "`" not in shown


def test_the_open_story_is_set_apart_from_the_answer_below(qtbot, tmp_path):
    feed = finished_feed(qtbot, tmp_path, ["I read the project first.", "Then I built it."])
    summary = feed.reply_row.step_summary
    summary.toggle.setChecked(True)
    # the answer that follows starts a new thought, not another update
    assert summary.layout().contentsMargins().bottom() >= 12
    summary.toggle.setChecked(False)
    assert summary.layout().contentsMargins().bottom() == 0  # folded stays compact
