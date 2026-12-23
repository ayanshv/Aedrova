"""Change a workspace Bud's name, look and colour from its profile rail.

Saves through the same service call as Configure, so nothing is stored anywhere new.
Only workspace owners and admins can change a Bud; everyone else sees the character only.
"""

import re
from uuid import uuid4

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QColorDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from aedrova.desktop.bud_art import LABELS, LOOKS, appearance, sprite

NAME_RULE = r"[A-Za-z0-9][A-Za-z0-9 _-]{0,31}"
PALETTE = (
    "#4388F5",
    "#7C5CFA",
    "#E85D9B",
    "#F4694B",
    "#F2A93B",
    "#3FB68B",
    "#2FA5D6",
    "#8A94A6",
)


def is_admin(window, workspace, user):
    """Same rule as Configure: unknown membership does not lock the editor; the service decides."""
    mine = [
        m
        for m in window.account_dialog.snapshot.get("members", [])
        if m["workspace_id"] == workspace and m["user_id"] == user
    ]
    return not mine or any(m["role"] in {"owner", "admin"} for m in mine)


def save_parameters(bud, workspace, name, look, color):
    """Everything the service needs; the tool, purpose and instructions stay as they are."""
    return {
        "p_id": bud["id"],
        "p_workspace": workspace,
        "p_version": bud["version"],
        "p_provider": bud["provider"],
        "p_resource": bud["resource"],
        "p_name": " ".join(name.split()),
        "p_color": color,
        "p_shape": bud.get("shape") or "round",
        "p_appearance": look,
        "p_role": bud.get("role", ""),
        "p_instructions": bud.get("instructions", ""),
    }


class CharacterEditor(QWidget):
    saved = Signal(dict)
    cancelled = Signal()

    def __init__(self, chat):
        super().__init__()
        self.chat = chat
        self.bud = chat.bud
        self.look = appearance(self.bud)
        self.color = str(self.bud.get("color") or PALETTE[0]).upper()
        self.saving = False
        self.can_edit = is_admin(chat.host, chat.workspace, chat.user)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)

        self.preview = QLabel()
        self.preview.setFixedSize(124, 124)
        self.preview.setAlignment(Qt.AlignCenter)

        self.name = QLineEdit(self.bud["name"])
        self.name.setObjectName("RailField")
        self.name.setMaxLength(32)
        self.name.setAlignment(Qt.AlignHCenter)
        self.name.setAccessibleName("Bud name")
        self.name.textChanged.connect(self.changed)
        column.addWidget(self.name)
        column.addWidget(self.preview, 0, Qt.AlignHCenter)

        column.addWidget(self.heading("Character"))
        grid = QGridLayout()
        grid.setSpacing(8)
        self.tiles = {}
        for index, (look, text) in enumerate(zip(LOOKS, LABELS, strict=True)):
            tile = QPushButton()
            tile.setToolTip(text)
            tile.setObjectName("RailTile")
            tile.setCheckable(True)
            tile.setAutoDefault(False)
            tile.setAccessibleName(text + " character")
            tile.setIconSize(QSize(60, 60))
            tile.setMinimumHeight(78)
            tile.clicked.connect(lambda _=False, v=look: self.choose_look(v))
            self.tiles[look] = tile
            grid.addWidget(tile, index // 3, index % 3)
        column.addLayout(grid)

        column.addWidget(self.heading("Colour"))
        self.swatches = QHBoxLayout()
        self.swatches.setSpacing(6)
        self.swatch_buttons = {}
        for value in PALETTE:
            self.add_swatch(value)
        self.custom_section = QHBoxLayout()
        self.plus = QPushButton("+")
        self.plus.setObjectName("RailSwatch")
        self.plus.setFixedSize(26, 26)
        self.plus.setAutoDefault(False)
        self.plus.setAccessibleName("Choose a custom colour")
        self.plus.setToolTip("Custom colour")
        self.plus.clicked.connect(self.custom_colour)
        self.swatches.addWidget(self.plus)
        self.swatches.addStretch()
        column.addLayout(self.swatches)
        self.custom_label = self.heading("Custom")
        column.addWidget(self.custom_label)
        self.custom_row = QHBoxLayout()
        self.custom_row.setSpacing(6)
        self.custom_row.addStretch()
        column.addLayout(self.custom_row)

        self.note = QLabel("")
        self.note.setObjectName("RailNote")
        self.note.setWordWrap(True)
        column.addWidget(self.note)
        row = QHBoxLayout()
        row.addStretch()
        self.cancel = QPushButton("Cancel")
        self.cancel.setObjectName("RailGhost")
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.cancelled.emit)
        self.save = QPushButton("Save")
        self.save.setObjectName("RailPrimary")
        self.save.setAutoDefault(False)
        self.save.clicked.connect(self.submit)
        row.addWidget(self.cancel)
        row.addWidget(self.save)
        column.addLayout(row)
        column.addStretch()
        self.reset()

    def heading(self, text):
        label = QLabel(text)
        label.setObjectName("RailSection")
        return label

    def add_swatch(self, value, target=None):
        button = QPushButton()
        button.setObjectName("RailSwatch")
        button.setFixedSize(26, 26)
        button.setCheckable(True)
        button.setAutoDefault(False)
        button.setAccessibleName("Colour " + value)
        button.setStyleSheet(f"QPushButton#RailSwatch {{background:{value};}}")
        button.clicked.connect(lambda _=False, v=value: self.choose_color(v))
        self.swatch_buttons[value] = button
        if target is None:
            self.swatches.insertWidget(len(self.swatch_buttons) - 1, button)
        else:
            target.insertWidget(target.count() - 1, button)
        return button

    def reset(self):
        """Back to the saved Bud."""
        self.name.setText(self.bud["name"])
        self.look = appearance(self.bud)
        self.color = str(self.bud.get("color") or PALETTE[0]).upper()
        self.can_edit = is_admin(self.chat.host, self.chat.workspace, self.chat.user)
        self.note.setText(
            "" if self.can_edit else "Only workspace owners and admins can change this Bud."
        )
        for widget in (self.name, self.plus, *self.tiles.values()):
            widget.setEnabled(self.can_edit)
        self.save.setVisible(self.can_edit)
        self.refresh()

    def refresh(self):
        if self.color not in self.swatch_buttons:
            self.add_swatch(self.color, self.custom_row)
        self.custom_label.setVisible(any(v not in PALETTE for v in self.swatch_buttons))
        for value, button in self.swatch_buttons.items():
            button.setChecked(value == self.color)
            button.setEnabled(self.can_edit)
        for look, tile in self.tiles.items():
            tile.setChecked(look == self.look)
            tile.setIcon(QIcon(sprite(look, self.color)))
        self.preview.setPixmap(QIcon(sprite(self.look, self.color)).pixmap(QSize(122, 122)))
        self.preview.setAccessibleName(self.name.text() + " preview")
        self.changed()

    def choose_look(self, look):
        self.look = look
        self.refresh()

    def choose_color(self, value):
        self.color = value
        self.refresh()

    def custom_colour(self):
        picked = QColorDialog.getColor(QColor(self.color), self, "Bud colour")
        if picked.isValid():
            self.color = picked.name().upper()
            self.refresh()

    def dirty(self):
        return (
            " ".join(self.name.text().split()) != self.bud["name"]
            or self.look != appearance(self.bud)
            or self.color != str(self.bud.get("color") or "").upper()
        )

    def problem(self):
        name = " ".join(self.name.text().split())
        if not re.fullmatch(NAME_RULE, name):
            return "Use letters, numbers, spaces, hyphens or underscores for the name."
        return ""

    def changed(self, *_):
        problem = self.problem()
        if self.can_edit:
            self.note.setText(problem)
        self.save.setEnabled(self.can_edit and self.dirty() and not problem and not self.saving)

    def submit(self):
        if not self.save.isEnabled():
            return
        chat = self.chat
        parameters = save_parameters(
            self.bud, chat.workspace, self.name.text(), self.look, self.color
        )
        self.saving = True
        self.save.setEnabled(False)
        self.note.setText("Saving…")
        service = chat.service

        def work():
            try:
                return {"value": service.save_bud(parameters)}
            except Exception as error:  # noqa: BLE001 - shown as one calm sentence
                return {"error": error}

        def done(result):
            if not isValid(self):
                return
            self.saving = False
            error = result.get("error")
            if error is not None or not result.get("value"):
                # Keep every edit; say what happened.
                self.changed()
                self.note.setText(
                    "Someone changed this Bud. Close and reopen it, then try again."
                    if "version" in str(error).lower()
                    else "Couldn’t save. Your changes are kept. Try again."
                )
                return
            self.note.setText("")
            self.changed()
            self.saved.emit(
                {**parameters, **(result["value"] if isinstance(result["value"], dict) else {})}
            )

        if not chat.host.connected.enqueue("bud-character-" + str(uuid4()), work, done):
            done({"error": RuntimeError("busy")})
