from aedrova.desktop.agent_stream import AgentStream
from aedrova.desktop.run_card import RunCard, summary
from aedrova.desktop.run_timeline import RunTimeline


def test_a_run_with_no_steps_says_nothing(qtbot):
    timeline = RunTimeline()
    card = RunCard(timeline)
    qtbot.addWidget(card)
    assert summary(timeline) == ""
    assert card.isHidden()


def test_summary_reports_only_what_the_runtime_said():
    timeline = RunTimeline()
    timeline.event("Running: npm test")
    timeline.event("Tool: github|search")
    line = summary(timeline)
    assert line.startswith("Working \u00b7 2 steps")
    assert "file" not in line


def test_a_waiting_step_reads_as_needs_you_and_a_finished_run_as_finished():
    timeline = RunTimeline()
    timeline.needs_you("approval", "Run rm -rf build")
    assert summary(timeline).startswith("Needs you")
    timeline.finish("done")
    assert "step" in summary(timeline)


def test_expanding_lists_the_steps_in_place(qtbot):
    timeline = RunTimeline()
    card = RunCard(timeline)
    qtbot.addWidget(card)
    card.show()
    for n in range(10):
        timeline.event(f"Running: step {n}")
    with qtbot.waitSignal(card.changed, timeout=500):
        card.head.click()
    assert not card.body.isHidden()
    assert card.lines.count() == 9  # "earlier steps" plus the latest eight
    card.head.click()
    assert card.body.isHidden()


def test_the_agent_stream_shows_the_card_once_the_runtime_reports_work(qtbot):
    stream = AgentStream()
    qtbot.addWidget(stream)
    assert stream.run_card.isHidden()
    stream.add_event("Running: ls")
    assert stream.run_card.isVisibleTo(stream.widget())
    assert stream.run_card.text.text().startswith("Working")
    stream.clear()
    assert stream.run_card.isHidden()
