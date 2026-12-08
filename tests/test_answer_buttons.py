"""Every question the agent asks can be answered with a button or in the person's own words."""

import pytest
from PySide6.QtWidgets import QLineEdit

from aedrova.desktop.agent_components import ChoiceCard, PromptCard
from aedrova.desktop.response_actions import closing_question, response_parts

# The build report from the owner's screenshot, 2026-11-29.
REPORT = """Understood. I can implement this now in the current project root.

Before I start coding, I need one quick confirmation so I build the right thing first:

Do you want a **web app MVP** with:

- a simple chat-like UI,
- an input for math problems,

using a local Node/JS stack in this folder?

## Recorded command results

No command results were recorded."""


def test_a_build_report_that_asks_for_confirmation_offers_buttons():
    body, options = response_parts(REPORT)

    assert options == ("Yes, go ahead", "No, change something")
    assert body == REPORT  # nothing the agent wrote is removed
    assert "using a local Node/JS stack" in closing_question(REPORT)


@pytest.mark.parametrize(
    "text",
    [
        "Done. I added the calculator and the tests pass.",
        "I fixed it. Let me know if you want anything else.",
        "The fix is in. Would you like to know more? I can explain any time.",
        "Why did it fail? The path was wrong, and it is fixed now.",
        "Run this:\n\n```\nread -p 'Do you want to continue?'\n```",
        "Here is the plan.\n\n```\nShould I proceed?\n```\n\nIt is ready.",
    ],
)
def test_endings_that_do_not_ask_for_a_decision_grow_no_buttons(text):
    assert response_parts(text)[1] == ()
    assert closing_question(text) == ""


def test_an_either_or_question_does_not_offer_a_meaningless_yes():
    text = "I can do either.\n\nShould I use Python or JavaScript?"

    assert response_parts(text)[1] == ("You choose the best option", "Explain the difference")


@pytest.mark.parametrize(
    "text",
    [
        "Plan ready. Do you want me to start building now?",
        "One thing first: would you like the answer hidden until the student tries?",
    ],
)
def test_other_decision_questions_get_buttons(text):
    assert response_parts(text)[1] == ("Yes, go ahead", "No, change something")


def test_marked_options_still_win_over_the_fallback():
    text = 'Which stack?\nAEDROVA_CHOICES ["Build it in React","Build it in plain HTML"]'

    assert response_parts(text)[1] == ("Build it in React", "Build it in plain HTML")
    assert closing_question(text) == "Which stack?"


def test_builds_are_told_to_mark_their_questions():
    from aedrova.agents.runtime import instructions

    prompt = instructions("task", "context.jsonl", plan=False, approved_plan="plan")

    assert "AEDROVA_CHOICES" in prompt and "yes or no" in prompt


def test_every_planning_choice_also_takes_a_typed_answer(qtbot):
    card = PromptCard(
        {
            "title": "How should it look?",
            "fields": [
                {"label": "Style", "type": "single", "required": True, "options": ["A", "B"]},
                {"label": "Extras", "type": "multiple", "required": True, "options": ["C", "D"]},
            ],
        }
    )
    qtbot.addWidget(card)
    boxes = card.findChildren(QLineEdit)
    assert [b.placeholderText() for b in boxes] == ["Or type your own"] * 2

    card.inputs[0][2][0].click()  # pick A, then change your mind and type
    boxes[0].setText("something else")
    card.inputs[1][2][0].setChecked(True)
    boxes[1].setText("and a graph")

    assert card.answers() == [
        {"label": "Style", "answer": "something else"},
        {"label": "Extras", "answer": ["C", "and a graph"]},
    ]


def test_the_choice_card_always_has_a_box_for_your_own_answer(qtbot):
    card = ChoiceCard(("Yes, go ahead", "No, change something"))
    qtbot.addWidget(card)

    assert card.input.placeholderText() and card.send_button.text() == "Send"


def test_the_answer_is_sent_with_the_question_it_answers(qtbot, tmp_path, monkeypatch):
    from test_connected import setup

    window, _ = setup(qtbot, tmp_path)
    sent = []
    monkeypatch.setattr(window, "send_message", sent.append)
    question = "using a local Node/JS stack in this folder?"

    window.send_agent_choice("Aedrova", "Yes, go ahead", False, question)
    window.send_agent_choice("Aedrova", "use Python", True, question)
    window.send_agent_choice("Aedrova", "Build it in React", False)

    assert sent == [
        f'@Aedrova In answer to your question "{question}": Yes, go ahead',
        f'@Aedrova In answer to your question "{question}": use Python',
        "@Aedrova Please continue with this option: Build it in React",
    ]


def test_answering_a_question_never_starts_another_new_project(qtbot, tmp_path, monkeypatch):
    from test_connected import setup

    from aedrova.desktop.projects import binding, save_binding

    window, _ = setup(qtbot, tmp_path)
    existing = tmp_path / "the project"
    existing.mkdir()
    save_binding(window, {"folder": str(existing), "provider": "codex", "background_build": True})
    monkeypatch.setattr("aedrova.desktop.builds.start_background_build", lambda *a, **k: True)
    answer = 'In answer to your question "Build the web app here?": Yes, go ahead'

    assert window._begin_build(answer, answer, None, new=True)
    assert binding(window)["folder"] == str(existing)
