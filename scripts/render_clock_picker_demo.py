"""Render looping GIFs of the daily update clock being used, in light and dark.

    QT_QPA_PLATFORM=offscreen uv run python scripts/render_clock_picker_demo.py [output folder]

The real widget is driven through a scripted sequence and grabbed frame by frame. A small
ring marks where the pointer is, filled while it is pressed, and a caption names each step.
GIFs are written with a small built-in encoder, so no imaging library is needed.
Nothing here signs in, reaches the network or touches app settings.
"""

import math
import struct
import sys
from collections import Counter
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, Qt, QTime
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPen
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from aedrova.desktop.clock_picker import ClockPicker
from aedrova.desktop.materials import system_font
from aedrova.desktop.theme import DARK, LIGHT, palette, stylesheet

DEFAULT_OUTPUT = Path.home() / "Documents" / "Aedrova" / "outputs" / "clock-picker"
SIZE = (360, 420)
DELAY = 6  # hundredths of a second per frame, about 17 frames a second


# A minimal GIF89a writer: one global palette, LZW, and only the changed area per frame.


def lzw(indices, depth=8):
    clear, end = 1 << depth, (1 << depth) + 1
    table = {bytes([i]): i for i in range(clear)}
    size, width, nxt = depth + 1, depth + 1, end + 1
    out, bits, count = bytearray(), 0, 0

    def emit(code):
        nonlocal bits, count
        bits |= code << count
        count += width
        while count >= 8:
            out.append(bits & 0xFF)
            bits >>= 8
            count -= 8

    emit(clear)
    word = b""
    for byte in indices:
        grown = word + bytes([byte])
        if grown in table:
            word = grown
            continue
        emit(table[word])
        if nxt < 4096:
            table[grown] = nxt
            nxt += 1
            if nxt > (1 << width) and width < 12:
                width += 1
        else:
            emit(clear)
            table = {bytes([i]): i for i in range(clear)}
            width, nxt = size, end + 1
        word = bytes([byte])
    if word:
        emit(table[word])
    emit(end)
    if count:
        out.append(bits & 0xFF)
    return bytes(out)


def blocks(data):
    return (
        b"".join(
            bytes([len(data[i : i + 255])]) + data[i : i + 255] for i in range(0, len(data), 255)
        )
        + b"\0"
    )


def palette_for(frames):
    """The 256 commonest colours across the frames, so greys and the accent stay exact."""
    counts = Counter()
    for image in frames[:: max(1, len(frames) // 12)]:
        rgb = image.convertToFormat(QImage.Format.Format_RGB32)
        data = bytes(rgb.constBits())
        counts.update(data[i : i + 3] for i in range(0, len(data), 4 * 3))  # every third pixel
    return [QColor(c[2], c[1], c[0]).rgb() for c, _ in counts.most_common(256)]


def write_gif(path, frames, delay=DELAY):
    width, height = frames[0].width(), frames[0].height()
    table = palette_for(frames)
    table += [0xFF000000] * (256 - len(table))
    rows = []
    for image in frames:
        indexed = image.convertToFormat(
            QImage.Format.Format_Indexed8, table, Qt.ImageConversionFlag.ThresholdDither
        )
        line = indexed.bytesPerLine()
        data = bytes(indexed.constBits())
        rows.append([data[y * line : y * line + width] for y in range(height)])
    out = bytearray(b"GIF89a")
    out += struct.pack("<HHBBB", width, height, 0xF7, 0, 0)
    out += b"".join(struct.pack("BBB", (c >> 16) & 255, (c >> 8) & 255, c & 255) for c in table)
    out += b"!\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"  # loop forever
    previous = None
    for current in rows:
        if previous is None:
            box = (0, 0, width, height)
        else:
            changed = [y for y in range(height) if current[y] != previous[y]]
            if not changed:
                box = (0, 0, 1, 1)
            else:
                top, bottom = changed[0], changed[-1] + 1
                left, right = width, 0
                for y in changed:
                    a, b = current[y], previous[y]
                    first = next(x for x in range(width) if a[x] != b[x])
                    last = next(x for x in range(width - 1, -1, -1) if a[x] != b[x])
                    left, right = min(left, first), max(right, last + 1)
                box = (left, top, right - left, bottom - top)
        x, y, w, h = box
        out += b"!\xf9\x04" + struct.pack("<BHBB", 0x04, delay, 0, 0)  # keep previous frame
        out += b"," + struct.pack("<HHHHB", x, y, w, h, 0)
        pixels = b"".join(current[row][x : x + w] for row in range(y, y + h))
        out += b"\x08" + blocks(lzw(pixels))
        previous = current
    out += b";"
    path.write_bytes(bytes(out))


class Stage(QWidget):
    """The picker, a caption naming the step, and a pointer marker drawn onto each frame."""

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.setAutoFillBackground(True)
        self.setFixedSize(*SIZE)
        column = QVBoxLayout(self)
        column.setContentsMargins(24, 20, 24, 14)
        column.setSpacing(10)
        self.picker = ClockPicker()
        column.addWidget(self.picker)
        self.caption = QLabel(" ")
        self.caption.setProperty("role", "muted")
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption.setStyleSheet("font-size: 12px;")
        column.addWidget(self.caption)
        self.frames = []
        self.pointer = None  # (point in stage coordinates, pressed)

    def shoot(self, count=1):
        QApplication.processEvents()
        image = self.grab().toImage()
        if self.pointer:
            point, pressed = self.pointer
            p = QPainter(image)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            ink = QColor(self.theme.text)
            ink.setAlpha(150)
            p.setPen(QPen(ink, 1.5))
            fill = QColor(self.theme.text)
            fill.setAlpha(70 if pressed else 0)
            p.setBrush(fill)
            p.drawEllipse(point, 9.0, 9.0)
            p.end()
        self.frames.extend([image] * count)

    def say(self, text):
        self.caption.setText(text)

    # Pointer and keyboard, sent to the real widgets.

    def face_point(self, degrees, fraction):
        face = self.picker.face
        centre, radius = face.centre(), face.radius()
        angle = math.radians(degrees)
        return QPointF(
            centre.x() + math.sin(angle) * radius * fraction,
            centre.y() - math.cos(angle) * radius * fraction,
        )

    def send(self, kind, point, buttons=Qt.MouseButton.LeftButton):
        face = self.picker.face
        event = QMouseEvent(
            kind, point, face.mapToGlobal(point), Qt.MouseButton.LeftButton, buttons,
            Qt.KeyboardModifier.NoModifier,
        )  # fmt: skip
        QApplication.sendEvent(face, event)
        self.pointer = (
            QPointF(face.mapTo(self, point.toPoint())),
            kind != QEvent.Type.MouseButtonRelease,
        )

    def drag(self, start, end, fraction, steps):
        self.send(QEvent.Type.MouseButtonPress, self.face_point(start, fraction))
        self.shoot(2)
        for step in range(1, steps + 1):
            angle = start + (end - start) * step / steps
            self.send(QEvent.Type.MouseMove, self.face_point(angle % 360, fraction))
            self.shoot()
        self.send(
            QEvent.Type.MouseButtonRelease, self.face_point(end % 360, fraction),
            Qt.MouseButton.NoButton,
        )  # fmt: skip
        self.shoot(3)

    def click_face(self, degrees, fraction):
        point = self.face_point(degrees, fraction)
        self.send(QEvent.Type.MouseMove, point, Qt.MouseButton.NoButton)
        self.pointer = (self.pointer[0], False)
        self.shoot(3)
        self.send(QEvent.Type.MouseButtonPress, point)
        self.shoot(2)
        self.send(QEvent.Type.MouseButtonRelease, point, Qt.MouseButton.NoButton)
        self.shoot(5)

    def click_widget(self, widget):
        centre = widget.rect().center()
        self.pointer = (QPointF(widget.mapTo(self, centre)), False)
        self.shoot(3)
        self.pointer = (self.pointer[0], True)
        self.shoot(2)
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=centre)
        self.pointer = (self.pointer[0], False)
        self.shoot(4)

    def type_into(self, field, text):
        field.setFocus()
        field.selectAll()
        self.shoot(2)
        for character in text:
            QTest.keyClick(field, character)
            self.shoot(3)

    def key(self, widget, key, times):
        widget.setFocus()
        self.shoot(2)
        for _ in range(times):
            QTest.keyClick(widget, key)
            self.shoot(3)


def perform(stage):
    picker = stage.picker
    picker.setTime(QTime(11, 40))
    picker.setTimezone("America/Los_Angeles")
    stage.say("11:40 AM, Pacific Time")
    for field in (picker.hour_field, picker.minute_field):
        field.clearFocus()  # start with nothing focused, so no hand is lit
    stage.shoot(4)

    stage.say("Drag the minute hand past 12: the hour stays at 11")
    stage.drag(240, 420, 0.85, 18)  # :40 round past 12 to :10

    stage.say("Click near the centre to set the hour")
    stage.click_face(210, 0.35)  # 7

    stage.say("Switch AM to PM: the hands stay put")
    stage.click_widget(picker.meridiem)
    stage.pointer = None

    stage.say("Type the time: 9, then 30")
    stage.type_into(picker.hour_field, "9")
    stage.type_into(picker.minute_field, "30")
    stage.shoot(3)

    stage.say("Search for a time zone")
    line = picker.zone.lineEdit()
    picker.zone.setFocus()
    for count in range(1, len("Tokyo") + 1):
        line.setText("Tokyo"[:count])
        stage.shoot(2)
    picker.setTimezone("Asia/Tokyo")
    stage.shoot(6)

    stage.say("Arrow keys: minutes step by 5, then the hour")
    stage.key(picker.minute_field, Qt.Key.Key_Up, 3)
    stage.key(picker.hour_field, Qt.Key.Key_Up, 1)
    picker.minute_field.clearFocus()
    picker.hour_field.clearFocus()
    stage.say(picker.accessibleDescription())
    stage.shoot(8)


def render(theme, output):
    app = QApplication.instance()
    app.setPalette(palette(theme))
    app.setStyleSheet(stylesheet(theme))
    stage = Stage(theme)
    stage.show()
    stage.activateWindow()
    QApplication.processEvents()
    stage.picker.setTime(QTime(9, 30))
    stage.picker.setTimezone("America/Los_Angeles")
    if QApplication.focusWidget():
        QApplication.focusWidget().clearFocus()  # the still shows the clock at rest
    stage.shoot()
    stage.frames[-1].save(str(output / f"clock-{theme.name}.png"))
    stage.frames.clear()
    perform(stage)
    write_gif(output / f"clock-{theme.name}.gif", stage.frames)
    stage.close()
    return len(stage.frames)


def main():
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    output.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv[:1])
    app.setFont(system_font())
    for theme in (LIGHT, DARK):
        frames = render(theme, output)
        seconds = frames * DELAY / 100
        print(f"{output / f'clock-{theme.name}.gif'}: {frames} frames, {seconds:.1f} s")


if __name__ == "__main__":
    main()
