"""Grouped settings rows: a title and one muted line on the left, the control on the right.

The same rows the concept's Settings and Profile screens use. A group is one soft card; rows
inside it are divided by hairlines drawn by the group's stylesheet.
"""

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget


class ValueRow(QWidget):
    """One row: words on the left, a control (field, button, switch, picker) on the right."""

    def __init__(self, title, detail="", control=None):
        super().__init__()
        self.setObjectName("ValueRow")
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(16)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("ValueTitle")
        words.addWidget(self.title)
        self.detail = QLabel(detail)
        self.detail.setProperty("role", "muted")
        self.detail.setWordWrap(True)
        self.detail.setVisible(bool(detail))
        words.addWidget(self.detail)
        row.addLayout(words, 1)
        if control is not None:
            row.addWidget(control)
        self.control = control


def row_group(rows):
    """A soft rounded card holding the rows, with a hairline between each pair."""
    card = QFrame()
    card.setObjectName("ValueGroup")
    column = QVBoxLayout(card)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    for index, row in enumerate(rows):
        if index:
            line = QFrame()
            line.setObjectName("ValueLine")
            line.setFixedHeight(1)
            column.addWidget(line)
        column.addWidget(row)
    return card
