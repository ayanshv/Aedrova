"""The composer's reasoning-effort chip: one click from the composer, beside the model.

It shows only while the chosen model offers effort levels, and opens a small popover with
the effort slider. A level applies as soon as it is picked and is remembered per model.
"""

from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

HEADING = "Reasoning effort"
NOTE = "More effort thinks longer before answering."


class StopLabels(QWidget):
    """Each level's name under its stop on the slider; the chosen one reads strongest.

    Clicking a name picks that level, like clicking its stop.
    """

    def __init__(self, reason):
        super().__init__()
        self.reason = reason
        self.setFixedHeight(18)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        reason.slider.changed.connect(lambda _index: self.update())

    def spots(self):
        """(rect, index) for each label, kept inside the widget at both ends."""
        metrics = QFontMetrics(self.label_font(False))
        slider = self.reason.slider
        result = []
        for index, name in enumerate(self.reason.labels()):
            width = metrics.horizontalAdvance(name) + 4
            # The slider is a sibling, not a parent: map through the screen.
            x = self.mapFromGlobal(slider.mapToGlobal(QPoint(slider.stop_x(index), 0))).x()
            left = min(max(0, x - width / 2), self.width() - width)
            result.append((QRectF(left, 0, width, self.height()), index))
        return result

    def label_font(self, chosen):
        font = self.font()
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.DemiBold if chosen else QFont.Weight.Normal)
        return font

    def paintEvent(self, event):  # noqa: N802
        from aedrova.desktop.model_panel import colors

        t = colors(self)
        p = QPainter(self)
        names = self.reason.labels()
        chosen = self.reason.slider.index
        for rect, index in self.spots():
            p.setFont(self.label_font(index == chosen))
            p.setPen(QColor(t.text if index == chosen else t.muted))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, names[index])

    def mouseReleaseEvent(self, event):  # noqa: N802
        point = event.position()
        for rect, index in self.spots():
            if rect.adjusted(-4, -4, 4, 4).contains(point):
                self.reason.click(self.reason.values[index])
                return
        super().mouseReleaseEvent(event)


class EffortPopover(QFrame):
    def __init__(self, chip):
        super().__init__(chip, Qt.WindowType.Popup)
        from aedrova.desktop.model_panel import EffortRow

        self.chip = chip
        self.setObjectName("EffortPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(29, 24, 29, 30)
        layout.setSpacing(0)
        # "Reasoning effort" with the chosen level on the right; the slider says it twice
        # otherwise, so the row's own caption and warning are not used here.
        top = QHBoxLayout()
        self.heading = QLabel(HEADING)
        self.heading.setObjectName("PanelHeading")
        self.level = QLabel()
        self.level.setObjectName("EffortLevel")
        top.addWidget(self.heading)
        top.addStretch()
        top.addWidget(self.level)
        self.reason = EffortRow()
        self.reason.inline = False
        self.reason.caption.hide()
        self.reason.warning.hide()
        self.stops = StopLabels(self.reason)
        # One line under the slider: the note, or the Extra high warning in its place, so the
        # popover never changes height.
        self.footer = QLabel(NOTE)
        self.footer.setObjectName("EffortNote")
        self.footer.setWordWrap(True)
        self.footer.setMinimumHeight(QFontMetrics(self.footer.font()).height() * 2)
        self.footer.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        layout.addSpacing(12)
        layout.addWidget(self.reason)
        layout.addSpacing(6)
        layout.addWidget(self.stops)
        layout.addSpacing(10)
        layout.addWidget(self.footer)
        self.reason.picked.connect(self.pick)
        self.reason.slider.changed.connect(self.show_level)
        self.restyle()

    def show_level(self, index=None):
        from aedrova.desktop.model_panel import EXTRA_HIGH_WARNING

        values = self.reason.values
        index = self.reason.slider.index if index is None else index
        level = values[index] if 0 <= index < len(values) else None
        self.level.setText(self.reason.labels()[index] if values else "")
        heavy = level == "xhigh"
        self.footer.setText(EXTRA_HIGH_WARNING if heavy else NOTE)
        self.footer.setProperty("warning", heavy)
        self.footer.style().unpolish(self.footer)
        self.footer.style().polish(self.footer)

    def restyle(self):
        from aedrova.desktop.model_panel import colors

        t = colors(self.chip)
        warning = "#F7BD76" if t.name == "dark" else "#985006"
        self.setStyleSheet(f"""
        QFrame#EffortPanel {{ background:transparent; border:none; }}
        #EffortPanel QLabel {{ background:transparent; border:none; padding:0 2px; }}
        #EffortPanel QLabel#PanelHeading {{ color:{t.text}; font-size:13px; font-weight:600; }}
        #EffortPanel QLabel#EffortLevel {{ color:{t.secondary}; font-size:13px;
            font-weight:500; }}
        #EffortPanel QLabel#EffortNote {{ color:{t.muted}; font-size:11px; }}
        #EffortPanel QLabel#EffortNote[warning="true"] {{ color:{warning}; }}
        """)

    def paintEvent(self, event):  # noqa: N802
        from aedrova.desktop.popup_depth import paint_depth

        p = QPainter(self)
        paint_depth(p, self.rect(), self, hairline_enabled=False)

    def pick(self, level):
        picker = self.chip.picker
        picker.remember_effort(picker.currentIndex(), level)
        picker.effort = level

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)


class EffortChip(QWidget):
    """A small pill: the chosen level ("High"), or "Effort" while the level is Auto."""

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.popover = None
        self.setObjectName("EffortChip")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAccessibleName("Reasoning effort")
        self.hide()

    def levels(self):
        picker, index = self.picker, self.picker.currentIndex()
        if not 0 < index < len(picker.rows):
            return []
        return list(picker.rows[index].get("reasoning_efforts") or [])

    def text(self):
        from aedrova.desktop.model_panel import LEVEL_NAMES

        level = self.picker.effort
        return LEVEL_NAMES.get(level, str(level)) if level else "Effort"

    def sync(self):
        # Never shown before a layout places it: a parentless widget would open its own window.
        wanted = (
            self.parentWidget() is not None
            and not self.picker.isHidden()
            and self.picker.isEnabled()
            and bool(self.levels())
        )
        self.setToolTip(f"Reasoning effort: {self.text()}")
        self.setAccessibleDescription(self.text())
        if self.isVisible() != wanted:
            self.setVisible(wanted)
        if not wanted and self.popover is not None:
            self.popover.close()
        self.updateGeometry()
        self.update()

    def font_for_label(self):
        font = self.font()
        font.setPixelSize(13)
        font.setWeight(font.Weight.Medium)
        return font

    def sizeHint(self):  # noqa: N802
        width = QFontMetrics(self.font_for_label()).horizontalAdvance(self.text())
        return QSize(9 + width + 23 + 1, 30)

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, event):  # noqa: N802
        from aedrova.desktop.icons import icon
        from aedrova.desktop.model_panel import colors

        t = colors(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        open_now = self.popover is not None and self.popover.isVisible()
        if self.underMouse() or self.hasFocus() or open_now:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.hover))
            p.drawRoundedRect(self.rect(), 8, 8)
        p.setFont(self.font_for_label())
        p.setPen(QColor(t.secondary))
        p.drawText(
            self.rect().adjusted(9, 0, -23, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.text(),
        )
        icon("chevron", t.secondary).paint(p, self.width() - 21, 8, 14, 14)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.open()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.open()
        else:
            super().keyPressEvent(event)

    def open(self):
        levels = self.levels()
        if not levels:
            return
        if self.popover is None:
            self.popover = EffortPopover(self)
        popover = self.popover
        popover.restyle()
        popover.reason.set_levels(levels, self.picker.effort)
        popover.reason.caption.hide()
        popover.show_level()
        popover.resize(340, popover.sizeHint().height())
        popover.adjustSize()
        popover.resize(340, popover.height())
        # Above the chip, its right edge in line with the chip's, kept on screen.
        screen = self.screen().availableGeometry()
        anchor = self.mapToGlobal(self.rect().topRight())
        right = screen.right() - popover.width()
        x = max(screen.left(), min(anchor.x() - popover.width() + 17, right))
        y = anchor.y() - popover.height() + 17
        if y < screen.top():
            y = self.mapToGlobal(self.rect().bottomLeft()).y() - 10
        popover.move(x, y)
        popover.show()
        popover.reason.slider.setFocus()
        self.update()
