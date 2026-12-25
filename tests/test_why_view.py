"""Every build says who asked for what, and only calls something checked when it was seen."""

import json

import pytest
from test_background_builds import configured
from test_build_run_view import ready, send
from test_past_build import built

from aedrova.agents import requests
from aedrova.agents.context import WorkspaceContext
from aedrova.agents.ledger import RunLedger
from aedrova.agents.runtime import LocalRunner
from aedrova.desktop.builds import start_background_build
from aedrova.desktop.why_list import WhyList

SAID = "Finance copies the table by hand. Can we get a CSV button?"


def context():
    lines = [
        {"channel": "c", "name": "product"},
        {
            "message": {
                "id": "m1",
                "channel_id": "c",
                "sender_id": "sam",
                "body": SAID,
                "created_at": "2026-12-24T10:00:00Z",
            }
        },
    ]
    return WorkspaceContext(
        "w", "u", frozenset({"c"}), "\n".join(json.dumps(x) for x in lines), 1, "Aedrova", "codex"
    )


def record(command, code=0, files="now"):
    return {"command": command, "exit_code": code, "output": "", "project_fingerprint": files}


def planned(*rows, task="Export reports, and keep it simple"):
    return requests.planned(context(), task, list(rows))


ROW = {"title": "A button exports the table", "source": "message:m1"}


def test_the_hidden_line_is_read_and_never_shown():
    line = requests.ASK + json.dumps([ROW])
    for text in (
        f"The plan.\n\n{line}",
        f"The plan.\n```json\n{line}\n```",
        f"The plan.\n{line}\n",
    ):
        shown, found = requests.take(text, requests.ASK)
        assert shown.strip() == "The plan." and found == [ROW]
    shown, found = requests.take(f"The plan.\n{line}\n\nSources: none cited", requests.ASK)
    assert "AEDROVA" not in shown and shown.endswith("Sources: none cited") and found == [ROW]


def test_a_broken_hidden_line_is_dropped_without_failing_the_build():
    shown, found = requests.take("Done.\nAEDROVA_RESULTS [{oops", requests.TELL)
    assert shown.strip() == "Done." and found is None
    assert requests.planned(context(), "x", {"not": "a list"}) == []
    assert requests.planned(context(), "x", ["text", {"title": ""}, None]) == []


def test_a_request_names_the_person_and_their_exact_words():
    row = planned({**ROW, "quote": "can we get a  CSV button?"})[0]
    assert row["from"] == "team" and row["person_id"] == "sam"
    assert row["where"] == "#product" and row["channel_id"] == "c" and row["message_id"] == "m1"
    assert row["quote"] == "can we get a CSV button?"


def test_words_nobody_said_are_never_shown_as_a_quote():
    row = planned({**ROW, "quote": "Make it bright pink"})[0]
    assert row["quote"] == "" and row["from"] == "team"


def test_an_invented_source_counts_as_the_agents_own_choice():
    row = planned({**ROW, "source": "message:nope", "quote": SAID})[0]
    assert row["from"] == "agent" and row["quote"] == "" and row["person_id"] == ""


def test_your_own_request_is_yours():
    row = planned({"title": "Keep it simple", "source": "request", "quote": "keep it simple"})[0]
    assert row["from"] == "you" and row["quote"] == "keep it simple"


def test_a_credential_never_reaches_the_list():
    token = "ghp_" + "a1B2" * 9
    assert planned({"title": f"Use {token}", "source": "request"}) == []


def judge(claim, records, files="now"):
    return requests.judged(planned(ROW), [{"n": 1, **claim}], records, files)[0]


def test_done_and_checked_needs_a_check_aedrova_saw_pass():
    claim = {"state": "done", "check": "pytest tests/test_csv.py"}
    seen = record("/bin/zsh -lc 'pytest tests/test_csv.py'")
    assert judge(claim, [seen])["state"] == "checked"
    assert judge(claim, [])["state"] == "unchecked"  # it says so, but nobody saw it
    assert judge(claim, [seen], files="edited since")["state"] == "unchecked"
    assert judge(claim, [seen, record(seen["command"], 1)])["state"] == "unchecked"
    assert "failed" in judge(claim, [record(seen["command"], 1)])["note"]
    assert judge({"state": "done"}, [seen])["state"] == "unchecked"


def test_a_command_that_only_looks_is_not_a_check():
    claim = {"state": "done", "check": "cat export.py"}
    assert judge(claim, [record("cat export.py")])["state"] == "unchecked"


def test_not_done_and_not_mentioned_are_said_plainly():
    assert (
        judge({"state": "not_done", "note": "Needs a finance account."}, [])["state"] == "missing"
    )
    silent = requests.judged(planned(ROW), [], [], "now")[0]
    assert silent["state"] == "unchecked" and "didn’t say" in silent["note"]


def test_the_ledger_keeps_the_list_and_drops_words_it_cannot_guard(tmp_path):
    ledger = RunLedger(tmp_path)
    run, _ = ledger.enqueue("u", "w", "task", {})
    rows = planned({**ROW, "quote": "CSV button"})
    slack = {**rows[0], "channel_id": "", "person": "Lee"}
    ledger.set_requests(run, [*rows, slack])
    kept = ledger.requests(run)
    assert kept[0]["quote"] == "CSV button"
    assert kept[1]["quote"] == "" and kept[1]["person"] == ""
    assert RunLedger(tmp_path).requests("missing") == []


def test_a_real_build_carries_the_list_from_plan_to_result(qtbot, tmp_path, monkeypatch):
    window, _, _ = configured(qtbot, tmp_path, monkeypatch)
    prompts = []

    def run(self, provider, project, prompt, *, plan):
        prompts.append(prompt)
        if plan:
            return (
                "Add hello.py. [message:requirement]\n"
                + requests.ASK
                + json.dumps(
                    [
                        {
                            "title": "Say hello",
                            "source": "message:requirement",
                            "quote": "Build hello.py",
                        },
                        {"title": "Works offline", "source": ""},
                    ]
                )
            )
        (project / "hello.py").write_text("hello = True\n")
        self.observe_command("pytest", "1 passed", 0)
        return (
            "Made hello.py.\n"
            + requests.TELL
            + json.dumps([{"n": 1, "state": "done", "check": "pytest"}, {"n": 2, "state": "done"}])
        )

    monkeypatch.setattr(LocalRunner, "run", run)
    assert start_background_build(window, "Build the greeting")
    dialog = window.build_dialog
    qtbot.waitUntil(lambda: dialog.successful_build, timeout=10000)
    assert requests.ASK.strip() in prompts[0]
    assert "1. Say hello" in prompts[1] and requests.TELL.strip() in prompts[1]
    assert "AEDROVA_" not in dialog.approved_plan + dialog.response.toPlainText()
    assert [row["state"] for row in dialog.requests] == ["checked", "unchecked"]
    page = window.build_page
    page.show_run()
    assert [row["title"] for row in page.why.rows] == ["Say hello", "Works offline"]
    assert "1 of 2 done and checked" in page.why.summary.text()
    assert "1 not checked" in page.why.summary.text()


def test_a_build_without_the_list_shows_nothing_extra(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    page = send(window, qtbot, monkeypatch)
    assert page.why.isHidden()


@pytest.mark.parametrize(
    ("row", "words"),
    [
        ({"from": "team", "person_id": "sam", "where": "#product"}, "Sam in #product"),
        ({"from": "you"}, "You, in this request"),
        ({"from": "agent"}, "Nobody said, so the agent chose this"),
    ],
)
def test_each_line_says_who_asked(qtbot, row, words):
    view = WhyList(names=lambda: {"sam": "Sam"})
    qtbot.addWidget(view)
    view.show_rows([{**requests.EMPTY, "title": "One", **row}], "working")
    assert view.lines[0].source.text() == words


def test_opening_the_source_goes_to_that_message(qtbot):
    view = WhyList(names=dict)
    qtbot.addWidget(view)
    row = {**requests.EMPTY, "title": "One", "from": "team", "where": "#product"}
    view.show_rows([{**row, "channel_id": "c", "message_id": "m1"}, row], "done")
    opened = []
    view.opened.connect(lambda channel, message: opened.append((channel, message)))
    view.lines[0].source.click()
    assert opened == [("c", "m1")] and not view.lines[1].source.isEnabled()


def test_a_past_build_keeps_its_list_only_while_you_can_see_the_channel(
    qtbot, tmp_path, monkeypatch
):
    window, queue, run = built(qtbot, tmp_path, monkeypatch)
    row = {
        **requests.EMPTY,
        "title": "Export",
        "from": "team",
        "where": "#general",
        "quote": "CSV please",
        "state": "checked",
    }
    queue.ledger.set_requests(
        run, [{**row, "channel_id": "c"}, {**row, "channel_id": "gone", "where": "#secret"}]
    )
    window.set_mode("build")
    window.build_page.run_cards[run].click()
    why = window.build_page.why
    assert not why.isHidden() and len(why.lines) == 2
    assert why.lines[0].quote.text() == "“CSV please”"
    assert why.lines[1].quote.isHidden() and "secret" not in why.lines[1].source.text()
    window.build_page.new_build.click()
    assert why.isHidden()


@pytest.mark.parametrize("phase", ["working", "done"])
def test_every_line_starts_at_the_same_edge_and_fits(qtbot, phase):
    view = WhyList(names=dict)
    qtbot.addWidget(view)
    row = {**requests.EMPTY, "from": "team", "where": "#product", "channel_id": "c"}
    row["message_id"] = "m1"
    view.show_rows(
        [
            {**row, "title": "Short", "person": "Sam", "quote": "Yes"},
            {**row, "title": "A longer thing to build " * 3, "person": "Priyadarshini " * 6},
        ],
        phase,
    )
    view.resize(300, 500)
    view.show()
    qtbot.wait(30)
    assert view.minimumSizeHint().width() <= 300
    for line in view.lines:
        assert line.mark.x() == 0 and line.title.x() == 30
        assert line.title.width() == view.width() - 30
