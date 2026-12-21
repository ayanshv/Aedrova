"""The Bud profile rail shows only what its source holds, with honest empty and failed states."""

from datetime import UTC, datetime

from test_bud_chat import ready_chat

from aedrova.desktop import bud_conversation as companion
from aedrova.desktop.bud_rail import BudRail, activity_item, grouped, timeline

NOW = datetime(2026, 12, 20, 15, 0, tzinfo=UTC).astimezone()


def task(i, state="completed", created="2026-12-20T14:00:00Z", **more):
    return {
        "id": f"t{i}",
        "title": f"Synthetic task {i}",
        "state": state,
        "created": created,
        "request": "Synthetic request text for the task",
        **more,
    }


class Source:
    connections = [
        {"name": "GitHub · synthetic/repo", "state": "Connected"},
        {"name": "Notion · Roadmap", "state": "Needs reconnecting"},
    ]

    def __init__(self, tasks=None, fail=False, can_edit=True):
        self.tasks, self.fail, self.can_edit, self.saved = tasks or [], fail, can_edit, []
        self.text = ""

    def activity(self):
        if self.fail:
            raise RuntimeError("down")
        return self.tasks

    def detail(self, item_id):
        return {
            "task": next(t for t in self.tasks if t["id"] == item_id),
            "steps": [
                {
                    "seq": 1,
                    "state": "done",
                    "summary": "Read the synthetic brief",
                    "finished": "2026-12-20T14:05:00Z",
                }
            ],
        }

    def profile(self):
        return {"text": self.text, "style": "ask_consequential", "can_edit": self.can_edit}

    def save_profile(self, text):
        if self.fail:
            raise RuntimeError("down")
        self.saved.append(text)
        return {"text": text, "style": "ask_consequential", "can_edit": True}


def rail_for(qtbot, tmp_path, source):
    window, service, dialog, history, calls = ready_chat(qtbot, tmp_path)
    rail = BudRail(dialog, source)
    qtbot.addWidget(rail)
    rail.show()
    return dialog, rail


def texts(layout):
    from PySide6.QtWidgets import QLabel

    out = []
    for i in range(layout.count()):
        w = layout.itemAt(i).widget()
        if w:
            out += [lbl.text() for lbl in w.findChildren(QLabel)] + (
                [w.text()] if isinstance(w, QLabel) else []
            )
    return out


def test_states_and_grouping():
    assert activity_item(task(1, "running"))["kind"] == "working"
    assert activity_item(task(1, "failed", error="Boom"))["status"].startswith("Couldn’t finish")
    assert activity_item(task(1, "cancelled"))["kind"] == "stopped"
    older = task(2, created="2026-12-18T10:00:00Z")
    groups = grouped([activity_item(older), activity_item(task(1))], NOW)
    assert [name for name, _ in groups][-1] != groups[0][0]
    steps = timeline({"task": task(1), "steps": [{"state": "done", "summary": "Did it"}]})
    assert [s[1] for s in steps][0] == "Task started" and steps[-1][1] == "Done"


def test_activity_rows_detail_and_back(qtbot, tmp_path):
    dialog, rail = rail_for(
        qtbot, tmp_path, Source([task(1), task(2, "failed", error="No access")])
    )
    qtbot.waitUntil(lambda: rail.activity_state == "ready")
    shown = texts(rail.activity_rows)
    assert "Synthetic task 1" in shown and any("Couldn’t finish" in t for t in shown)
    rail.open_item(rail.items[0])
    qtbot.waitUntil(lambda: any("Read the synthetic brief" in t for t in texts(rail.detail_rows)))
    assert not rail.back.isHidden()
    rail.back.click()
    assert rail.activity_pages.currentIndex() == 0 and rail.back.isHidden()


def test_empty_and_failed_activity_and_files(qtbot, tmp_path):
    dialog, rail = rail_for(qtbot, tmp_path, Source([]))
    qtbot.waitUntil(lambda: rail.activity_state == "empty")
    assert "No activity yet" in texts(rail.activity_rows)
    rail.open_tab("Files")
    assert "No files yet" in [
        w.text() for w in rail.pages.currentWidget().findChildren(type(rail.heading))
    ]
    dialog2, failed = rail_for(qtbot, tmp_path, Source(fail=True))
    qtbot.waitUntil(lambda: failed.activity_state == "error")
    assert "Couldn’t load activity." in texts(failed.activity_rows)


def test_customize_instructions_save_and_failure(qtbot, tmp_path):
    source = Source()
    dialog, rail = rail_for(qtbot, tmp_path, source)
    rail.open_tab("Customize")
    qtbot.waitUntil(lambda: rail.loaded["customize"])
    shown = texts(rail.custom_rows)
    assert "Connected" in shown and "Needs reconnecting" in shown
    rail.edit_instructions()
    rail.editor.setPlainText("x" * 601)
    assert not rail.save.isEnabled() and rail.count.text() == "601 / 600"
    rail.editor.setPlainText("Keep the release on track.")
    rail.save.click()
    qtbot.waitUntil(lambda: source.saved == ["Keep the release on track."])
    qtbot.waitUntil(lambda: rail.custom_pages.currentIndex() == 0)
    source.fail = True
    rail.edit_instructions()
    rail.editor.setPlainText("Second draft")
    rail.save.click()
    qtbot.waitUntil(lambda: "kept" in rail.instruction_status.text())
    assert rail.editor.toPlainText() == "Second draft"


def test_read_only_and_unsupported_profile(qtbot, tmp_path):
    dialog, rail = rail_for(qtbot, tmp_path, Source(can_edit=False))
    rail.open_tab("Customize")
    qtbot.waitUntil(lambda: rail.loaded["customize"])
    assert any("owners and admins" in t for t in texts(rail.custom_rows))
    source = Source()
    source.profile = lambda: None
    dialog, rail = rail_for(qtbot, tmp_path, source)
    rail.open_tab("Customize")
    qtbot.waitUntil(lambda: rail.loaded["customize"])
    assert any("aren’t available" in t for t in texts(rail.custom_rows))


def test_chat_keeps_conversation_visible_and_closes(qtbot, tmp_path):
    window, service, dialog, history, calls = ready_chat(qtbot, tmp_path)
    dialog.show()
    before = dialog.main.width()
    dialog.toggle_rail()
    assert dialog.rail is not None and dialog.rail_action.isChecked()
    assert dialog.main.width() >= before - 4
    dialog.toggle_rail()
    assert dialog.rail is None and not dialog.rail_action.isChecked()


def test_separator_and_new_divider():
    now = datetime.now().astimezone()
    assert companion.separator(now, None).text() == "Today"
    assert companion.separator(now, now) is None
    assert companion.new_divider().accessibleName() == "New messages"


def test_reply_quotes_into_composer(qtbot, tmp_path):
    from datetime import UTC, datetime

    window, service, dialog, history, calls = ready_chat(qtbot, tmp_path)
    now = datetime.now(UTC).isoformat()
    dialog.history = [
        {"id": "1", "role": "assistant", "body": "Synthetic reply text", "created_at": now}
    ]
    dialog.render()
    message = next(
        dialog.rows.itemAt(i).widget()
        for i in range(dialog.rows.count())
        if type(dialog.rows.itemAt(i).widget()).__name__ == "Message"
    )
    message.reply.click()
    assert dialog.composer.editor.toPlainText().startswith("> Synthetic reply text")


def test_character_editor_saves_through_service_and_keeps_draft_on_failure(qtbot, tmp_path):
    from aedrova.desktop.bud_character import CharacterEditor

    window, service, dialog, history, calls = ready_chat(qtbot, tmp_path)
    dialog.bud.update(instructions="keep", role="Builder")
    sent = []
    service.save_bud = lambda params: sent.append(params) or {"id": params["p_id"], "version": 2}
    editor = CharacterEditor(dialog)
    qtbot.addWidget(editor)
    assert not editor.save.isEnabled()
    editor.name.setText("Orbit")
    editor.choose_look("designer")
    editor.choose_color("#E85D9B")
    assert editor.save.isEnabled()
    saved = []
    editor.saved.connect(saved.append)
    editor.save.click()
    qtbot.waitUntil(lambda: bool(saved))
    assert sent[0]["p_name"] == "Orbit" and sent[0]["p_appearance"] == "designer"
    assert sent[0]["p_instructions"] == "keep" and sent[0]["p_version"] == dialog.bud["version"]

    def broken(params):
        raise RuntimeError("down")

    service.save_bud = broken
    editor.name.setText("Orbit2")
    editor.save.click()
    qtbot.waitUntil(lambda: "kept" in editor.note.text())
    assert editor.name.text() == "Orbit2"
    editor.name.setText("!bad")
    assert not editor.save.isEnabled()


def test_apply_character_updates_open_chat(qtbot, tmp_path):
    window, service, dialog, history, calls = ready_chat(qtbot, tmp_path)
    window.account_dialog.refresh = lambda: None
    dialog.apply_character(
        {"p_name": "Orbit", "p_color": "#E85D9B", "p_appearance": "designer", "version": 5}
    )
    assert dialog.bud["name"] == "Orbit" and dialog.bud["version"] == 5
    assert dialog.name_button.text().startswith("Orbit")
