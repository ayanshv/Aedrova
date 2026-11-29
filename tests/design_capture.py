"""Screenshots for docs/design-review, with test data only. Run it by name:

    AEDROVA_CAPTURE=docs/design-review/2026-11-29/after \
        QT_QPA_PLATFORM=cocoa uv run pytest -q tests/design_capture.py

The name does not start with test_, so the ordinary test run leaves it alone.
"""

import os
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from test_connected import setup


def test_capture(qtbot, tmp_path):
    folder = os.environ.get("AEDROVA_CAPTURE")
    if not folder:
        pytest.skip("Set AEDROVA_CAPTURE to the folder for the screenshots.")
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)

    from aedrova.desktop.preferences import SettingsDialog
    from aedrova.desktop.projects import open_project

    window, _ = setup(qtbot, tmp_path)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.set_reduced_motion(True)
    window.resize(1440, 900)
    window.show()
    qtbot.wait(700)
    window.backdrop.may_drift = lambda: False

    def shot(name, widget):
        qtbot.wait(400)
        image = widget.grab()
        image = image.scaledToWidth(
            min(1200, widget.width() * 2), Qt.TransformationMode.SmoothTransformation
        )
        image.save(str(out / f"{name}.png"))

    shot("01-conversation-empty", window)
    for index, name in enumerate(("05-project", "06-work", "07-files"), 1):
        window.select_tab(index)
        shot(name, window)
    window.select_tab(0)
    for name, dialog in (
        ("10-settings", SettingsDialog(window)),
        ("15-project-settings", open_project(window)),
    ):
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        shot(name, dialog)
        dialog.close()
