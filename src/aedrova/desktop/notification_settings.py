"""Settings › Notifications: general switches, categories, sounds, quiet hours and a test."""

from __future__ import annotations

import sys

from PySide6.QtCore import QTime, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QLabel,
    QPushButton,
    QSlider,
    QTimeEdit,
    QWidget,
)

from aedrova.notifications import sounds as sound_library
from aedrova.notifications.model import CATEGORIES, CATEGORY_LABELS, SOUND_LABELS, SOUNDS
from aedrova.notifications.settings import (
    PREVIEW_FULL,
    PREVIEW_HIDDEN,
    PREVIEW_SENDER,
    QUIET_DEFER,
    QUIET_SILENCE,
)

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
PERMISSION_TEXT = {
    "authorized": "Desktop banners are allowed.",
    "denied": (
        "Desktop banners are turned off for Aedrova in System Settings. "
        "Turn them on there to see banners."
    ),
    "not_determined": "Aedrova will ask to show banners the first time it needs to.",
    "unsupported": (
        "This copy of Aedrova can’t show system banners. Alerts still appear in Aedrova’s "
        "notification center."
    ),
}


def system_settings_url():
    if sys.platform == "darwin":
        return "x-apple.systempreferences:com.apple.Notifications-Settings.extension"
    if sys.platform == "win32":
        return "ms-settings:notifications"
    return ""


class NotificationSettingsPage:
    """Builds the section into a settings column and keeps every control saved as it changes."""

    def __init__(self, window, layout):
        from aedrova.desktop.controls import ChoiceBox
        from aedrova.desktop.design_system import FlowActions
        from aedrova.desktop.dialogs import button, label
        from aedrova.desktop.notifications import controller

        self.window = window
        self.controller = controller(window)
        self.settings = self.controller.settings
        s = self.settings

        # General ---------------------------------------------------------------------
        layout.addWidget(label("General", "section"))
        from aedrova.desktop.settings_rows import ValueRow, row_group

        self.enabled = QCheckBox()
        self.enabled.setAccessibleName("Allow notifications")
        self.enabled.setChecked(s.enabled)
        self.enabled.toggled.connect(lambda v: self.set("enabled", v))
        self.desktop = QCheckBox()
        self.desktop.setAccessibleName("Show desktop banners")
        self.desktop.setChecked(s.desktop)
        self.desktop.toggled.connect(lambda v: self.set("desktop", v))
        self.sounds = QCheckBox()
        self.sounds.setAccessibleName("Play sounds")
        self.sounds.setChecked(s.sounds)
        self.sounds.toggled.connect(lambda v: self.set("sounds", v))
        self.volume = QSlider()
        self.volume.setOrientation(self.volume.orientation().Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(round(s.volume * 100))
        self.volume.setAccessibleName("Notification volume")
        self.volume.setMinimumWidth(160)
        self.volume.valueChanged.connect(lambda v: self.set("volume", v / 100))
        self.volume.sliderReleased.connect(lambda: self.preview("general"))
        self.preview_choice = ChoiceBox()
        self.preview_choice.setAccessibleName("Banner previews")
        for text, value in (
            ("Show message text", PREVIEW_FULL),
            ("Show who it’s from only", PREVIEW_SENDER),
            ("Hide details", PREVIEW_HIDDEN),
        ):
            self.preview_choice.addItem(text, value)
        self.preview_choice.setCurrentIndex(max(0, self.preview_choice.findData(s.preview)))
        self.preview_choice.currentIndexChanged.connect(
            lambda: self.set("preview", self.preview_choice.currentData())
        )
        layout.addWidget(
            row_group(
                [
                    ValueRow(
                        "Allow notifications", "Turn all Aedrova alerts on or off", self.enabled
                    ),
                    ValueRow(
                        "Desktop banners", "Show a banner when something needs you", self.desktop
                    ),
                    ValueRow("Play sounds", "A short sound with each alert", self.sounds),
                    ValueRow("Volume", "How loud alerts play", self.volume),
                    ValueRow("Banner previews", "What a banner reveals", self.preview_choice),
                ]
            )
        )
        layout.addWidget(
            label(
                "Banners never break through Focus or Do Not Disturb. "
                "The notification center always shows full details.",
                "muted",
                wrap=True,
            )
        )
        self.permission = label("", "muted", wrap=True)
        layout.addWidget(self.permission)
        test_row = FlowActions()
        self.test_button = button("Send test notification", role="outline")
        self.test_button.clicked.connect(self.send_test)
        test_row.addWidget(self.test_button)
        self.system_button = button("Open system settings", role="outline")
        self.system_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(system_settings_url()))
        )
        self.system_button.setVisible(bool(system_settings_url()))
        test_row.addWidget(self.system_button)
        test_row.addStretch(1)
        layout.addLayout(test_row)
        self.test_result = label("", "muted", wrap=True)
        self.test_result.hide()
        layout.addWidget(self.test_result)

        # Categories ------------------------------------------------------------------
        layout.addWidget(label("What reaches you", "section"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        for column, heading in enumerate(("", "Banner", "In app", "Sound")):
            if heading:
                grid.addWidget(label(heading, "muted"), 0, column)
        self.category_boxes = {}
        for row, category in enumerate(CATEGORIES, start=1):
            grid.addWidget(QLabel(CATEGORY_LABELS[category]), row, 0)
            preference = s.category(category)
            for column, field in enumerate(("desktop", "in_app", "sound"), start=1):
                box = QCheckBox()
                box.setAccessibleName(
                    f"{CATEGORY_LABELS[category]}: "
                    + {"desktop": "banner", "in_app": "in app", "sound": "sound"}[field]
                )
                box.setChecked(getattr(preference, field))
                box.toggled.connect(lambda v, c=category, f=field: self.set_category(c, f, v))
                grid.addWidget(box, row, column)
                self.category_boxes[(category, field)] = box
        grid.setColumnStretch(4, 1)
        holder = QWidget()
        holder.setLayout(grid)
        layout.addWidget(holder)
        layout.addWidget(
            label(
                "Agent: builds, errors, approvals and questions. Buds: finished tasks, findings "
                "and problems. People: mentions, messages and invitations. Workspace: status "
                "changes and approvals.",
                "muted",
                wrap=True,
            )
        )

        # Sounds ----------------------------------------------------------------------
        layout.addWidget(label("Sounds", "section"))
        sound_grid = QGridLayout()
        sound_grid.setHorizontalSpacing(10)
        sound_grid.setVerticalSpacing(6)
        self.sound_boxes = {}
        for row, sound in enumerate(SOUNDS):
            sound_grid.addWidget(QLabel(SOUND_LABELS[sound]), row, 0)
            box = ChoiceBox()
            box.setAccessibleName(f"Sound for {SOUND_LABELS[sound].lower()}")
            box.currentIndexChanged.connect(lambda _=0, k=sound, b=box: self.choose_sound(k, b))
            sound_grid.addWidget(box, row, 1)
            play = QPushButton("Play")
            play.setProperty("role", "outline")
            play.setAccessibleName(f"Play the {SOUND_LABELS[sound].lower()} sound")
            play.clicked.connect(lambda _=False, k=sound: self.preview(k))
            sound_grid.addWidget(play, row, 2)
            self.sound_boxes[sound] = box
        sound_grid.setColumnStretch(1, 1)
        sounds_holder = QWidget()
        sounds_holder.setLayout(sound_grid)
        layout.addWidget(sounds_holder)
        self.fill_sound_boxes()
        sound_actions = FlowActions()
        add = button("Add your own sound…", role="outline")
        add.clicked.connect(self.add_custom_sound)
        sound_actions.addWidget(add)
        restore = button("Restore defaults", role="outline")
        restore.clicked.connect(self.restore_sounds)
        sound_actions.addWidget(restore)
        sound_actions.addStretch(1)
        layout.addLayout(sound_actions)
        self.sound_note = label("WAV files up to 5 seconds and 1 MB.", "muted", wrap=True)
        layout.addWidget(self.sound_note)

        # Quiet hours -----------------------------------------------------------------
        layout.addWidget(label("Quiet hours", "section"))
        q = s.quiet
        self.quiet = QCheckBox("Use quiet hours")
        self.quiet.setChecked(q.enabled)
        self.quiet.toggled.connect(self.save_quiet)
        layout.addWidget(self.quiet)
        times = FlowActions()
        self.quiet_start = QTimeEdit(QTime(q.start // 60, q.start % 60))
        self.quiet_end = QTimeEdit(QTime(q.end // 60, q.end % 60))
        for edit, name in ((self.quiet_start, "Quiet hours start"), (self.quiet_end, "end")):
            edit.setAccessibleName(name if name != "end" else "Quiet hours end")
            edit.setDisplayFormat(
                "HH:mm" if window.settings.value("clockFormat", "system") == "24h" else "h:mm AP"
            )
            edit.timeChanged.connect(self.save_quiet)
        times.addWidget(label("From", "muted"))
        times.addWidget(self.quiet_start)
        times.addWidget(label("to", "muted"))
        times.addWidget(self.quiet_end)
        times.addStretch(1)
        layout.addLayout(times)
        days = FlowActions()
        days.setSpacing(4)
        self.day_buttons = []
        for index, day in enumerate(DAYS):
            chip = QPushButton(day)
            chip.setCheckable(True)
            chip.setChecked(index in q.days)
            chip.setProperty("role", "outline")
            chip.setAccessibleName(f"Quiet hours on {day}")
            chip.setMinimumWidth(44)
            chip.toggled.connect(self.save_quiet)
            self.day_buttons.append(chip)
            days.addWidget(chip)
        days.addStretch(1)
        layout.addLayout(days)
        layout.addWidget(label("During quiet hours", "muted"))
        self.quiet_mode = ChoiceBox()
        self.quiet_mode.setAccessibleName("During quiet hours")
        self.quiet_mode.addItem("Stay silent; keep them in the notification center", QUIET_SILENCE)
        self.quiet_mode.addItem("Hold banners and show a summary afterwards", QUIET_DEFER)
        self.quiet_mode.setCurrentIndex(max(0, self.quiet_mode.findData(q.mode)))
        self.quiet_mode.currentIndexChanged.connect(self.save_quiet)
        layout.addWidget(self.quiet_mode)
        layout.addWidget(label("Still allow during quiet hours", "muted"))
        allowed = FlowActions()
        self.allowed_boxes = {}
        for category in CATEGORIES:
            box = QCheckBox(CATEGORY_LABELS[category])
            box.setChecked(category in q.allowed)
            box.toggled.connect(self.save_quiet)
            self.allowed_boxes[category] = box
            allowed.addWidget(box)
        allowed.addStretch(1)
        layout.addLayout(allowed)

        self.controller.permission_changed.connect(self.show_permission)
        self.show_permission(self.controller.backend.permission())
        self.controller.backend.refresh_permission()
        self.sync_enabled()

    # Saving ------------------------------------------------------------------------

    def set(self, name, value):
        setattr(self.settings, name, value)
        self.controller.save_settings()
        self.sync_enabled()

    def set_category(self, category, field, value):
        setattr(self.settings.categories[category], field, value)
        self.controller.save_settings()

    def sync_enabled(self):
        on = self.settings.enabled
        for widget in (
            self.desktop,
            self.sounds,
            self.preview_choice,
            *self.category_boxes.values(),
        ):
            widget.setEnabled(on)
        self.volume.setEnabled(on and self.settings.sounds)

    def save_quiet(self, *_):
        q = self.settings.quiet
        q.enabled = self.quiet.isChecked()
        start, end = self.quiet_start.time(), self.quiet_end.time()
        q.start = start.hour() * 60 + start.minute()
        q.end = end.hour() * 60 + end.minute()
        q.days = [i for i, chip in enumerate(self.day_buttons) if chip.isChecked()]
        q.mode = self.quiet_mode.currentData() or QUIET_SILENCE
        q.allowed = [c for c, box in self.allowed_boxes.items() if box.isChecked()]
        self.controller.save_settings()

    # Sounds ------------------------------------------------------------------------

    def fill_sound_boxes(self):
        s = self.settings
        for sound, box in self.sound_boxes.items():
            box.blockSignals(True)
            box.clear()
            for option in SOUNDS:
                box.addItem(SOUND_LABELS[option], option)
            for index, sound_id in enumerate(sorted(s.custom_sounds), start=1):
                box.addItem(f"Your sound {index}", sound_id)
            box.addItem("Off", "none")
            box.setCurrentIndex(max(0, box.findData(s.sound_for(sound))))
            box.blockSignals(False)

    def choose_sound(self, sound, box):
        value = box.currentData()
        if value == sound:
            self.settings.sound_choice.pop(sound, None)
        else:
            self.settings.sound_choice[sound] = value
        self.controller.save_settings()
        if value != "none":
            self.preview(sound)

    def preview(self, sound):
        self.controller.play_sound(sound, force=True)

    def add_custom_sound(self):
        path, _ = QFileDialog.getOpenFileName(
            self.window, "Choose a sound", "", "WAV sounds (*.wav *.wave)"
        )
        if not path:
            return
        self.import_sound(path)

    def import_sound(self, path):
        from aedrova.desktop.notifications import data_folder

        try:
            sound_id, stored = sound_library.import_custom(path, data_folder() / "sounds")
        except (ValueError, OSError) as error:
            self.sound_note.setText(str(error) or "That sound could not be added.")
            return None
        self.settings.custom_sounds[sound_id] = str(stored)
        self.controller.save_settings()
        self.fill_sound_boxes()
        self.sound_note.setText("Sound added. Choose it for any kind of notification above.")
        return sound_id

    def restore_sounds(self):
        self.settings.sound_choice.clear()
        self.controller.save_settings()
        self.fill_sound_boxes()
        self.sound_note.setText("Default sounds restored.")

    # Permission and test -----------------------------------------------------------

    def show_permission(self, state):
        self.permission.setText(PERMISSION_TEXT.get(state, ""))
        self.system_button.setVisible(
            bool(system_settings_url()) and state in ("denied", "authorized")
        )

    def send_test(self):
        result = self.controller.test()
        state = result["permission"]
        if result["shown"]:
            text = "Test banner sent with its sound. Click it to check that it opens Aedrova."
        elif state == "not_determined":
            text = "Allow notifications when asked, then send another test. The sound played."
        elif state == "denied":
            text = "Banners are off in System Settings, so only the sound played."
        else:
            text = "System banners aren’t available here. The sound played and the test is in "
            text += "your notification center."
        self.test_result.setText(text)
        self.test_result.show()
        self.show_permission(state)


def build(window, layout):
    page = NotificationSettingsPage(window, layout)
    window.notification_settings_page = page
    return page
