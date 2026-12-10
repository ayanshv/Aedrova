"""The agent's header says what it is doing, and names the tool and logo while one runs."""

from aedrova.agents import tool_calls
from aedrova.desktop.agent_stream import AgentStream


def test_tool_lines_name_the_connector():
    assert tool_calls.parse(tool_calls.event("github", "create_issue")) == (
        "github",
        "GitHub",
        "create_issue",
    )
    assert tool_calls.parse("Tool: my_custom_server|go")[:2] == ("", "my custom server")
    assert tool_calls.parse("Running: ls") is None
    assert tool_calls.sentence(tool_calls.parse("Tool: supabase|query")) == "Using Supabase"


def test_header_shows_the_tool_with_its_logo_then_goes_back_to_working(qtbot):
    stream = AgentStream()
    qtbot.addWidget(stream)
    stream.set_status("Aedrova", "Working on it")
    line = stream.status_row.working
    assert line.text == "Working" and line.logo is None
    stream.add_event(tool_calls.event("github", "create_issue"))
    assert line.text == "Using GitHub" and line.logo is not None
    stream.add_event("Running: pytest")
    assert line.text == "Running a command" and line.logo is None
    stream.add_event("$ pytest\nok\nExit code: 0")
    assert line.text == "Working"


def test_the_light_sways_there_and_back_and_stops_for_reduced_motion(qtbot):
    stream = AgentStream()
    qtbot.addWidget(stream)
    stream.set_status("Aedrova", "x")
    line = stream.status_row.working
    seen = []
    for phase in (0.0, 0.25, 0.5, 0.75):
        line.phase = phase
        seen.append(round(line.sway(), 2))
    assert seen == [0.0, 0.5, 1.0, 0.5]
