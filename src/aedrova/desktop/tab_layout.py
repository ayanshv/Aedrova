"""The one layout shared by the Project, Work, Files and People tabs.

A centred column, a title with one line under it, grouped rows, and the same gaps everywhere.
"""

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from aedrova.desktop.dialogs import InsetRow, inset_group, label

COLUMN_WIDTH = 772
SIDE = 28  # the least space left of and right of the column
TOP = 24
AFTER_TITLE = 4
AFTER_HEADER = 20
BEFORE_SECTION = 24
AFTER_SECTION = 8
BEFORE_NOTE = 12


def header(column, title, subtitle):
    heading = label(title, "heading")
    column.addWidget(heading)
    column.addSpacing(AFTER_TITLE)
    line = label(subtitle, "muted", wrap=True)
    column.addWidget(line)
    column.addSpacing(AFTER_HEADER)
    return heading, line


def tab_page(title, subtitle):
    """A scrolling page and the centred column to fill."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content = QWidget()
    content.setObjectName("Chat")
    scroll.setWidget(content)
    across = QHBoxLayout(content)
    across.setContentsMargins(SIDE, TOP, SIDE, SIDE)
    across.setSpacing(0)
    panel = QWidget()
    panel.setObjectName("Chat")
    panel.setMaximumWidth(COLUMN_WIDTH)
    across.addStretch(1)
    across.addWidget(panel, 1000)  # takes the width first; the sides share what is left
    across.addStretch(1)
    column = QVBoxLayout(panel)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    header(column, title, subtitle)
    return scroll, column


def row(symbol, title, detail, action, *, primary=False):
    """A row of actions. One row on a page is primary, the thing most people came to do."""
    control = InsetRow(symbol, title, detail)
    control.setProperty("primary", primary)
    # Run after the click: an action may redraw this page, which would delete the row under it.
    control.clicked.connect(lambda: QTimer.singleShot(0, control.window(), action))
    return control


def section(column, name, rows):
    """A group of rows, named when the page has more than one."""
    if name:
        if column.count() > 4:  # something above besides the page header
            column.addSpacing(BEFORE_SECTION)
        column.addWidget(label(name, "section", wrap=True))
        column.addSpacing(AFTER_SECTION)
    column.addWidget(inset_group(rows))


def note(column, text):
    column.addSpacing(BEFORE_NOTE)
    column.addWidget(label(text, "muted", wrap=True))


class CentredPanel(QObject):
    """Keeps an existing panel's contents in the same centred column as the other tabs."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        panel.installEventFilter(self)
        self.place()

    def place(self):
        side = max(SIDE, (self.panel.width() - COLUMN_WIDTH) // 2)
        self.panel.layout().setContentsMargins(side, TOP, side, SIDE)

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self.place()
        return False
