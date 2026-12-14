"""Choose a provider, then one of its models, without expanding the composer.

The panel opens on Aedrova Auto, the recommended choice, and one row per provider. A provider
row opens that provider's models, with a row back to the providers. Search looks across every
provider and model.
"""

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

KIND = Qt.ItemDataRole.UserRole + 1  # "provider", "back" or None for a model or header
VENDOR = Qt.ItemDataRole.UserRole + 2

HEADING = "Main agent model"
SCOPE = "Changes apply to the main agent. Each Bud has independent model settings."
AUTO_LINE = "Picks the right model for each task"
AUTO_TIP = "Matches each task to a suitable model, balancing capability, speed and AI allowance."
MANUAL = "Or choose a model"
AUTO_HEIGHT, MODEL_HEIGHT, STEP_HEIGHT = 56, 46, 34
# The panel grows with its list up to this height, then the list scrolls.
PANEL_MAX_HEIGHT = 600
# Room for a back row and about two models, so a one-model provider never looks cramped.
LIST_MIN_HEIGHT = STEP_HEIGHT + 2 * MODEL_HEIGHT + 12

MARKS = dict(
    zip(
        (
            "OpenAI",
            "Anthropic",
            "Google",
            "xAI",
            "DeepSeek",
            "Qwen",
            "Z.ai",
            "Moonshot AI",
            "Mistral",
            "MiniMax",
        ),
        "openai claude gemini grok deepseek qwen zai moonshot mistral minimax".split(),
        strict=True,
    )
)


def model_icon(picker, index, theme):
    if index < 0 or index >= len(picker.rows):
        return QIcon()
    vendor = picker.rows[index].get("vendor", "") if index else "Aedrova"
    return _mark(vendor, theme.text if theme.name == "dark" else "")


@lru_cache(maxsize=32)
def _mark(vendor, tint):
    if vendor == "Aedrova":
        from aedrova.desktop.brand import brand_image

        return QIcon(QPixmap.fromImage(brand_image()))
    mark = MARKS.get(vendor)
    if not mark:
        return QIcon()
    path = Path(__file__).parent / "assets" / "models" / (mark + ".svg")
    result = QIcon(str(path))
    if tint and mark in ("openai", "grok", "moonshot", "zai"):
        pix = result.pixmap(32, 32)
        painter = QPainter(pix)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(pix.rect(), QColor(tint))
        painter.end()
        return QIcon(pix)
    return result


def auto_line(picker):
    """What Aedrova Auto does, in one line; a workspace without model tiers says its own."""
    rows = picker.rows
    if any(row.get("tier") for row in rows[1:]) or not rows:
        return AUTO_LINE
    return rows[0].get("description", AUTO_LINE)


def colors(widget):
    from aedrova.desktop.theme import DARK, LIGHT

    owner = widget.window()
    theme = getattr(owner, "theme", None)
    if hasattr(theme, "elevated"):
        return theme
    return (
        DARK if QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128 else LIGHT
    )


class Rows(QStyledItemDelegate):
    def __init__(self, panel):
        super().__init__(panel.models)
        self.panel = panel

    def lit(self, opt):
        """Grey under the pointer or on the row the arrow keys reached, not for being current."""
        if opt.state & QStyle.StateFlag.State_MouseOver:
            return True
        return bool(opt.state & QStyle.StateFlag.State_Selected and self.panel.models.keyed)

    def paint(self, p, opt, idx):
        from aedrova.desktop.icons import icon

        t = self.panel.theme
        n = idx.data(Qt.ItemDataRole.UserRole)
        r = opt.rect
        kind = idx.data(KIND)
        if kind:
            self.paint_step(p, opt, idx, kind)
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(opt.font)
        font.setPixelSize(12 if n is None else 13)
        font.setWeight(QFont.Weight.DemiBold if n is None else QFont.Weight.Medium)
        p.setFont(font)
        left = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        right = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
        if n is None:
            p.setPen(QColor(t.muted))
            p.drawText(r.adjusted(10, 4, 0, 0), left, idx.data())
            p.restore()
            return
        picker = self.panel.picker
        row = picker.rows[n]
        if self.lit(opt):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.hover))
            p.drawRoundedRect(r, 8, 8)
        mark = idx.data(Qt.ItemDataRole.DecorationRole)
        # Auto gets more air above its name and between its name and its description.
        lift = 2 if n else 8
        top = r.top() + lift + 10  # the first line's centre sits here
        if mark:
            mark.paint(p, r.left() + 10, top - 8, 16, 16)
        if n == picker.currentIndex():
            icon("check", t.accent).paint(p, r.right() - 23, r.center().y() - 8, 16, 16)
        title = row.get("label", picker.itemText(n).split(" · ")[0]) if n else "Aedrova Auto"
        first = QRectF(r.left() + 35, r.top() + lift, r.width() - 35 - 34, 20)
        gap = 20 if n else 22
        second = QRectF(r.left() + 35, first.top() + gap, r.width() - 35 - 34, r.height() - 26)
        small = QFont(font)
        small.setPixelSize(11)
        if not n:
            # Aedrova Auto: the name, a quiet Recommended tag and what it does.
            p.setPen(QColor(t.text))
            p.drawText(first, left, title)
            tag = "Recommended"
            small.setWeight(QFont.Weight.DemiBold)
            p.setFont(small)
            width = p.fontMetrics().horizontalAdvance(tag) + 12
            font_width = QFontMetrics(font).horizontalAdvance(title)
            pill = QRectF(first.left() + font_width + 8, first.center().y() - 8, width, 16)
            tint = QColor(t.accent)
            tint.setAlpha(36 if t.name == "dark" else 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tint)
            p.drawRoundedRect(pill, 8, 8)
            p.setPen(QColor(t.accent_text))
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, tag)
            small.setWeight(QFont.Weight.Normal)
            p.setFont(small)
            p.setPen(QColor(t.secondary))
            p.drawText(
                second,
                Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
                auto_line(picker),
            )
            p.restore()
            return
        from aedrova.desktop.model_picker import usage_level

        level = usage_level(row)
        tier = row.get("tier", "")
        p.setFont(small)
        metrics = p.fontMetrics()
        # First line: the name, with its usage level on the right.
        usage = f"{level} usage"
        p.setPen(
            QColor(("#F7BD76" if t.name == "dark" else "#985006") if level == "High" else t.muted)
        )
        p.drawText(first, right, usage)
        side = metrics.horizontalAdvance(usage)
        # Second line: its tier and what it is for.
        purpose = "  ·  ".join(part for part in (tier, row.get("description", "")) if part)
        if purpose:
            p.setPen(QColor(t.secondary))
            p.drawText(
                second.adjusted(0, -2, 0, 0),
                Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                metrics.elidedText(purpose, Qt.TextElideMode.ElideRight, int(second.width())),
            )
        p.setFont(font)
        p.setPen(QColor(t.text))
        box = first.adjusted(0, 0, -side - 12, 0)
        p.drawText(
            box,
            left,
            p.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, int(box.width())),
        )
        p.restore()

    def paint_step(self, p, opt, idx, kind):
        """A provider row (mark, name, count and a chevron) or the row back to providers."""
        from aedrova.desktop.icons import icon

        t = self.panel.theme
        r = opt.rect
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.lit(opt):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.hover))
            p.drawRoundedRect(r, 8, 8)
        font = QFont(opt.font)
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.Medium)
        p.setFont(font)
        middle = r.center().y()
        left = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        right = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
        if kind == "back":
            icon("chevron_left", t.muted).paint(p, r.left() + 8, middle - 8, 16, 16)
            p.setPen(QColor(t.secondary))
            p.drawText(r.adjusted(30, 0, 0, 0), left, idx.data())
            p.restore()
            return
        mark = idx.data(Qt.ItemDataRole.DecorationRole)
        if mark:
            mark.paint(p, r.left() + 10, middle - 8, 16, 16)
        icon("chevron_right", t.muted).paint(p, r.right() - 23, middle - 8, 16, 16)
        count = idx.data(Qt.ItemDataRole.ToolTipRole) or ""
        picker = self.panel.picker
        chosen = picker.rows[picker.currentIndex()].get("vendor") if picker.currentIndex() else None
        font.setPixelSize(11)
        p.setFont(font)
        p.setPen(QColor(t.muted))
        p.drawText(r.adjusted(0, 0, -32, 0), right, count)
        width = p.fontMetrics().horizontalAdvance(count)
        if chosen == idx.data(VENDOR):
            icon("check", t.accent).paint(p, r.right() - 54 - width, middle - 8, 16, 16)
        font.setPixelSize(13)
        p.setFont(font)
        p.setPen(QColor(t.text))
        p.drawText(r.adjusted(35, 0, -60 - width, 0), left, idx.data())
        p.restore()


class ModelList(QListWidget):
    """Keep trackpad momentum and wheel ticks inside the open picker."""

    wheel_remainder = 0
    keyed = False  # the arrow keys moved the current row since the pointer last moved

    def keyPressEvent(self, event):  # noqa: N802
        self.keyed = True
        super().keyPressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self.keyed:
            self.keyed = False
            self.viewport().update()
        super().mouseMoveEvent(event)

    def wheelEvent(self, event):  # noqa: N802
        event.accept()
        bar = self.verticalScrollBar()
        if not event.pixelDelta().isNull():
            self.wheel_remainder = 0
            distance = event.pixelDelta().y()
        else:
            # A conventional wheel notch is 120 units. Preserve partial ticks.
            total = self.wheel_remainder + event.angleDelta().y() * 35
            distance = int(total / 120)
            self.wheel_remainder = total - distance * 120
        bar.setValue(bar.value() - distance)


RECENT_LIMIT = 3
EXTRA_HIGH_WARNING = "Extra high uses much more of your allowance and takes longer to reply."
LEVEL_NAMES = {
    None: "Auto",
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "Extra high",
}


class EffortSlider(QWidget):
    """A track of stops with a knob. The knob follows the pointer while it is down,
    then settles on the nearest stop."""

    changed = Signal(int)  # the stop under the knob while it moves
    picked = Signal(int)  # the stop the user let go on

    TRACK = 24
    KNOB = 20
    PAD = 2  # knob inset inside the track

    def __init__(self):
        super().__init__()
        self.setObjectName("EffortSlider")
        self.setAccessibleName("Reasoning effort")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(self.TRACK + 4)
        self.setMinimumWidth(150)
        self.stops = 0
        self.index = 0
        self.knob = 0.0  # knob centre, in pixels
        self.dragging = False
        from PySide6.QtCore import QVariantAnimation

        from aedrova.desktop import motion

        self.settle = QVariantAnimation(self)
        self.settle.setDuration(motion.RELEASE)
        self.settle.setEasingCurve(motion.ease_out())
        self.settle.valueChanged.connect(self._move_knob)

    def count(self):
        return self.stops

    def set_stops(self, count, index):
        self.stops = count
        self.index = max(0, min(index, count - 1))
        self.settle.stop()
        self.knob = self.stop_x(self.index)
        self.update()

    def stop_x(self, index):
        left = self.PAD + self.KNOB / 2 + 1
        right = self.width() - left
        if self.stops < 2:
            return int(left)
        return int(round(left + (right - left) * index / (self.stops - 1)))

    def nearest(self, x):
        if self.stops < 2:
            return 0
        return min(range(self.stops), key=lambda i: abs(self.stop_x(i) - x))

    def _clamp(self, x):
        return max(self.stop_x(0), min(x, self.stop_x(self.stops - 1)))

    def _move_knob(self, x):
        self.knob = float(x)
        self.update()

    def go(self, index, *, emit=True):
        from aedrova.desktop import motion

        index = max(0, min(index, self.stops - 1))
        target = self.stop_x(index)
        self.settle.stop()
        if motion.reduced() or not self.isVisible():
            self._move_knob(target)
        else:
            self.settle.setStartValue(float(self.knob))
            self.settle.setEndValue(float(target))
            self.settle.start()
        moved = index != self.index
        self.index = index
        self.changed.emit(index)
        if emit and moved:
            self.picked.emit(index)

    def resizeEvent(self, event):  # noqa: N802
        self.settle.stop()
        self.knob = self.stop_x(self.index)
        super().resizeEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self.stops:
            return
        self.settle.stop()
        self.dragging = True
        self._move_knob(self._clamp(event.position().x()))
        self.changed.emit(self.nearest(self.knob))

    def mouseMoveEvent(self, event):  # noqa: N802
        if self.dragging:
            # Direct manipulation: the knob is the pointer, no easing.
            self._move_knob(self._clamp(event.position().x()))
            self.changed.emit(self.nearest(self.knob))

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self.dragging:
            self.dragging = False
            self.go(self.nearest(self._clamp(event.position().x())))

    def keyPressEvent(self, event):  # noqa: N802
        step = {
            Qt.Key.Key_Left: self.index - 1,
            Qt.Key.Key_Down: self.index - 1,
            Qt.Key.Key_Right: self.index + 1,
            Qt.Key.Key_Up: self.index + 1,
            Qt.Key.Key_Home: 0,
            Qt.Key.Key_End: self.stops - 1,
        }.get(event.key())
        if step is None or not self.stops:
            super().keyPressEvent(event)
            return
        self.go(step)

    def paintEvent(self, event):  # noqa: N802
        t = colors(self)
        dark = t.name == "dark"
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        top = (self.height() - self.TRACK) / 2
        track = QRectF(0.5, top + 0.5, self.width() - 1, self.TRACK - 1)
        p.setPen(QPen(QColor(t.border), 1))
        p.setBrush(QColor(t.hover))
        p.drawRoundedRect(track, self.TRACK / 2, self.TRACK / 2)
        p.setPen(Qt.PenStyle.NoPen)
        centre = self.height() / 2
        # The accent fills the track up to the knob, so the chosen level reads as an amount.
        filled = QRectF(track.left(), track.top(), self.knob + self.KNOB / 2 + 1, track.height())
        p.setBrush(QColor(t.accent))
        p.drawRoundedRect(filled, self.TRACK / 2, self.TRACK / 2)
        for i in range(self.stops):
            on_fill = self.stop_x(i) < self.knob
            dot = QColor("#ffffff") if on_fill else QColor(t.muted)
            if on_fill:
                dot.setAlpha(110)
            p.setBrush(dot)
            p.drawEllipse(QPointF(self.stop_x(i), centre), 2.5, 2.5)
        knob = QRectF(self.knob - self.KNOB / 2, centre - self.KNOB / 2, self.KNOB, self.KNOB)
        shadow = QColor(0, 0, 0, 90 if dark else 40)
        p.setBrush(shadow)
        p.drawEllipse(knob.translated(0, 1).adjusted(-0.5, -0.5, 0.5, 0.5))
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(knob)


class EffortRow(QWidget):
    """Reasoning effort for the chosen model, shown in the composer's effort popover."""

    picked = Signal(object)
    inline = True  # its own caption and warning; a host showing them itself turns this off

    def __init__(self):
        super().__init__()
        self.setObjectName("EffortRow")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        column.addLayout(layout)
        self.warning = QLabel(EXTRA_HIGH_WARNING)
        self.warning.setObjectName("EffortWarning")
        self.warning.setWordWrap(True)
        self.warning.hide()
        column.addWidget(self.warning)
        self.caption = QLabel("Effort")
        self.caption.setObjectName("EffortCaption")
        # Room for the longest level, so the track does not shift while dragging.
        self.caption.setMinimumWidth(
            self.caption.fontMetrics().horizontalAdvance("Effort · Extra high") + 6
        )
        self.slider = EffortSlider()
        layout.addWidget(self.caption)
        layout.addWidget(self.slider, 1)
        self.values = []
        self.slider.changed.connect(self._show)
        self.slider.picked.connect(lambda i: self.picked.emit(self.values[i]))

    def _show(self, index):
        name = LEVEL_NAMES.get(self.values[index], str(self.values[index]))
        self.caption.setText("Effort · " + name)
        self.slider.setAccessibleDescription(
            name + (". " + EXTRA_HIGH_WARNING if self.values[index] == "xhigh" else "")
        )
        self.warning.setVisible(self.inline and self.values[index] == "xhigh")

    def set_levels(self, levels, current):
        self.values = [None, *levels] if levels else []
        index = self.values.index(current) if current in self.values else 0
        self.slider.set_stops(len(self.values), index)
        self.slider.setEnabled(True)
        self.slider.setToolTip("")
        if self.values:
            self._show(index)
        self.setVisible(bool(levels))

    def show_locked(self, stops=5):
        """Auto, or a model without levels: keep the control in view, dimmed, so it is found."""
        self.values = [None]
        self.slider.set_stops(stops, 0)
        self.slider.setEnabled(False)
        self.slider.setToolTip("Pick a model to set its reasoning effort.")
        self._show(0)
        self.show()

    def levels(self):
        return list(self.values)

    def labels(self):
        return [LEVEL_NAMES.get(v, str(v)) for v in self.values]

    def value(self):
        return self.values[self.slider.index] if self.values else None

    def choose(self, level):
        if level in self.values:
            self.slider.go(self.values.index(level), emit=False)

    def click(self, level):
        if level in self.values:
            self.slider.go(self.values.index(level))


class ModelPanel(QFrame):
    vendor = None  # the provider whose models are shown; None shows the providers

    def __init__(self, picker):
        super().__init__(picker, Qt.WindowType.Popup)
        self.picker = picker
        self.setObjectName("ModelPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        # The shared popup painter already supplies the rounded edge and shadow.
        self.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setLineWidth(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(29, 25, 29, 34)
        layout.setSpacing(5)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search models or providers")
        self.search.setClearButtonEnabled(True)
        # One heading for the panel; its subtitle says what the choice reaches, once.
        self.heading = QLabel(HEADING)
        self.heading.setObjectName("PanelHeading")
        self.scope = QLabel(SCOPE)
        self.scope.setObjectName("PanelScope")
        self.scope.setWordWrap(True)
        self.models = ModelList()
        self.models.setFrameShape(QFrame.Shape.NoFrame)
        self.search.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        self.models.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        self.models.setItemDelegate(Rows(self))
        self.models.setMouseTracking(True)
        self.models.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.models.setCursor(Qt.CursorShape.PointingHandCursor)
        self.models.setIconSize(QSize(17, 17))
        self.models.setSpacing(1)
        self.models.setAccessibleName("Available models")
        self.models.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(32)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.heading)
        layout.addWidget(self.scope)
        layout.addSpacing(6)
        for widget in (self.search, self.models, self.detail):
            layout.addWidget(widget)
        bottom = QHBoxLayout()
        self.apply = QPushButton("Done")
        self.apply.setObjectName("ApplyModel")
        self.favorite = QPushButton("☆")
        self.favorite.setAccessibleName("Toggle favorite model")
        self.favorite.clicked.connect(self.toggle)
        bottom.addWidget(self.favorite)
        bottom.addStretch()
        bottom.addWidget(self.apply)
        layout.addLayout(bottom)
        self.models.currentItemChanged.connect(self.describe)
        self.models.itemClicked.connect(self.accept)
        self.models.itemActivated.connect(self.accept)
        self.restyle()
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.accept)
        self.apply.clicked.connect(self.accept)
        self.filter("")
        self.search.setFocus()

    def paintEvent(self, event):  # noqa: N802
        from aedrova.desktop.popup_depth import paint_depth

        p = QPainter(self)
        paint_depth(p, self.rect(), self, hairline_enabled=False)

    def restyle(self):
        from aedrova.desktop.icons import icon

        self.theme = t = colors(self.picker)
        if not hasattr(self, "search_icon"):
            self.search_icon = self.search.addAction(
                icon("search", t.muted), QLineEdit.ActionPosition.LeadingPosition
            )
        self.search_icon.setIcon(icon("search", t.muted))
        self.setStyleSheet(f"""
        QFrame#ModelPanel {{ background:transparent; border:none; }}
        #ModelPanel QListWidget, #ModelPanel QListWidget::item {{
            background:transparent; border:none; padding:0; outline:none; min-height:0; }}
        #ModelPanel QLineEdit {{ background:{t.surface}; color:{t.text}; font-size:13px;
            border:0; border-radius:8px; padding:5px; min-height:22px; }}
        #ModelPanel QLabel {{ color:{t.muted}; padding:5px 8px; font-size:12px;
            border-top:1px solid {t.border}; background:transparent; }}
        #ModelPanel QPushButton, #ModelPanel QComboBox {{ background:transparent;
            color:{t.secondary}; padding:3px 8px; font-size:12px; min-height:20px;
            border:none; border-radius:8px; }}
        #ModelPanel QPushButton:hover, #ModelPanel QComboBox:hover {{ background:{t.hover}; }}
        #ModelPanel QPushButton#ApplyModel {{ color:{t.accent_text}; font-weight:600; }}
        #ModelPanel QLabel#EffortWarning {{ border:none; padding:0 0 0 2px; font-size:12px;
            color:{"#F7BD76" if t.name == "dark" else "#985006"}; }}
        #ModelPanel QLabel#PanelHeading {{ border:none; padding:0 2px; color:{t.text};
            font-size:13px; font-weight:600; }}
        #ModelPanel QLabel#PanelScope {{ border:none; padding:0 2px; color:{t.muted};
            font-size:11px; }}
        #ModelPanel QLabel#EffortCaption {{ border:none; padding:0 0 0 2px; color:{t.secondary}; }}
        #ModelPanel QScrollBar:vertical {{ width:8px; margin:0; background:transparent; }}
        #ModelPanel QScrollBar::handle:vertical {{ background:{t.muted};
            border-radius:4px; min-height:26px; }}
        #ModelPanel QScrollBar::add-line:vertical, #ModelPanel QScrollBar::sub-line:vertical {{
            height:0; }}
        """)

    def wheelEvent(self, event):  # noqa: N802
        self.models.wheelEvent(event)

    def vendors(self):
        """Providers in catalog order, with how many models each offers."""
        counts = {}
        for row in self.picker.rows[1:]:
            if row.get("vendor"):
                counts[row["vendor"]] = counts.get(row["vendor"], 0) + 1
        return counts

    def open_vendor(self, vendor):
        # The rows, the footer and the panel's size change together: nothing paints until the
        # new view is in place, so the old footer never vanishes before the panel moves.
        self.setUpdatesEnabled(False)
        try:
            self.switch_vendor(vendor)
        finally:
            self.setUpdatesEnabled(True)

    def switch_vendor(self, vendor):
        self.vendor = vendor
        self.search.clear()
        self.filter("")
        if vendor is None:
            # Land back on the provider just left, so the keyboard keeps its place.
            for i in range(self.models.count()):
                if self.models.item(i).data(VENDOR) == getattr(self, "left", None):
                    self.models.setCurrentRow(i)
        self.left = vendor
        if self.isVisible():
            self.picker.place_panel()

    def list_height(self):
        """The height the current rows need, without scrolling."""
        models = self.models
        rows = sum(models.sizeHintForRow(i) for i in range(models.count()))
        return rows + 2 * models.spacing() * models.count() + 2 * models.frameWidth() + 4

    def fit(self, width, ceiling):
        """The panel height for its rows: short lists stay short, long ones scroll in ceiling.

        Sets the list's height and returns the panel's; the caller resizes and moves the panel
        in one step.
        """
        self.models.setFixedHeight(LIST_MIN_HEIGHT)
        self.setFixedWidth(width)
        layout = self.layout()
        layout.invalidate()
        layout.activate()
        chrome = layout.totalHeightForWidth(width) - LIST_MIN_HEIGHT
        room = max(LIST_MIN_HEIGHT, min(PANEL_MAX_HEIGHT, ceiling) - chrome)
        # A search keeps the full height, so results never land in a short provider's panel.
        wanted = room if getattr(self, "searching", False) else self.list_height()
        self.models.setFixedHeight(max(LIST_MIN_HEIGHT, min(wanted, room)))
        layout.invalidate()
        layout.activate()
        return layout.totalHeightForWidth(width)

    def step_item(self, text, kind, vendor=None):
        item = QListWidgetItem(text, self.models)
        item.setData(KIND, kind)
        item.setData(VENDOR, vendor)
        item.setSizeHint(QSize(0, STEP_HEIGHT))
        return item

    def filter(self, query):
        searching = bool(query.strip())
        changed = searching != getattr(self, "searching", False)
        self.searching = searching
        self.show_rows(query)
        # Resize when a search starts or ends, never per keystroke, so the panel holds still
        # while someone types.
        if changed and self.isVisible():
            self.setUpdatesEnabled(False)
            try:
                self.picker.place_panel()
            finally:
                self.setUpdatesEnabled(True)

    def show_rows(self, query):
        self.models.wheel_remainder = 0
        self.models.keyed = False
        self.models.scrollToTop()
        self.models.clear()
        vendors = self.vendors()
        if query.strip() or len(vendors) < 2:
            self.vendor = None if len(vendors) < 2 else self.vendor
            return self.listing(query)
        if self.vendor not in vendors:
            self.vendor = None
        if self.vendor is None:
            return self.providers(vendors)
        return self.listing("", only=self.vendor)

    def providers(self, vendors):
        # Each row already says how many models it has; the providers get the room instead.
        self.flat = False
        self.detail.hide()
        self.auto_item()
        self.header(MANUAL)
        for vendor, count in vendors.items():
            item = self.step_item(vendor, "provider", vendor)
            item.setIcon(_mark(vendor, self.theme.text if self.theme.name == "dark" else ""))
            item.setToolTip(f"{count} model" + ("" if count == 1 else "s"))
        current = self.picker.currentIndex()
        chosen = self.picker.rows[current].get("vendor") if current else None
        row = list(vendors).index(chosen) + 2 if chosen in vendors else 0
        self.models.setCurrentRow(row)
        self.apply.setEnabled(True)
        self.apply.hide()
        self.favorite.hide()
        # Fill in the footer for whichever row starts highlighted.
        self.describe(self.models.currentItem())

    def auto_item(self):
        auto = QListWidgetItem(self.picker.itemText(0), self.models)
        auto.setSizeHint(QSize(0, AUTO_HEIGHT))
        auto.setIcon(model_icon(self.picker, 0, self.theme))
        auto.setData(Qt.ItemDataRole.UserRole, 0)
        auto.setToolTip(
            f"{AUTO_TIP} {self.picker.rows[0].get('description', '')}"
            " You can still choose a model yourself."
        )
        return auto

    def header(self, text):
        header = QListWidgetItem(text, self.models)
        header.setFlags(Qt.ItemFlag.ItemIsEnabled)
        header.setSizeHint(QSize(0, 26))
        return header

    def listing(self, query, only=None):
        from aedrova.desktop.model_picker import USAGE_TIPS, usage_level

        self.detail.show()
        # Recent and Favorites sections only appear in the flat list of a one-provider catalog,
        # so starring is offered only there.
        self.flat = not query.strip() and not only
        if only:
            self.step_item("All providers", "back")
        needle = query.strip().casefold()
        if needle and not only:
            # Providers whose name matches come first, so a provider can be found by name too.
            for name, count in self.vendors().items():
                if needle in name.casefold():
                    item = self.step_item(name, "provider", name)
                    item.setIcon(_mark(name, self.theme.text if self.theme.name == "dark" else ""))
                    item.setToolTip(f"{count} model" + ("" if count == 1 else "s"))
        vendor = None
        current = first = None
        indexes = list(range(len(self.picker.rows)))
        if only:
            indexes = [i for i in indexes if i and self.picker.rows[i].get("vendor") == only]
        if not query and not only:
            for name in ("Recent", "Favorites"):
                keys = self.picker.read_list(name)
                if name == "Recent":
                    keys = keys[:RECENT_LIMIT]
                matches = [
                    i
                    for key in keys
                    for i, row in enumerate(self.picker.rows)
                    if row.get("id") == key
                ]
                if matches:
                    indexes[1:1] = [(name, i) for i in matches]
        for entry in indexes:
            index = entry[1] if isinstance(entry, tuple) else entry
            row = self.picker.rows[index]
            label = self.picker.itemText(index)
            group = entry[0] if isinstance(entry, tuple) else row.get("vendor", "")
            tier = row.get("tier", "")
            if query.strip().casefold() not in f"{group} {label} {tier}".casefold():
                continue
            if group and vendor != group and not only:
                vendor = group
                self.header(group)
            if not index:
                item = self.auto_item()
            else:
                item = QListWidgetItem(row.get("label", label))
                item.setSizeHint(QSize(0, MODEL_HEIGHT))
                item.setIcon(model_icon(self.picker, index, self.theme))
                item.setData(Qt.ItemDataRole.UserRole, index)
                purpose = row.get("description", "")
                tip = USAGE_TIPS[usage_level(row)]
                item.setToolTip(f"{purpose}\n{tip}" if purpose else tip)
                self.models.addItem(item)
            if first is None:
                first = item
            if index == self.picker.currentIndex() and current is None:
                current = item
        self.models.setCurrentItem(current or first)
        self.apply.setEnabled(first is not None)
        if first is None:
            self.apply.hide()
        if first is None:
            self.detail.setText("No matching models")
            self.favorite.hide()

    def describe(self, item):
        if item is None:
            return
        if item.data(KIND):
            vendor = item.data(VENDOR)
            # The back row says nothing of its own, so the footer keeps the model's text while
            # the row is pressed and the view is about to change.
            if vendor:
                self.detail.setText(f"{item.toolTip()} from {vendor}")
            for control in (self.apply, self.favorite):
                control.hide()
            return
        index = item.data(Qt.ItemDataRole.UserRole)
        if index is None:
            return
        row = self.picker.rows[index]
        self.favorite.setVisible(
            bool(index and self.picker.preferences and getattr(self, "flat", False))
        )
        self.favorite.setText("★" if row.get("id") in self.picker.read_list("Favorites") else "☆")
        text = row.get(
            "description", row.get("label", "Choose a model automatically for this task.")
        )
        if warning := self.picker.itemData(index, Qt.ItemDataRole.ToolTipRole):
            text = warning
        if index:
            from aedrova.desktop.model_picker import USAGE_TIPS, usage_level

            # The row already says what the model is for; the footer explains its usage.
            text = USAGE_TIPS[usage_level(row)]
        self.detail.setText(text)
        # A click picks the model, so the panel needs no Done button. Effort is set from the
        # composer's effort chip.
        self.apply.hide()

    def toggle(self):
        item = self.models.currentItem()
        if item and (index := item.data(Qt.ItemDataRole.UserRole)):
            key = self.picker.rows[index]["id"]
            keys = self.picker.read_list("Favorites")
            if key in keys:
                keys.remove(key)
            else:
                keys.append(key)
            self.picker.write_list("Favorites", keys)
            self.favorite.setText("★" if key in keys else "☆")

    def accept(self, clicked=None):
        item = clicked if isinstance(clicked, QListWidgetItem) else self.models.currentItem()
        if item is not None and item.data(KIND):
            self.open_vendor(item.data(VENDOR) if item.data(KIND) == "provider" else None)
            return
        if isinstance(clicked, QListWidgetItem) and clicked.data(Qt.ItemDataRole.UserRole) is None:
            return
        item = self.models.currentItem()
        if item is None or (index := item.data(Qt.ItemDataRole.UserRole)) is None:
            return
        if index:
            key = self.picker.rows[index]["id"]
            recent = [key] + [k for k in self.picker.read_list("Recent") if k != key]
            self.picker.write_list("Recent", recent[:RECENT_LIMIT])
        # Picking a model closes the panel; the model brings back the effort last set for it.
        self.picker.setCurrentIndex(index)
        self.close()
        self.picker.activated.emit(index)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.vendor and not self.search.text():
            self.open_vendor(None)  # Escape steps back to the providers before it closes
        elif event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self.search.hasFocus():
            self.models.setFocus()
            self.models.keyPressEvent(event)
        else:
            super().keyPressEvent(event)
