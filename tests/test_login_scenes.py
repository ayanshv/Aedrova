"""Every sign-in picture paints without raising: an error in paintEvent takes the app down."""

from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from aedrova.desktop.login_preview import LoginPreview


def test_every_sign_in_scene_paints():
    app = QApplication.instance() or QApplication([])
    preview = LoginPreview()
    preview.resize(620, 760)
    for scene in (preview._paint_workspace, preview._paint_context, preview._paint_bud):
        image = QImage(preview.size(), QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(image)
        try:
            scene(painter)
        finally:
            while painter.isActive():
                painter.end()
    preview.deleteLater()
    app.processEvents()
