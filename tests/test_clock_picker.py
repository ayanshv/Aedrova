"""The daily update clock: a face you can drag, and a time you can type."""

import math

from PySide6.QtCore import QEvent, QPointF, Qt, QTime
from PySide6.QtGui import QMouseEvent, QPalette
from PySide6.QtWidgets import QApplication

from aedrova.desktop import clock_picker
from aedrova.desktop.clock_picker import ClockPicker
from aedrova.desktop.theme import DARK, LIGHT, palette


def make(qtbot, hour=9, minute=30):
    picker = ClockPicker()
    qtbot.addWidget(picker)
    picker.resize(320, 360)
    picker.show()
    picker.activateWindow()
    qtbot.waitUntil(picker.isActiveWindow)
    picker.setTime(QTime(hour, minute))
    return picker


def at(face, degrees, fraction):
    """A point on the face, clockwise from 12, at a fraction of the radius."""
    centre, radius = face.centre(), face.radius()
    angle = math.radians(degrees)
    return QPointF(
        centre.x() + math.sin(angle) * radius * fraction,
        centre.y() - math.cos(angle) * radius * fraction,
    )


def pointer(face, kind, point, modifiers=Qt.KeyboardModifier.NoModifier):
    buttons = (
        Qt.MouseButton.NoButton
        if kind == QEvent.Type.MouseButtonRelease
        else (Qt.MouseButton.LeftButton)
    )
    event = QMouseEvent(
        kind, point, face.mapToGlobal(point), Qt.MouseButton.LeftButton, buttons, modifiers
    )
    QApplication.sendEvent(face, event)


def press(face, point, modifiers=Qt.KeyboardModifier.NoModifier):
    pointer(face, QEvent.Type.MouseButtonPress, point, modifiers)


def move(face, point, modifiers=Qt.KeyboardModifier.NoModifier):
    pointer(face, QEvent.Type.MouseMove, point, modifiers)


def release(face, point, modifiers=Qt.KeyboardModifier.NoModifier):
    pointer(face, QEvent.Type.MouseButtonRelease, point, modifiers)


def next_stop(widget):
    step = widget.nextInFocusChain()
    while not step.focusPolicy() & Qt.FocusPolicy.TabFocus:
        step = step.nextInFocusChain()
    return step


def test_click_sets_nearest_hand(qtbot):
    picker = make(qtbot, 9, 30)
    face = picker.face
    # Near the centre is the hour hand's ring: 3 o'clock, minutes untouched.
    point = at(face, 90, 0.35)
    press(face, point)
    release(face, point)
    assert picker.time() == QTime(3, 30)
    # Out towards the rim is the minute hand's ring: 15 minutes, hour untouched.
    point = at(face, 90, 0.85)
    press(face, point)
    release(face, point)
    assert picker.time() == QTime(3, 15)
    # The very centre has no direction, so it changes nothing.
    press(face, face.centre())
    release(face, face.centre())
    assert picker.time() == QTime(3, 15)


def test_drag_minute_snaps_to_five_and_shift_to_one(qtbot):
    picker = make(qtbot, 9, 30)
    face = picker.face
    seen = []
    picker.timeChanged.connect(seen.append)
    press(face, at(face, 180, 0.85))
    assert face.held == "minute"
    move(face, at(face, 13 * 6, 0.85))  # 13 minutes snaps to 15
    assert picker.time() == QTime(9, 15)
    move(face, at(face, 13 * 6, 0.85), Qt.KeyboardModifier.ShiftModifier)
    assert picker.time() == QTime(9, 13)
    # The drag keeps going even when the pointer leaves the face.
    move(face, QPointF(face.width() * 3, face.centre().y()))
    assert picker.time() == QTime(9, 15)
    release(face, QPointF(face.width() * 3, face.centre().y()))
    assert face.held is None
    assert seen and seen[-1] == QTime(9, 15)


def test_hour_hand_follows_minutes(qtbot):
    picker = make(qtbot, 9, 0)
    face = picker.face
    assert face.hour_angle() == 270
    picker.setTime(QTime(9, 30))
    assert face.hour_angle() == 285
    assert face.minute_angle() == 180
    # Dragging the minute hand past 12 does not change the hour, either way.
    press(face, at(face, 330, 0.85))
    move(face, at(face, 354, 0.85))
    move(face, at(face, 6, 0.85))
    assert picker.time() == QTime(9, 0)
    move(face, at(face, 30, 0.85))
    assert picker.time() == QTime(9, 5)
    move(face, at(face, 340, 0.85))
    release(face, at(face, 340, 0.85))
    assert picker.time() == QTime(9, 55)
    assert face.hour_angle() == 270 + 27.5
    # Dragging the hour hand keeps the minutes and the half of the day.
    # It goes to the numeral nearest the pointer.
    press(face, at(face, 120, 0.35))
    release(face, at(face, 120, 0.35))
    assert picker.time() == QTime(4, 55)
    picker.setTime(QTime(21, 55))
    press(face, at(face, 0, 0.35))
    release(face, at(face, 0, 0.35))
    assert picker.time() == QTime(12, 55)


def test_am_pm_toggle_changes_time_not_clock_position(qtbot):
    picker = make(qtbot, 9, 30)
    hour, minute = picker.face.hour_angle(), picker.face.minute_angle()
    assert picker.meridiem.text() == "AM"
    qtbot.mouseClick(picker.meridiem, Qt.MouseButton.LeftButton)
    assert picker.time() == QTime(21, 30)
    assert picker.meridiem.text() == "PM"
    assert (picker.face.hour_angle(), picker.face.minute_angle()) == (hour, minute)
    picker.meridiem.setFocus()
    qtbot.keyClick(picker.meridiem, Qt.Key.Key_Space)
    assert picker.time() == QTime(9, 30)
    qtbot.keyClick(picker.meridiem, Qt.Key.Key_P)
    assert picker.time() == QTime(21, 30)
    qtbot.keyClick(picker.meridiem, Qt.Key.Key_A)
    assert picker.time() == QTime(9, 30)
    picker.setTime(QTime(12, 0))
    assert picker.text() == "12:00 PM"
    qtbot.mouseClick(picker.meridiem, Qt.MouseButton.LeftButton)
    assert picker.time() == QTime(0, 0)
    assert picker.text() == "12:00 AM"


def test_keyboard_arrows_and_typed_digits(qtbot):
    picker = make(qtbot, 9, 30)
    hour, minute = picker.hour_field, picker.minute_field
    hour.setFocus()
    qtbot.keyClick(hour, Qt.Key.Key_Up)
    assert picker.time() == QTime(10, 30)
    qtbot.keyClick(hour, Qt.Key.Key_Down)
    qtbot.keyClick(hour, Qt.Key.Key_Down)
    assert picker.time() == QTime(8, 30)
    # Tab order: hour, minute, AM/PM, time zone.
    assert next_stop(hour) is minute
    assert next_stop(minute) is picker.meridiem
    assert next_stop(picker.meridiem) in (picker.zone, picker.zone.lineEdit())
    minute.setFocus()
    qtbot.keyClick(minute, Qt.Key.Key_Up)
    assert picker.time() == QTime(8, 35)
    qtbot.keyClick(minute, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    assert picker.time() == QTime(8, 34)
    qtbot.keyClick(minute, Qt.Key.Key_Up)
    assert picker.time() == QTime(8, 35)  # back onto the five-minute grid
    picker.setTime(QTime(8, 55))
    qtbot.keyClick(minute, Qt.Key.Key_Up)
    assert picker.time() == QTime(8, 0)  # past 12 the hour stays
    # The focused part is the hand the face highlights.
    assert picker.face.active == "minute"
    hour.setFocus()
    assert picker.face.active == "hour"
    # Typed digits.
    hour.selectAll()
    qtbot.keyClicks(hour, "7")
    minute.setFocus()
    minute.selectAll()
    qtbot.keyClicks(minute, "45")
    assert picker.time() == QTime(7, 45)
    hour.setFocus()
    hour.selectAll()
    qtbot.keyClicks(hour, "12")
    assert picker.time() == QTime(0, 45)  # 12 AM
    hour.selectAll()
    qtbot.keyClicks(hour, "0")
    assert picker.time() == QTime(0, 45)
    hour.clearFocus()
    assert hour.text() == "12"  # an impossible hour falls back to the time shown
    minute.setFocus()
    minute.selectAll()
    qtbot.keyClicks(minute, "5")
    minute.clearFocus()
    assert minute.text() == "05"


def test_digital_preview_and_accessible_description(qtbot):
    picker = make(qtbot, 9, 30)
    picker.setTimezone("America/Los_Angeles")
    assert picker.text() == "9:30 AM"
    assert picker.hour_field.text() == "9"
    assert picker.minute_field.text() == "30"
    assert picker.accessibleName() == "Daily update time"
    assert picker.accessibleDescription() == "Daily update time: 9:30 AM, Pacific Time"
    assert picker.face.accessibleDescription() == picker.accessibleDescription()
    picker.setTime(QTime(18, 5))
    assert picker.accessibleDescription() == "Daily update time: 6:05 PM, Pacific Time"
    assert picker.hour_field.accessibleName() == "Hour"
    assert picker.minute_field.accessibleName() == "Minute"
    assert picker.meridiem.accessibleName() == "AM or PM"
    assert picker.zone.accessibleName() == "Time zone"
    # The face is not a pointer-only island: it hands focus to the field it changes.
    assert picker.face.focusPolicy() == Qt.FocusPolicy.NoFocus
    press(picker.face, at(picker.face, 90, 0.85))
    assert picker.face.held == "minute"
    assert QApplication.focusWidget() is picker.minute_field
    release(picker.face, at(picker.face, 90, 0.85))


def test_default_timezone_is_system_and_can_change(qtbot, monkeypatch):
    monkeypatch.setattr(clock_picker, "system_timezone", lambda: "Asia/Kolkata")
    picker = make(qtbot)
    assert picker.timezone() == "Asia/Kolkata"
    seen = []
    picker.timezoneChanged.connect(seen.append)
    picker.setTimezone("Europe/London")
    assert picker.timezone() == "Europe/London"
    assert seen == ["Europe/London"]
    assert picker.zone.currentData() == "Europe/London"
    picker.setTimezone("Not/AZone")
    assert picker.timezone() == "Europe/London"
    assert seen == ["Europe/London"]
    # Choosing from the searchable list.
    index = picker.zone.findData("America/New_York")
    picker.zone.setCurrentIndex(index)
    assert picker.timezone() == "America/New_York"
    assert "Eastern Time" in picker.accessibleDescription()
    completer = picker.zone.completer()
    assert completer.filterMode() == Qt.MatchFlag.MatchContains
    assert completer.caseSensitivity() == Qt.CaseSensitivity.CaseInsensitive


def test_system_timezone_is_an_iana_name(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Paris")
    assert clock_picker.system_timezone() == "Europe/Paris"
    monkeypatch.setenv("TZ", ":Asia/Tokyo")
    assert clock_picker.system_timezone() == "Asia/Tokyo"
    monkeypatch.delenv("TZ")
    monkeypatch.setattr(clock_picker, "_qt_zone", lambda: "")
    link = "/var/db/timezone/zoneinfo/America/Chicago"
    monkeypatch.setattr(clock_picker, "_localtime_link", lambda: link)
    assert clock_picker.system_timezone() == "America/Chicago"
    monkeypatch.setattr(clock_picker, "_localtime_link", lambda: "")
    assert clock_picker.system_timezone() == "UTC"


def test_paints_in_light_and_dark_without_error(qtbot):
    picker = make(qtbot, 9, 30)
    shades = []
    for theme in (LIGHT, DARK):
        picker.setPalette(palette(theme))
        picker.face.held = "minute"
        image = picker.face.grab().toImage()
        picker.face.held = None
        assert not image.isNull()
        spot = at(picker.face, 45, 0.6)
        shades.append(image.pixelColor(int(spot.x()), int(spot.y())))
        assert picker.grab().toImage().width() > 0
    assert shades[0].lightness() > 128 > shades[1].lightness()
    assert picker.palette().color(QPalette.ColorRole.Window).lightness() < 128


def test_hands_stop_short_of_every_numeral(qtbot):
    picker = make(qtbot)
    face = picker.face
    centre = face.centre()
    numerals = face.numeral_rects()
    assert len(numerals) == 12

    def nearest(rect):
        x = min(max(centre.x(), rect.left()), rect.right())
        y = min(max(centre.y(), rect.top()), rect.bottom())
        return math.hypot(x - centre.x(), y - centre.y())

    inner = min(nearest(rect) for rect in numerals)
    # The grip shown while a hand is held counts too: no numeral is ever covered.
    for hour in range(12):
        picker.setTime(QTime(hour, hour * 5))
        assert face.reach("minute") < inner
    assert face.reach("hour") < face.reach("minute")
    assert face.hand_width("hour") > face.hand_width("minute")


def test_digital_time_reads_as_one_time(qtbot):
    picker = make(qtbot, 9, 30)
    hour, minute = picker.hour_field, picker.minute_field
    assert hour.text() + picker.colon.text() + minute.text() == "9:30"
    # The digits sit tight around the colon: no wide gaps.
    hour_right = hour.mapTo(picker, hour.rect().topLeft()).x() + hour.width()
    minute_left = minute.mapTo(picker, minute.rect().topLeft()).x()
    colon = picker.colon.fontMetrics().horizontalAdvance(":")
    assert minute_left - hour_right <= colon + 8
    # AM/PM sits close after the minutes.
    meridiem_left = picker.meridiem.mapTo(picker, picker.meridiem.rect().topLeft()).x()
    assert meridiem_left - (minute_left + minute.width()) <= 8
    # Tabular digits: the time keeps its width as the minutes change.
    metrics = minute.fontMetrics()
    assert metrics.horizontalAdvance("11") == metrics.horizontalAdvance("00")


def test_time_zone_field_looks_the_same_in_both_themes(qtbot):
    picker = make(qtbot)
    styles = []
    for theme in (LIGHT, DARK):
        picker.setPalette(palette(theme))
        sheet = picker.zone.styleSheet()
        assert theme.surface in sheet and theme.border in sheet
        styles.append(sheet.replace(theme.surface, "S").replace(theme.border, "B"))
        # In the dark theme the accent is the text ink, as graphite is on light: one placeholder.
        styles[-1] = styles[-1].replace(theme.accent, "I").replace(theme.text, "I")
    assert styles[0] == styles[1]
    assert picker.zone.minimumHeight() == picker.zone.maximumHeight()


def test_windows_zone_names_read_like_other_platforms():
    # Windows names zones "(UTC-08:00) Pacific Time (US & Canada)".
    tidy = clock_picker.tidy_zone_name
    assert tidy("(UTC-08:00) Pacific Time (US & Canada)") == "Pacific Time"
    assert tidy("(UTC+09:00) Osaka, Sapporo, Tokyo") == "Osaka, Sapporo, Tokyo"
    assert tidy("Pacific Time") == "Pacific Time"
    assert tidy("Central European Time") == "Central European Time"
