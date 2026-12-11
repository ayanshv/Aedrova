"""The sign-in stage keeps its messages beside the form and gives way on narrow windows."""

from PySide6.QtCore import QPointF, QSettings
from PySide6.QtGui import QEnterEvent
from PySide6.QtWidgets import QApplication

from aedrova.desktop.account import AccountDialog
from aedrova.desktop.login_preview import SLIDES


def dialog(qtbot, tmp_path):
    widget = AccountDialog(
        settings=QSettings(str(tmp_path / "account.ini"), QSettings.Format.IniFormat)
    )
    qtbot.addWidget(widget)
    widget.resize(1120, 820)
    widget.show()
    return widget


def test_sign_in_messages_sit_under_the_form_and_return_to_the_page_header(qtbot, tmp_path):
    widget = dialog(qtbot, tmp_path)
    assert widget.property("loginStage") is True
    assert not widget.close_button.isVisible()
    widget.status.setText("Continue with Google in your browser.")
    assert widget.login_status_slot.indexOf(widget.status) >= 0
    assert widget.status.isVisible()

    widget.pages.setCurrentIndex(4)
    assert widget.property("loginStage") is False
    assert widget.login_status_slot.indexOf(widget.status) < 0
    assert widget.login_status_slot.indexOf(widget.cancel_login) < 0
    assert widget.layout().indexOf(widget.status) == 1

    widget.pages.setCurrentIndex(0)
    assert widget.login_status_slot.indexOf(widget.status) >= 0


def test_the_product_panel_steps_aside_on_a_narrow_window(qtbot, tmp_path):
    widget = dialog(qtbot, tmp_path)
    qtbot.waitUntil(lambda: widget.login_preview.isVisible())
    widget.resize(700, 600)
    qtbot.waitUntil(lambda: not widget.login_preview.isVisible())
    assert widget.email_input.isVisible() and widget.google_button.isVisible()


def test_headlines_rotate_and_a_dot_picks_one(qtbot, tmp_path):
    widget = dialog(qtbot, tmp_path)
    preview = widget.login_preview
    qtbot.waitUntil(preview.isVisible)
    assert preview.timer.isActive()
    preview.show_slide(len(SLIDES))  # wraps around to the first
    assert preview.slide == 0
    preview.show_slide(2)
    assert preview.slide == 2
    widget.pages.setCurrentIndex(4)
    qtbot.waitUntil(lambda: not preview.timer.isActive())


def test_login_slides_autoplay_even_with_the_pointer_over_them(qtbot, tmp_path):
    preview = dialog(qtbot, tmp_path).login_preview
    preview.timer.setInterval(30)
    point = QPointF(10, 10)
    QApplication.sendEvent(preview, QEnterEvent(point, point, point))
    qtbot.waitUntil(lambda: preview.slide != 0)


def test_sign_in_button_keeps_its_words_in_every_mode(qtbot, tmp_path):
    widget = dialog(qtbot, tmp_path)
    assert widget.email_submit.text() == "Sign in"
    assert widget.login_field_labels[widget.email_input].text() == "Email"
    widget.set_email_mode("signup")
    assert widget.email_submit.text() == "Sign up"
    assert widget.email_toggle.text() == "Back to sign in"
    assert not widget.apple_button.icon().isNull()


def test_each_headline_brings_its_own_picture(qtbot, tmp_path):
    widget = dialog(tmp_path=tmp_path, qtbot=qtbot)
    preview = widget.login_preview
    qtbot.waitUntil(preview.isVisible)
    pictures = []
    for index in range(len(SLIDES)):
        preview.previous = preview.slide = index
        preview.progress = 1.0
        image = preview.grab().toImage()
        # Sample the lower half, where the pictures sit; the headline area differs anyway.
        pictures.append(image.copy(0, image.height() // 2, image.width(), image.height() // 2))
    assert pictures[0] != pictures[1] != pictures[2] != pictures[0]


def test_the_old_picture_has_gone_before_the_new_one_arrives(qtbot, tmp_path):
    widget = dialog(qtbot, tmp_path)
    preview = widget.login_preview
    preview.previous, preview.slide = 0, 1
    preview.progress = 0.3
    (_, leaving), (_, arriving) = preview._phases()
    assert leaving < 0.2 and arriving == 0
    preview.progress = 1.0
    assert preview._phases()[0][1] == 0 and preview._phases()[1][1] == 1
