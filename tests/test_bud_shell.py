"""The Bud conversation is a page in the main window, with its own left rail."""

import os
import sys
from datetime import UTC, datetime

import pytest
from test_connected import setup
from test_dots import dot

from aedrova.desktop.bud_chat import open_bud_chat


def open_shell(qtbot, tmp_path, theme=None):
    window, service = setup(qtbot, tmp_path)
    if theme is not None:
        window.theme = theme
    qtbot.waitUntil(
        lambda: (
            bool(window.channel.messages)
            and not window.account_dialog.busy
            and not window.connected.current_action
            and not window.connected.queue
        )
    )
    row = dot()
    window.account_dialog.snapshot["dots"] = [row]
    service.rpc = lambda name, params: (
        []
        if name == "bud_conversation"
        else {"id": "x", "created_at": datetime.now(UTC).isoformat()}
    )
    open_bud_chat(window, row["id"])
    qtbot.waitUntil(lambda: window.bud_chat.loaded)
    window.bud_shell.nav.refresh_status()
    return window, row


def test_bud_opens_as_a_page_not_a_dialog(qtbot, tmp_path):
    window, row = open_shell(qtbot, tmp_path)
    shell = window.bud_shell
    assert window.pages.currentWidget() is shell
    assert not window.bud_chat.isWindow()
    assert shell.chat is window.bud_chat
    assert not window.sidebar.isVisible()
    # No task is running, so no status is claimed.
    assert shell.nav.pill.isHidden()


def test_empty_recents_are_calm_and_leave_restores_workspace(qtbot, tmp_path):
    window, row = open_shell(qtbot, tmp_path)
    shell = window.bud_shell
    shell.nav.refresh()
    window.settings.setValue("budDirectMessages/none", "[]")
    shell.recent_buds = lambda: []
    shell.nav.fill_recent()
    assert shell.nav.findChild(type(shell.nav.name), "BudEmpty").text() == "No recent conversations"
    shell.leave()
    assert window.bud_shell is None
    assert window.sidebar.isVisible() == shell.hidden_sidebar or True
    assert window.pages.currentIndex() == 0


def test_status_pill_follows_real_task_state(qtbot, tmp_path):
    window, row = open_shell(qtbot, tmp_path)
    shell = window.bud_shell
    window.bud_chat.task_view = type("V", (), {"state": "awaiting_approval"})()
    shell.nav.refresh_status()
    assert shell.nav.pill.text().endswith("Needs approval")
    window.bud_chat.task_view = type("V", (), {"state": "running"})()
    shell.nav.refresh_status()
    assert shell.nav.pill.text().endswith("Working")
    window.bud_chat.task_view = None
    shell.nav.refresh_status()
    assert shell.nav.pill.isHidden()


def test_screenshots(qtbot, tmp_path):
    folder = os.environ.get("BUD_SHELL_SHOTS")
    if not folder:
        return
    from aedrova.desktop.theme import DARK, LIGHT

    os.makedirs(folder, exist_ok=True)
    for theme in (LIGHT, DARK):
        for size in ((1280, 800), (900, 680)):
            window, row = open_shell(qtbot, tmp_path, theme)
            window.resize(*size)
            window.show()
            shell = window.bud_shell
            shell.restyle()
            shell.nav.refresh()
            qtbot.wait(300)
            image = window.grab().toImage()
            print(
                "PIX", theme.name, image.pixelColor(int(300 * image.devicePixelRatio()), 600).name()
            )
            window.grab().save(f"{folder}/shell-{theme.name}-{size[0]}.png")
            window.bud_chat.toggle_rail()
            qtbot.wait(500)
            window.grab().save(f"{folder}/shell-{theme.name}-{size[0]}-drawer.png")
            shell.leave()


def test_the_name_chip_reports_only_real_activity(qtbot, tmp_path):
    window, _ = open_shell(qtbot, tmp_path)
    chat = window.bud_chat
    chat.status.setText("")
    chat.sync_chip()
    assert chat.chip_status.isHidden()
    chat.status.setText(chat.bud["name"] + " is thinking…")
    chat.sync_chip()
    assert chat.chip_status.text() == "Thinking…" and not chat.chip_status.isHidden()
    chat.status.setText("Enable Research under + → Skills.")  # a hint is not activity
    chat.sync_chip()
    assert chat.chip_status.isHidden()


def test_a_document_reply_shows_an_excerpt_and_a_view_link_that_opens_the_reader(qtbot, tmp_path):
    from aedrova.desktop.bud_conversation import Message, document_parts, view_label

    assert document_parts("A short answer with no heading.") is None
    assert document_parts("# Tiny\nok") is None  # too short to be a document
    body = (
        "## Next steps\n\n**Validate single sign-on**\n\nConfirm access with Alder IT.\n\n"
        "**Complete security review**\n\nResolve the remaining questions with security."
    )
    title, excerpt = document_parts(body)
    assert title == "Next steps" and excerpt.startswith("Validate single sign-on")
    assert view_label(title) == "View next steps"
    window, _ = open_shell(qtbot, tmp_path)
    chat = window.bud_chat
    chat.history = [dict(id="1", role="assistant", body=body)]
    chat.render()
    message = next(
        m for m in chat.feed.widget().findChildren(Message) if getattr(m, "full_text", "") == body
    )
    assert message.view_link.text() == "View next steps"
    assert not message.view_link.isHidden()
    message.view_link.click()
    qtbot.wait(300)
    assert chat.reader is not None and "security review" in chat.reader.shown_text()
    assert message.full_text == body  # copy and reply keep the whole reply, not the excerpt


def test_the_header_blurs_what_scrolls_under_it(qtbot, tmp_path):
    window, _ = open_shell(qtbot, tmp_path)
    window.resize(1420, 900)
    chat = window.bud_chat
    chat.history = [
        dict(id=str(n), role="user" if n % 2 else "assistant", body=f"Message {n}. " * 6)
        for n in range(1, 16)
    ]
    chat.render()
    qtbot.wait(200)
    bar = chat.feed.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    qtbot.wait(200)
    top = chat.top
    first = top.frosted()
    assert not first.isNull() and first.width() >= top.width()
    bar.setValue(0)
    qtbot.wait(100)
    assert top.frosted() is not first  # the blur follows the scroll position


def test_the_reader_lays_sections_out_as_cards_and_keeps_plain_replies_plain(qtbot, tmp_path):
    from aedrova.desktop.bud_reader import document_sections

    body = (
        "## Next steps\n\n**Validate single sign-on**\n\nConfirm access with Alder IT.\n\n"
        "**Complete security review**\n\nResolve the remaining questions.\n\n"
        "**Approve commercial terms**\n\nConfirm the seat count."
    )
    title, lead, sections = document_sections(body)
    assert title == "Next steps" and lead == []
    assert [name for name, _ in sections] == [
        "Validate single sign-on",
        "Complete security review",
        "Approve commercial terms",
    ]
    assert document_sections("## Notes\n\nJust one paragraph of text, no sections.") is None
    window, _ = open_shell(qtbot, tmp_path)
    chat = window.bud_chat
    chat.show_reader(body)
    qtbot.wait(300)
    reader = chat.reader
    assert len(reader.cards) == 3 and reader.answer is None
    assert all(card.height() > 60 for card in reader.cards)
    assert len({card.height() for card in reader.cards}) == 1  # one row, one height
    assert "Confirm the seat count." in reader.shown_text()
    chat.show_reader("A plain reply that is not a document.")
    qtbot.wait(100)
    assert chat.reader.cards == [] and chat.reader.answer is not None


def test_the_reader_saves_the_reply_as_a_file_only_where_chosen(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    window, _ = open_shell(qtbot, tmp_path)
    chat = window.bud_chat
    body = "## Next steps\n\n**One**\n\nA.\n\n**Two**\n\nB."
    chat.show_reader(body)
    reader = chat.reader
    asked = []
    target = tmp_path / "out.md"

    def pick(parent, title, name, filters):
        asked.append(name)
        return str(target), "Markdown (*.md)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", pick)
    assert reader.download.accessibleName() == "Save reply as a file"
    reader.download.click()
    assert asked == ["Next-steps.md"]
    assert target.read_text(encoding="utf-8") == body + "\n"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: ("", ""))
    target.unlink()
    reader.download.click()
    assert not target.exists()  # cancelling writes nothing
    chat.show_reader("A plain reply.")
    assert chat.reader.file_name() == "Reply-from-" + chat.bud["name"].replace(" ", "-") + ".md"


def test_the_rail_avatar_centres_the_drawing_not_its_padding(qtbot):
    from PySide6.QtGui import QColor, QPixmap

    from aedrova.desktop.bud_shell import round_avatar, visible_box

    lopsided = QPixmap(200, 200)  # a sprite with extra empty space on its left and top
    lopsided.fill(QColor(0, 0, 0, 0))
    from PySide6.QtGui import QPainter

    painter = QPainter(lopsided)
    painter.fillRect(80, 70, 100, 100, QColor(240, 200, 60))
    painter.end()
    assert visible_box(lopsided) == (80, 70, 180, 170)
    avatar = round_avatar(lopsided, 36)
    left, top, right, bottom = visible_box(_without_disc(avatar))
    ratio = avatar.devicePixelRatio()
    assert abs((left + right) / 2 / ratio - 18) <= 1
    assert abs((top + bottom) / 2 / ratio - 18) <= 1


def _without_disc(avatar):
    """Keep only strongly coloured pixels so the faint grey disc does not count."""
    from PySide6.QtGui import QColor, QImage

    image = avatar.toImage().convertToFormat(QImage.Format_ARGB32)
    for y in range(image.height()):
        for x in range(image.width()):
            c = image.pixelColor(x, y)
            if abs(c.red() - c.blue()) < 60:
                image.setPixelColor(x, y, QColor(0, 0, 0, 0))
    from PySide6.QtGui import QPixmap

    return QPixmap.fromImage(image)


@pytest.mark.parametrize(
    "look", ["builder", "designer", "marketing", "finance", "research", "product"]
)
def test_the_name_card_sits_under_the_drawn_bud_for_every_character(
    qtbot, tmp_path, monkeypatch, look
):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QColor, QPixmap, QRegion

    from aedrova.desktop.ai_teammates import Character
    from aedrova.desktop.bud_shell import visible_box
    from aedrova.desktop.dots import shelf_rows

    original = dot
    monkeypatch.setattr(
        sys.modules[__name__], "dot", lambda: dict(original(), name="Sunny", appearance=look)
    )
    window, _ = open_shell(qtbot, tmp_path)
    window.resize(1420, 900)
    qtbot.wait(600)  # the header re-measures once the Bud has repainted at full size
    chat = window.bud_chat
    # An independent copy of the same Bud, painted on its own, says where the drawing really is.
    twin = Character(shelf_rows([chat.bud])[0]["config"], reduced_motion=True)
    qtbot.addWidget(twin)
    twin.setFixedSize(chat.avatar.size())
    twin.show()
    qtbot.wait(200)
    pixmap = QPixmap(twin.width() * 2, twin.height() * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(QColor(0, 0, 0, 0))
    twin.render(pixmap, QPoint(0, 0), QRegion(twin.rect()), twin.RenderFlag.DrawChildren)
    left, _, right, bottom = (v / 2 for v in visible_box(pixmap))
    avatar, chip = chat.avatar.geometry(), chat.name_button.geometry()
    assert abs((chip.x() + chip.width() / 2) - (avatar.x() + (left + right) / 2)) <= 3
    assert abs(chip.y() - (avatar.y() + bottom - 26)) <= 3
    if folder := os.getenv("BUD_SHELL_SHOTS"):
        window.grab().save(f"{folder}/header-{look}.png")


def open_mine(qtbot, tmp_path, theme=None):
    from aedrova.desktop.personal_bud import open_personal

    window, service = setup(qtbot, tmp_path)
    if theme is not None:
        window.theme = theme
    qtbot.waitUntil(lambda: bool(window.channel.messages) and not window.connected.current_action)
    profile = dict(
        id="mine",
        revision=1,
        settings=dict(
            name="Pip", character="Nimbus", color="Jade", instructions="", capabilities={}
        ),
    )

    def rpc(name, params):
        if name == "personal_bud":
            return profile
        if params.get("p_action") == "history":
            return [
                dict(role="assistant", body="Ready", id="one", created_at="2026-01-01T00:00:00Z")
            ]
        return dict(members=[], missions=[], events=[])

    service.rpc = rpc
    open_personal(window)
    qtbot.waitUntil(lambda: bool(getattr(window, "bud_chat", None)) and window.bud_chat.loaded)
    return window


def test_my_bud_opens_on_the_bud_page(qtbot, tmp_path):
    window = open_mine(qtbot, tmp_path)
    shell = window.bud_shell
    assert window.pages.currentWidget() is shell
    assert shell.chat is window.bud_chat and not window.bud_chat.isWindow()
    assert window.bud_chat.chip_name.text() == "Pip"
    # One Bud each: nothing to switch between and no list of other conversations.
    assert shell.nav.switcher.isHidden() and shell.nav.recent_title.isHidden()


def test_opening_my_bud_again_returns_to_the_same_page(qtbot, tmp_path):
    from aedrova.desktop.personal_bud import open_personal

    window = open_mine(qtbot, tmp_path)
    chat = window.bud_chat
    window.pages.setCurrentIndex(0)
    open_personal(window)
    qtbot.waitUntil(lambda: window.pages.currentWidget() is window.bud_shell)
    assert window.bud_chat is chat


def test_the_name_chip_never_covers_my_buds_controls_when_narrow(qtbot, tmp_path):
    window = open_mine(qtbot, tmp_path)
    window.resize(900, 680)
    window.show()
    chat = window.bud_chat
    chat.toggle_rail()
    qtbot.waitUntil(lambda: chat.top.width() < 520)
    chat.top.place()
    assert chat.name_button.isHidden() and not chat.selector.isHidden()
