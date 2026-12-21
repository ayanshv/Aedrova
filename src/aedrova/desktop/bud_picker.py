"""Workspace Bud appearance picker. Choices use the existing profile fields."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QToolButton,
    QVBoxLayout,
)

from aedrova.desktop.bud_art import LABELS, LOOKS, sprite
from aedrova.desktop.bud_shell import tokens

SWATCHES = (
    ("Rose", "#E75BA6"),
    ("Orchid", "#CD4CD7"),
    ("Violet", "#9242F5"),
    ("Blue", "#496EF4"),
    ("Sky", "#14B7EC"),
    ("Mint", "#12C79F"),
    ("Lime", "#B9E315"),
    ("Gold", "#F8C93E"),
    ("Coral", "#F97065"),
)


class BudPicker(QFrame):
    def __init__(self, flow):
        super().__init__()
        self.flow = flow
        self.setObjectName("Picker")
        dark = flow.dialog.theme.name == "dark"
        t = tokens(dark)
        ink, bg, line = t["text"], t["canvas"], t["line"]
        panel = "#2D2D2D" if dark else "#F5F5F5"
        self.setStyleSheet(f"""
            QFrame#Picker {{background:{bg};border:1px solid {line};border-radius:22px;}}
            QFrame#Preview {{background:{panel};border-top-right-radius:21px;
                border-bottom-right-radius:21px;border-left:1px solid {line};}}
            QLabel {{background:transparent;color:{ink};font-size:14px;}}
            QLabel#Title {{font-size:23px;font-weight:650;}}
            QLineEdit#Identity {{font-size:30px;font-weight:650;background:transparent;
                color:{ink};border:1px solid transparent;border-radius:8px;padding:4px;}}
            QLineEdit#Identity:hover, QLineEdit#Identity:focus {{background:{t["hover"]};}}
            QLabel#Detail {{color:{t["muted"]};font-size:13px;}}
            QToolButton {{background:transparent;border:2px solid transparent;border-radius:16px;}}
            QToolButton:hover {{background:{t["hover"]};}}
            QToolButton:focus {{background:{t["hover"]};}}
            QToolButton:checked {{border-color:{ink};}}
        """)
        split = QHBoxLayout(self)
        split.setContentsMargins(1, 1, 1, 1)
        split.setSpacing(0)
        choices = QVBoxLayout()
        choices.setContentsMargins(24, 22, 24, 24)
        choices.setSpacing(14)
        split.addLayout(choices, 3)
        title = QLabel("Customize your Bud")
        title.setObjectName("Title")
        choices.addWidget(title)
        choices.addWidget(QLabel("Characters"))
        grid = QGridLayout()
        self.tiles = {}
        for i, (look, name) in enumerate(zip(LOOKS, LABELS, strict=True)):
            tile = QToolButton()
            tile.setAccessibleName(name)
            tile.setToolTip(name)
            tile.setCheckable(True)
            tile.setCursor(Qt.PointingHandCursor)
            tile.setFixedSize(88, 88)
            tile.setIconSize(QSize(74, 74))
            tile.setIcon(QIcon(sprite(look)))
            tile.clicked.connect(lambda _, key=look: flow.pick(key))
            grid.addWidget(tile, i // 3, i % 3, Qt.AlignCenter)
            self.tiles[look] = tile
        choices.addLayout(grid, 1)
        choices.addWidget(QLabel("Color"))
        palette = QHBoxLayout()
        palette.setSpacing(3)
        choices.addLayout(palette)
        self.swatches = {}
        for name, color in SWATCHES:
            swatch = QToolButton()
            swatch.setFixedSize(34, 34)
            swatch.setCursor(Qt.PointingHandCursor)
            swatch.setCheckable(True)
            swatch.setAccessibleName(name)
            swatch.setToolTip(name)
            swatch.setStyleSheet(f"""
                QToolButton {{background:{color};border:3px solid {bg};border-radius:17px;}}
                QToolButton:hover, QToolButton:focus {{border-color:{line};}}
                QToolButton:checked {{border:2px solid {ink};}}
            """)
            swatch.clicked.connect(lambda _, value=color: self.tint(value))
            palette.addWidget(swatch)
            self.swatches[color] = swatch
        preview = QFrame()
        preview.setObjectName("Preview")
        split.addWidget(preview, 2)
        self.right = QVBoxLayout(preview)
        self.right.setContentsMargins(22, 28, 22, 24)
        self.right.setSpacing(12)
        self.title = QLineEdit()
        self.title.setMinimumWidth(0)
        self.title.setMaxLength(flow.name.maxLength())
        self.title.setAccessibleName("Bud name")
        self.title.setPlaceholderText("Name")
        self.title.textEdited.connect(flow.name.setText)
        flow.name.textChanged.connect(self.title.setText)
        self.title.setObjectName("Identity")
        self.art = QLabel()
        self.detail = QLabel()
        self.detail.setObjectName("Detail")
        self.detail.setWordWrap(True)
        for widget in (self.title, self.art, self.detail):
            widget.setAlignment(Qt.AlignCenter)
            self.right.addWidget(widget, int(widget is self.art))

    def tint(self, value):
        field = self.flow.dialog.color
        if field.findData(value) < 0:
            field.addItem("Custom", value)
        field.setCurrentIndex(field.findData(value))
        self.refresh()

    def refresh(self):
        flow = self.flow
        color = flow.dialog.color.currentData()
        self.title.setText(flow.name.text())
        self.detail.setText(flow.card_what.text())
        self.art.setPixmap(QIcon(sprite(flow.chosen, color)).pixmap(160, 160))
        self.art.setAccessibleName(self.title.text() + " preview")
        for key, tile in self.tiles.items():
            tile.setChecked(key == flow.chosen)
        for key, swatch in self.swatches.items():
            swatch.setChecked(key == color)
