"""A document the agent creates becomes a PDF with a preview. Its replies never do."""

from pathlib import Path

from PySide6.QtWidgets import QDialog, QTextBrowser
from test_connected import setup

from aedrova.desktop.documents import INSTRUCTIONS, split_documents, write_pdf
from aedrova.desktop.response_actions import ACTION_PREFIX

LONG_ANSWER = "\n\n".join(f"This is part {n} of a long answer to your question." for n in range(80))
PRD = "## Problem\n\nPeople lose track of approvals.\n\n## Goal\n\n" + "Show who approved. " * 60
REPLY = (
    "I wrote the PRD. Tell me what to change.\n\n"
    "AEDROVA_DOCUMENT Approvals PRD\n" + PRD + "\nAEDROVA_END_DOCUMENT\n"
)


def archived(window, text):
    window.activity_channel = window.channel_id
    window.finish_agent_response(window.workspace_id, text)
    live = window.agent_feed.reply_row.message.text()
    window.archive_finished_agent()
    message = next(m for m in window.messages.source_messages if m.agent)
    return message, window.messages.delegate.document(message, 600), live


def test_a_long_reply_is_shown_in_full_with_no_files_offered(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    _, document, live = archived(window, LONG_ANSWER)

    for rendered in (document.toPlainText(), live):
        assert "part 79 of a long answer" in rendered
        assert "PDF" not in rendered and "Save as" not in rendered
    assert ACTION_PREFIX + "document-" not in document.toHtml() + live


def test_a_created_document_gets_a_preview_card_and_the_reply_stays_text(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    _, document, live = archived(window, REPLY)

    text = document.toPlainText()
    assert "I wrote the PRD" in text and "Approvals PRD" in text
    assert "People lose track of approvals" in text  # the preview
    assert text.count("Show who approved.") < 20  # not the whole document in the chat
    assert "AEDROVA" not in text and "AEDROVA" not in live
    for rendered in (document.toHtml(), live):
        assert ACTION_PREFIX + "document-0-pdf" in rendered
        assert ACTION_PREFIX + "document-0-preview" in rendered


def test_download_contains_the_document_and_not_the_reply(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    message, _, _ = archived(window, REPLY)
    target = tmp_path / "prd.pdf"
    offered, written, opened = [], [], []
    monkeypatch.setattr(
        "PySide6.QtWidgets.QFileDialog.getSaveFileName",
        lambda *a, **k: offered.append(a[2]) or (str(target), ""),
    )
    monkeypatch.setattr(
        "PySide6.QtGui.QDesktopServices.openUrl",
        lambda url: opened.append(str(Path(url.toLocalFile()))),  # native separators
    )
    import aedrova.desktop.documents as documents

    real = documents.safe_document
    monkeypatch.setattr(
        documents, "safe_document", lambda text: written.append(text) or real(text)
    )

    window.messages.activate_message_link(message, ACTION_PREFIX + "document-0-pdf")

    assert offered[0].endswith("Approvals PRD.pdf")
    assert target.read_bytes().startswith(b"%PDF") and opened == [str(target)]
    assert written[-1].startswith("# Approvals PRD") and "I wrote the PRD" not in written[-1]
    assert "Saved prd.pdf" in window.notice.text()


def test_preview_shows_the_whole_document(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    message, _, _ = archived(window, REPLY)

    window.messages.activate_message_link(message, ACTION_PREFIX + "document-0-preview")

    dialog = next(d for d in window.findChildren(QDialog) if d.windowTitle() == "Approvals PRD")
    shown = dialog.findChild(QTextBrowser).toPlainText()
    assert shown.count("Show who approved.") == 60 and "I wrote the PRD" not in shown
    dialog.close()


def test_a_document_still_arriving_is_held_back():
    partial = "Here it is.\n\nAEDROVA_DOCUMENT Plan\n## Step one\nStill writing"

    words, documents = split_documents(partial, streaming=True)

    assert documents == () and "Still writing" not in words
    assert "Writing “Plan”" in words
    assert split_documents("Here it is.\nAEDROVA_DOC", streaming=True)[0] == "Here it is."
    assert split_documents(partial)[1] == (("Plan", "## Step one\nStill writing"),)


def test_markers_quoted_in_code_are_only_text():
    text = "Like this:\n\n```\nAEDROVA_DOCUMENT Title\nbody\nAEDROVA_END_DOCUMENT\n```"

    assert split_documents(text) == (text, ())


def test_sources_are_numbered_in_the_pdf(qtbot, tmp_path):
    from aedrova.desktop.documents import titled

    source = "message:12345678-1234-1234-1234-123456789012"
    assert titled("Brief", f"Decided [{source}].") == "# Brief\n\nDecided [Source 1]."
    write_pdf(tmp_path / "brief.pdf", "Brief", "Text")
    assert (tmp_path / "brief.pdf").read_bytes().startswith(b"%PDF")


def test_the_agent_is_told_when_to_mark_a_document():
    assert "AEDROVA_DOCUMENT" in INSTRUCTIONS and "Never use them for an answer" in INSTRUCTIONS
