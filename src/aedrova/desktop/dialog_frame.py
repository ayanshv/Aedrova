"""The one frame the everyday dialogs share, and Mac sheets for short tasks.

A heading, one muted line under it, the same margins, and actions along the bottom with
the main one last, on the right.
"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QWidget

from aedrova.desktop.design_system import FlowActions
from aedrova.desktop.dialogs import label

MARGIN = 28
GAP = 14
BUTTON_HEIGHT = 36


def frame(layout):
    layout.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
    layout.setSpacing(GAP)


def heading(layout, title, subtitle=""):
    top = label(title, "heading", wrap=True)
    layout.addWidget(top)
    line = label(subtitle, "muted", wrap=True)
    line.setVisible(bool(subtitle))
    layout.addWidget(line)
    return top, line


def actions(*controls):
    """A bottom row that wraps when narrow. Pass the main action last."""
    row = FlowActions(align_right=True)
    for control in controls:
        control.setMinimumHeight(BUTTON_HEIGHT)
        row.addWidget(control)
    return row


def sheet(dialog):
    """On a Mac, attach a short task to its window. Elsewhere it stays an ordinary dialog."""
    parent = dialog.parentWidget()
    # Qt's own method, not `parent.window()`: some dialogs keep the app window in an attribute
    # named `window`, which hides the method and made Apply to project do nothing.
    if sys.platform == "darwin" and parent is not None and QWidget.window(parent).isVisible():
        dialog.setWindowModality(Qt.WindowModality.WindowModal)


def show_through(scroll, content):
    """A scrolling dialog body that sits on the dialog's own background, with no inner box."""
    scroll.setWidget(content)  # this switches background filling on, so switch it off after
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.viewport().setAutoFillBackground(False)
    content.setAutoFillBackground(False)
    scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

