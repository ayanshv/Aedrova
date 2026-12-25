"""Qt draws square corners when a radius is more than half a control's height."""

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from aedrova.desktop.theme import LIGHT, stylesheet


@pytest.mark.parametrize(
    ("name", "height"),
    [("ViewToggle", 30), ("CopyLink", 29), ("BudConnectAction", 29), ("FollowSwitch", 22)],
)
def test_small_controls_keep_rounded_corners(name, height):
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    host.setStyleSheet(stylesheet(LIGHT))
    control = QPushButton("Ag")
    control.setObjectName(name)
    control.setCheckable(True)
    control.setChecked(True)
    QVBoxLayout(host).addWidget(control)
    control.ensurePolished()
    control.setFixedSize(120, height)
    image = QImage(120, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#00ff00"))
    control.render(image, QPoint(), renderFlags=QWidget.RenderFlag(0))
    assert image.pixelColor(1, 1) == QColor("#00ff00")  # nothing painted in the very corner
    app.processEvents()
