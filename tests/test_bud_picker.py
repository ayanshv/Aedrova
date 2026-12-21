import os

import pytest
from test_bud_intro import intro  # noqa: F401
from test_bud_setup import editor  # noqa: F401


def test_custom_color_survives_back_and_save(intro, qtbot):  # noqa: F811
    dialog, _, saved, *_ = intro
    flow = dialog.intro

    def capture(name):
        if folder := os.getenv("BUD_SHELL_SHOTS"):
            qtbot.wait(400)
            dialog.grab().save(f"{folder}/{name}.png")

    capture("welcome")
    flow.primary.click()
    flow.picker.tiles["designer"].click()
    flow.picker.swatches["#12C79F"].click()
    assert flow.picker.isVisible()
    capture("customize")
    flow.primary.click()
    capture("name")
    flow.back.click()
    assert dialog.color.currentData() == "#12C79F"
    flow.primary.click()
    flow.name.setText("Luna")
    flow.primary.click()
    capture("tools")
    assert saved[-1]["p_color"] == "#12C79F"
    assert saved[-1]["p_appearance"] == "designer"


def test_conversation_layout(qtbot, tmp_path):
    from test_bud_shell import open_shell

    from aedrova.desktop.bud_conversation import Message

    window, _ = open_shell(qtbot, tmp_path)
    window.resize(1280, 800)
    chat = window.bud_chat
    chat.history = [
        {"id": str(i), "role": role, "body": text}
        for i, (role, text) in enumerate(
            [
                ("assistant", "Hi, I’m your Bud."),
                (
                    "user",
                    (
                        "Can you check the project notes and tell me what we still need "
                        "before the design review?"
                    ),
                ),
                (
                    "assistant",
                    (
                        "Three things came up in the **project notes**.\n\n- **Design** — "
                        "Confirm the final color palette and typography.\n- **Content** —"
                        " Ask Maya for the two missing product photos.\n- **Scheduling** "
                        "— Pick a time for the walkthrough."
                    ),
                ),
                ("user", "Thanks. Can you put that into a short checklist?"),
                (
                    "assistant",
                    (
                        "Here’s a checklist for the review.\n\n- Confirm the palette and "
                        "typography.\n- Collect the product photos.\n- Schedule the "
                        "walkthrough."
                    ),
                ),
            ]
        )
    ]
    chat.render()
    chat.composer.editor.setPlainText("Draft a note for Maya")
    for width in (1280, 900):
        if width == 900:
            window.resize(width, 680)
            chat.toggle_rail()
        qtbot.wait(500)
        if folder := os.getenv("BUD_SHELL_SHOTS"):
            window.grab().save(f"{folder}/chat-{width}.png")
        assert chat.feed.horizontalScrollBar().maximum() == 0
        assert len(chat.feed.widget().findChildren(Message)) == 5


def test_personal_character_picker(qtbot):
    from aedrova.desktop.personal_bud import PersonalBud

    dialog = PersonalBud(
        None, dict(name="Pip", character="Nimbus", color="Jade", instructions="", capabilities={})
    )
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.swatches["Iris"].click()
    dialog.group.button(3).click()
    assert dialog.settings()["color"] == "Iris"
    assert dialog.settings()["character"] == "Pico"
    if folder := os.getenv("BUD_SHELL_SHOTS"):
        dialog.grab().save(f"{folder}/personal.png")


@pytest.mark.parametrize(("look", "color"), [("marketing", "#F5CF69"), ("designer", "#9242F5")])
def test_reactions_and_split_reader(qtbot, tmp_path, monkeypatch, look, color):
    import test_bud_shell

    from aedrova.desktop.bud_conversation import Message

    original = test_bud_shell.dot
    monkeypatch.setattr(
        test_bud_shell, "dot", lambda: dict(original(), name="Sunny", appearance=look, color=color)
    )
    window, _ = test_bud_shell.open_shell(qtbot, tmp_path)
    window.resize(1420, 900)
    chat = window.bud_chat
    chat.history = [
        dict(id="1", role="assistant", body="Are we keeping the annual price at $480?"),
        dict(id="2", role="user", body="Yes, keep it at $480."),
        dict(
            id="3",
            role="assistant",
            reply_to="2",
            body=(
                "Are the owners still solutions engineering for SSO, security "
                "for the questionnaire, and the account team for commercial "
                "approval?"
            ),
        ),
        dict(id="4", role="user", body="Yes, those owners are right.\nThanks, Sunny"),
        dict(
            id="5",
            role="assistant",
            reply_to="4",
            body=(
                "👌\nQuick update on Alder. They want 750 seats instead of 500. "
                "That brings the proposal to $360k a year. Want to walk through "
                "what’s left to close?"
            ),
        ),
        dict(
            id="6", role="user", body="Nice, show me what we still need to get this over the line."
        ),
        dict(
            id="7",
            role="assistant",
            reply_to="6",
            body=(
                "## Next steps\n\n**Validate single sign-on**\n\nConfirm access with"
                " Alder IT.\n\n**Complete security review**\n\nResolve the remaining"
                " questions with security.\n\n**Approve commercial terms**\n\n"
                "Confirm the seat count and start date with procurement."
            ),
        ),
    ]
    chat.render()
    chat.preview_action.click()
    qtbot.wait(400)
    assert chat.reader is not None
    assert "commercial terms" in chat.reader.answer.toPlainText()
    assert any(getattr(m, "badge", None) for m in chat.feed.widget().findChildren(Message))
    if folder := os.getenv("BUD_SHELL_SHOTS"):
        window.grab().save(f"{folder}/side-by-side-{look}.png")
    chat.close_reader()
    action = chat.composer.context.menu().actions()[0]
    action.trigger()
    assert chat.workspace_context.isChecked() and chat.workspace_context.isVisible()
    chat.workspace_context.setChecked(False)
    assert not action.isChecked()
    qtbot.wait(250)
    if folder := os.getenv("BUD_SHELL_SHOTS"):
        window.grab().save(f"{folder}/sunny-{look}.png")


def test_only_explicit_reactions_to_visible_questions_are_projected():
    from aedrova.desktop.bud_reactions import timeline

    rows = [
        dict(id="a", role="user", body="Great"),
        dict(id="b", role="user", body="Why?"),
        dict(id="c", role="assistant", reply_to="a", body="❤️\nThank you!"),
        dict(id="d", role="assistant", reply_to="b", body="👍 a regular sentence"),
        dict(id="e", role="assistant", reply_to="older", body="👌\nNo visible parent"),
    ]
    visible = timeline(rows)
    assert visible[0]["reaction"] == "❤️"
    assert visible[2]["body"] == "Thank you!"
    assert visible[1] == rows[1] and visible[3:] == rows[3:]
    assert "reaction" not in rows[0] and rows[2]["body"].startswith("❤️")
