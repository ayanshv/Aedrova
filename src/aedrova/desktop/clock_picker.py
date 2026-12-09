"""A clock face for choosing a time of day, with a digital time you can type.

The face is a 12-hour dial. AM and PM sit beside it as their own choice, so a hand
crossing 12 never changes the half of the day, and switching AM and PM never moves a
hand. Pressing the face moves the hand whose ring is nearest: inside half the radius
(midway between the two tips) is the hour hand's ring, outside it the minute hand's.
The very centre has no direction and changes nothing. A press holds that hand until
release, wherever the pointer goes.

The hands follow the pointer directly: no easing, no lag, no settle on release. Nothing
here animates, so Reduce Motion has nothing to turn off. Every change the face makes can
also be made from the keyboard, and the face gives focus to the field it changes.
"""

import math
import os
import re
import zoneinfo
from pathlib import Path

from PySide6.QtCore import (
    QByteArray,
    QEvent,
    QPointF,
    QRegularExpression,
    Qt,
    QTime,
    QTimeZone,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QPainter,
    QPalette,
    QPen,
    QRegularExpressionValidator,
)
from PySide6.QtWidgets import (
    QCompleter,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from aedrova.desktop.controls import ChoiceBox
from aedrova.desktop.theme import DARK, LIGHT, title_font_family

# Fractions of the radius. Both hands stop inside the numerals, so none is ever covered.
NUMERAL_RING = 0.76  # where the numerals' centres sit
NUMERAL_SIZE = 0.12  # numeral height
MINUTE_LENGTH = 0.6
HOUR_LENGTH = 0.4
HOUR_RING = (HOUR_LENGTH + MINUTE_LENGTH) / 2  # nearer the centre: the hour hand's ring
DEAD_CENTRE = 0.12  # too close to the centre to have a direction
WIDTHS = {"hour": 4.5, "minute": 2.5}  # pixels: the hour hand is shorter and heavier
GRIP = 5.0  # radius of the dot at the tip of a held hand
PART_MARGIN = 2  # QLineEdit's own space either side of its text
SNAP = 5  # minutes, with Shift held it is 1
REGIONS = (
    "Africa", "America", "Antarctica", "Arctic", "Asia", "Atlantic",
    "Australia", "Europe", "Indian", "Pacific",
)  # fmt: skip


def _valid(name):
    if not name or name.startswith("/") or ".." in name:
        return False
    if name in _known():
        return True
    return QTimeZone(QByteArray(name.encode())).isValid()


_KNOWN = None


def _known():
    global _KNOWN
    if _KNOWN is None:
        try:
            _KNOWN = frozenset(zoneinfo.available_timezones())
        except (OSError, ValueError):
            _KNOWN = frozenset()
        if not _KNOWN:  # Windows without the tzdata package: Qt carries its own list
            _KNOWN = frozenset(bytes(z).decode() for z in QTimeZone.availableTimeZoneIds())
    return _KNOWN


def _qt_zone():
    """Qt maps the system setting to an IANA name, including Windows zone names."""
    return bytes(QTimeZone.systemTimeZoneId()).decode(errors="ignore")


def _localtime_link():
    try:
        return os.path.realpath("/etc/localtime") if Path("/etc/localtime").is_symlink() else ""
    except OSError:
        return ""


def system_timezone():
    """This computer's IANA time zone name, falling back to UTC when none can be found.

    In order: the TZ variable, Qt's reading of the system setting (which maps Windows
    names to IANA ones), then the /etc/localtime link on macOS and Linux.
    """
    for candidate in (os.environ.get("TZ", "").lstrip(":"), _qt_zone()):
        if _valid(candidate):
            return candidate
    link = _localtime_link()
    if "zoneinfo/" in link:
        candidate = link.split("zoneinfo/", 1)[1]
        if _valid(candidate):
            return candidate
    return "UTC"


def timezone_names(include=""):
    """Present-day IANA place names, plus UTC and the zone in use if it is an older alias."""
    names = {n for n in _known() if n.split("/", 1)[0] in REGIONS and "/" in n}
    names.add("UTC")
    if include:
        names.add(include)
    return sorted(names)


def tidy_zone_name(text):
    """Drop Windows' "(UTC-08:00) " prefix and " (US & Canada)" region suffix."""
    text = re.sub(r"^\(UTC[^)]*\)\s*", "", text)
    return re.sub(r"\s*\([^)]*\)$", "", text).strip()


def zone_label(name):
    """'Pacific Time' for America/Los_Angeles; the place name when Qt has no better one."""
    zone = QTimeZone(QByteArray(name.encode()))
    if zone.isValid():
        text = zone.displayName(QTimeZone.TimeType.GenericTime, QTimeZone.NameType.LongName)
        text = tidy_zone_name(text or "")
        if text and not text.startswith(("GMT", "UTC+", "UTC-")):
            return text
    return name.rsplit("/", 1)[-1].replace("_", " ")


def theme_of(widget):
    dark = widget.palette().color(QPalette.ColorRole.Window).lightness() < 128
    return DARK if dark else LIGHT


def rounded(color, width):
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def time_text(value):
    hour = value.hour() % 12 or 12
    return f"{hour}:{value.minute():02d} {'PM' if value.hour() >= 12 else 'AM'}"


class ClockFace(QWidget):
    """The dial. It reports angles in degrees clockwise from 12."""

    def __init__(self, picker):
        super().__init__(picker)
        self.picker = picker
        self.held = None  # the hand the pointer is holding
        self.active = None  # the hand the focused field changes
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(168, 168)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self):  # noqa: N802
        from PySide6.QtCore import QSize

        return QSize(208, 208)

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, width):  # noqa: N802
        return min(width, 240)

    def centre(self):
        return QPointF(self.width() / 2, self.height() / 2)

    def radius(self):
        return max(1.0, min(self.width(), self.height()) / 2 - 2)

    def spot(self, degrees, fraction):
        centre, radius, angle = self.centre(), self.radius(), math.radians(degrees)
        return QPointF(
            centre.x() + math.sin(angle) * radius * fraction,
            centre.y() - math.cos(angle) * radius * fraction,
        )

    def numeral_font(self):
        font = QFont(self.font())
        font.setPixelSize(max(10, round(self.radius() * NUMERAL_SIZE)))
        return font

    def numeral_rects(self):
        """The ink of each numeral 1 to 12, centred on its place on the numeral ring."""
        metrics = QFontMetricsF(self.numeral_font())
        rects = []
        for hour in range(1, 13):
            ink = metrics.tightBoundingRect(str(hour))
            ink.moveCenter(self.spot(hour * 30, NUMERAL_RING))
            rects.append(ink)
        return rects

    def hand_width(self, hand):
        return WIDTHS[hand]

    def reach(self, hand):
        """How far from the centre a hand draws, counting the grip shown while it is held."""
        length = HOUR_LENGTH if hand == "hour" else MINUTE_LENGTH
        return length * self.radius() + max(WIDTHS[hand] / 2, GRIP)

    def hour_angle(self):
        value = self.picker.time()
        return (value.hour() % 12) * 30 + value.minute() * 0.5

    def minute_angle(self):
        return self.picker.time().minute() * 6

    def angle_at(self, point):
        offset = point - self.centre()
        return math.degrees(math.atan2(offset.x(), -offset.y())) % 360

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        point = event.position()
        offset = point - self.centre()
        distance = math.hypot(offset.x(), offset.y()) / self.radius()
        if distance < DEAD_CENTRE:
            return event.accept()
        # Qt keeps sending this widget the pointer until release, even off the face.
        self.held = "hour" if distance < HOUR_RING else "minute"
        self.picker.part(self.held).setFocus(Qt.FocusReason.MouseFocusReason)
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.follow(point, event.modifiers())
        self.update()
        event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self.held:
            self.follow(event.position(), event.modifiers())
        event.accept()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self.held and event.button() == Qt.MouseButton.LeftButton:
            self.held = None
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.update()
        event.accept()

    def follow(self, point, modifiers):
        angle = self.angle_at(point)
        value = self.picker.time()
        if self.held == "minute":
            step = 1 if modifiers & Qt.KeyboardModifier.ShiftModifier else SNAP
            minute = round(angle / 6 / step) * step % 60
            self.picker.set_parts(value.hour(), minute)
        else:
            hour = round(angle / 30) % 12  # the numeral nearest the pointer
            self.picker.set_parts(hour + (12 if value.hour() >= 12 else 0), value.minute())

    def paintEvent(self, event):  # noqa: N802
        theme = theme_of(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre, radius = self.centre(), self.radius()
        p.setPen(QPen(QColor(theme.border), 1))
        p.setBrush(QColor(theme.surface))
        p.drawEllipse(centre, radius - 0.5, radius - 0.5)

        spot = self.spot

        p.setPen(Qt.PenStyle.NoPen)
        minor = QColor(theme.muted)
        minor.setAlpha(90)
        for tick in range(60):
            if tick % 5:
                p.setBrush(minor)
                p.drawEllipse(spot(tick * 6, 0.91), 1.0, 1.0)
        major = rounded(QColor(theme.secondary), 2)
        p.setPen(major)
        for hour in range(12):
            p.drawLine(spot(hour * 30, 0.87), spot(hour * 30, 0.94))

        font = self.numeral_font()
        metrics = QFontMetricsF(font)
        p.setFont(font)
        p.setPen(QColor(theme.muted))
        for hour, ink in enumerate(self.numeral_rects(), start=1):
            # Place the baseline so the numeral's ink lands exactly on its rect.
            bounds = metrics.tightBoundingRect(str(hour))
            p.drawText(QPointF(ink.left() - bounds.left(), ink.top() - bounds.top()), str(hour))

        focus = self.held or self.active
        for hand, angle, length, width in (
            ("hour", self.hour_angle(), HOUR_LENGTH, WIDTHS["hour"]),
            ("minute", self.minute_angle(), MINUTE_LENGTH, WIDTHS["minute"]),
        ):
            lit = hand == focus
            color = QColor(theme.accent if lit else theme.text)
            p.setPen(rounded(color, width))
            tip = spot(angle, length)
            p.drawLine(centre, tip)
            if hand == self.held:  # the grip under the pointer
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                p.drawEllipse(tip, GRIP, GRIP)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.accent if focus else theme.text))
        p.drawEllipse(centre, 4.0, 4.0)
        p.setBrush(QColor(theme.surface))
        p.drawEllipse(centre, 1.6, 1.6)


class TimePart(QLineEdit):
    """One part of the digital time: arrows step it, digits set it."""

    def __init__(self, picker, kind):
        super().__init__(picker)
        self.picker, self.kind = picker, kind
        self.setObjectName("ClockPart")
        self.setAccessibleName("Hour" if kind == "hour" else "Minute")
        self.setValidator(QRegularExpressionValidator(QRegularExpression(r"\d{0,2}"), self))
        self.setMaxLength(2)
        self.setAlignment(
            (Qt.AlignmentFlag.AlignRight if kind == "hour" else Qt.AlignmentFlag.AlignLeft)
            | Qt.AlignmentFlag.AlignVCenter
        )
        self.setFrame(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.textEdited.connect(self.typed)
        self.editingFinished.connect(picker.refresh)

    def typed(self, text):
        if not text.isdigit():
            return
        number, value = int(text), self.picker.time()
        if self.kind == "hour" and 1 <= number <= 12:
            pm = value.hour() >= 12
            self.picker.set_parts(number % 12 + (12 if pm else 0), value.minute(), typing=True)
        elif self.kind == "minute" and number <= 59:
            self.picker.set_parts(value.hour(), number, typing=True)

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        if key not in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            return super().keyPressEvent(event)
        up = key == Qt.Key.Key_Up
        value = self.picker.time()
        if self.kind == "hour":
            hour = (value.hour() % 12 + (1 if up else -1)) % 12
            self.picker.set_parts(hour + (12 if value.hour() >= 12 else 0), value.minute())
        else:
            step = 1 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else SNAP
            minute = value.minute()
            minute = (minute // step + 1) * step if up else (-(-minute // step) - 1) * step
            self.picker.set_parts(value.hour(), minute % 60)
        self.selectAll()
        event.accept()

    def focusInEvent(self, event):  # noqa: N802
        super().focusInEvent(event)
        self.picker.face.active = self.kind
        self.picker.face.update()

    def focusOutEvent(self, event):  # noqa: N802
        super().focusOutEvent(event)
        if not isValid(self.picker):  # the window is closing
            return
        if self.picker.face.active == self.kind:
            self.picker.face.active = None
            self.picker.face.update()
        self.picker.refresh()


class Meridiem(QToolButton):
    """AM or PM. Space or a click switches; A and P choose directly."""

    def __init__(self, picker):
        super().__init__(picker)
        self.picker = picker
        self.setObjectName("ClockMeridiem")
        self.setAccessibleName("AM or PM")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: self.choose(not self.pm()))

    def pm(self):
        return self.picker.time().hour() >= 12

    def choose(self, pm):
        value = self.picker.time()
        self.picker.set_parts(value.hour() % 12 + (12 if pm else 0), value.minute())

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_A, Qt.Key.Key_P):
            self.choose(event.key() == Qt.Key.Key_P)
            return event.accept()
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.choose(not self.pm())
            return event.accept()
        super().keyPressEvent(event)


class ClockPicker(QWidget):
    timeChanged = Signal(QTime)
    timezoneChanged = Signal(str)

    def __init__(self, parent=None, *, label="Daily update time", compact=False):
        super().__init__(parent)
        self.label = label
        self.compact = compact
        self._time = QTime(9, 0)
        self._zone = system_timezone()
        self.setAccessibleName(label)

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        self.face = ClockFace(self)
        self.face.setAccessibleName(label)
        column.addWidget(self.face, 0, Qt.AlignmentFlag.AlignHCenter)
        # Compact: the digits and the zone share one row and the dial is left out. The hands
        # and the typed fields set the same time, so nothing is lost but the picture.
        self.face.setVisible(not compact)

        # "9:30 AM" set as one time: the hour, colon and minutes sit tight together.
        row = QHBoxLayout()
        row.setSpacing(0)
        row.addStretch()
        self.hour_field = TimePart(self, "hour")
        self.colon = QLabel(":")
        self.colon.setObjectName("ClockColon")
        self.colon.setTextFormat(Qt.TextFormat.PlainText)
        self.minute_field = TimePart(self, "minute")
        self.meridiem = Meridiem(self)
        # The app style sheet sets every widget's font size, so the digits set theirs there
        # too. Tabular figures keep every digit the same width, so the time never shifts.
        family = title_font_family()
        digits = f"font-family: '{family}'; font-size: 24px; font-weight: 600;"
        self.digits = QFont(family)
        self.digits.setPixelSize(24)
        self.digits.setWeight(QFont.Weight.DemiBold)
        self.digits.setFeature(QFont.Tag("tnum"), 1)
        for part in (self.hour_field, self.colon, self.minute_field):
            part.setFont(self.digits)
        self.colon.setStyleSheet(f"QLabel {{ {digits} padding: 0 0 2px 0; }}")
        metrics = QFontMetrics(self.digits)
        self.colon.setFixedWidth(metrics.horizontalAdvance(":") + 2)
        self.colon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.minute_field.setFixedWidth(metrics.horizontalAdvance("00") + 2 * PART_MARGIN)
        row.addWidget(self.hour_field)
        row.addWidget(self.colon)
        row.addWidget(self.minute_field)
        row.addSpacing(4)
        row.addWidget(self.meridiem)
        row.addStretch()
        if compact:
            row.setContentsMargins(0, 0, 0, 0)
            line = QHBoxLayout()
            line.setSpacing(12)
            line.addLayout(row)
            column.addLayout(line)
        else:
            column.addLayout(row)

        self.zone = ChoiceBox(self)
        self.zone.setObjectName("ClockZone")
        self.zone.setFixedHeight(44)
        self.zone.setEditable(True)
        self.zone.setInsertPolicy(ChoiceBox.InsertPolicy.NoInsert)
        self.zone.setAccessibleName("Time zone")
        self.zone.setToolTip("Type to search time zones")
        for name in timezone_names(self._zone):
            self.zone.addItem(name.replace("_", " "), name)
        completer = QCompleter(self.zone.model(), self.zone)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.zone.setCompleter(completer)
        self.zone.setCurrentIndex(self.zone.findData(self._zone))
        self.zone.currentIndexChanged.connect(self.zone_chosen)
        self.zone.lineEdit().editingFinished.connect(self.show_zone)
        if compact:
            line.addWidget(self.zone, 1)
        else:
            column.addWidget(self.zone)

        QWidget.setTabOrder(self.hour_field, self.minute_field)
        QWidget.setTabOrder(self.minute_field, self.meridiem)
        QWidget.setTabOrder(self.meridiem, self.zone)
        # Styled one by one: a style sheet on the picker would hide its palette from the face.
        for part in (self.hour_field, self.minute_field):
            part.setStyleSheet(
                f"QLineEdit {{ {digits} background: transparent; border: none;"
                " border-radius: 8px; padding: 0; }"
                " QLineEdit:focus { background: palette(highlight); }"
            )
        self.meridiem.setStyleSheet(
            "QToolButton { background: transparent; border: none; border-radius: 8px;"
            " padding: 4px 6px; font-size: 15px; font-weight: 600; }"
            " QToolButton:hover { background: palette(midlight); }"
            " QToolButton:focus { background: palette(highlight); }"
        )
        self.restyle()
        self.refresh()

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self.restyle()

    def restyle(self):
        """The time zone field: the same filled field in light and dark, from theme tokens."""
        t = theme_of(self)
        self.zone.setStyleSheet(
            f"QComboBox#ClockZone {{ background: {t.surface}; color: {t.text};"
            f" border: 1px solid {t.border}; border-radius: 8px; padding: 0 12px;"
            " }"
            f" QComboBox#ClockZone:focus {{ border: 1px solid {t.accent}; }}"
            " QComboBox#ClockZone::drop-down { border: none; width: 30px;"
            " background: transparent; }"
            f" QComboBox#ClockZone QLineEdit {{ background: transparent; color: {t.text};"
            " border: none; border-radius: 0; padding: 0; }"
        )

    def part(self, kind):
        return self.hour_field if kind == "hour" else self.minute_field

    def time(self):
        return QTime(self._time)

    def setTime(self, value):  # noqa: N802
        if value.isValid():
            self.set_parts(value.hour(), value.minute())

    def set_parts(self, hour, minute, *, typing=False):
        value = QTime(hour, minute)
        changed = value != self._time
        self._time = value
        self.refresh(keep=self.focusWidget() if typing else None)
        if changed:
            self.timeChanged.emit(QTime(value))

    def timezone(self):
        return self._zone

    def setTimezone(self, name):  # noqa: N802
        if name == self._zone or not _valid(name):
            return
        index = self.zone.findData(name)
        if index < 0:
            self.zone.addItem(name.replace("_", " "), name)
            index = self.zone.count() - 1
        self.zone.setCurrentIndex(index)  # zone_chosen does the rest

    def zone_chosen(self, index):
        name = self.zone.itemData(index)
        if not name or name == self._zone:
            return
        self._zone = name
        self.refresh()
        self.timezoneChanged.emit(name)

    def show_zone(self):
        """Typing that matched nothing goes back to the zone in use."""
        index = self.zone.findData(self._zone)
        if self.zone.currentIndex() != index:
            self.zone.setCurrentIndex(index)
        self.zone.lineEdit().setText(self.zone.itemText(index))

    def text(self):
        return time_text(self._time)

    def refresh(self, keep=None):
        value = self._time
        if keep is not self.hour_field:
            self.hour_field.setText(str(value.hour() % 12 or 12))
        if keep is not self.minute_field:
            self.minute_field.setText(f"{value.minute():02d}")
        self.meridiem.setText("PM" if value.hour() >= 12 else "AM")
        # The hour takes only the room its digits need, so "9:30" reads as one time.
        metrics = QFontMetrics(self.digits)
        shown = self.hour_field.text() or "0"
        self.hour_field.setFixedWidth(metrics.horizontalAdvance(shown) + 2 * PART_MARGIN)
        description = f"{self.label}: {self.text()}, {zone_label(self._zone)}"
        for widget in (self, self.face):
            widget.setAccessibleDescription(description)
        self.face.setToolTip(description)
        self.face.update()
