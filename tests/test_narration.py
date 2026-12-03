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
