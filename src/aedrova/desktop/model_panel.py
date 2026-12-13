"""Search and compare eligible models without expanding the composer."""

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPen, QPixmap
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

    def paint(self, p, opt, idx):
        from aedrova.desktop.icons import icon

        t = self.panel.theme
        n = idx.data(Qt.ItemDataRole.UserRole)
        r = opt.rect
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(opt.font)
        font.setPixelSize(12 if n is None else 13)
        font.setWeight(QFont.Weight.DemiBold if n is None else QFont.Weight.Medium)
        p.setFont(font)
        left = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        if n is None:
            p.setPen(QColor(t.muted))
            p.drawText(r.adjusted(10, 4, 0, 0), left, idx.data())
            p.restore()
            return
        picker = self.panel.picker
        row = picker.rows[n]
        if opt.state & (QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.hover))
            p.drawRoundedRect(r, 8, 8)
        mark = idx.data(Qt.ItemDataRole.DecorationRole)
        if mark:
            mark.paint(p, r.left() + 10, r.center().y() - 8, 16, 16)
        if n == picker.currentIndex():
            icon("check", t.accent).paint(p, r.right() - 23, r.center().y() - 8, 16, 16)
        costly = bool(picker.itemData(n, Qt.ItemDataRole.ToolTipRole))
        tier = row.get("tier", "")
        hint = "High usage" if costly else tier
        font.setPixelSize(11)
        p.setFont(font)
        w = p.fontMetrics().horizontalAdvance(hint)
        p.setPen(QColor(("#F7BD76" if t.name == "dark" else "#985006") if costly else t.muted))
        p.drawText(
            r.adjusted(0, 0, -30, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
            hint,
        )
        if costly and tier:
            p.setPen(QColor(t.muted))
            p.drawText(
                r.adjusted(0, 0, -30 - w, 0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                tier + "  ·  ",
            )
            w += p.fontMetrics().horizontalAdvance(tier + "  ·  ")
        font.setPixelSize(13)
        p.setFont(font)
        p.setPen(QColor(t.text))
        box = r.adjusted(35, 0, -40 - w, 0)
        title = row.get("label", picker.itemText(n).split(" · ")[0])
        p.drawText(
            box, left, p.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, box.width())
        )
        p.restore()


class ModelList(QListWidget):
    """Keep trackpad momentum and wheel ticks inside the open picker."""

    wheel_remainder = 0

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
    """Reasoning effort for the highlighted model. Picking a level keeps the panel open."""

    picked = Signal(object)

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
        self.warning.setVisible(self.values[index] == "xhigh")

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
        self.scope = QLabel("Main agent only · Each Bud has its own model")
        self.scope.setAlignment(Qt.AlignmentFlag.AlignCenter)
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
        for widget in (self.search, self.models, self.detail):
            layout.addWidget(widget)
        bottom = QHBoxLayout()
        self.reason = EffortRow()
        self.reason.picked.connect(self.pick_effort)
        self.apply = QPushButton("Done")
        self.apply.setObjectName("ApplyModel")
        self.favorite = QPushButton("☆")
        self.favorite.setAccessibleName("Toggle favorite model")
        self.favorite.clicked.connect(self.toggle)
        bottom.addWidget(self.favorite)
        bottom.addWidget(self.reason, 1)
        bottom.addStretch()
        bottom.addWidget(self.apply)
        layout.addLayout(bottom)
        layout.addWidget(self.scope)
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
        self.search.setPlaceholderText("Search main agent models")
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
        #ModelPanel QLabel#EffortCaption {{ border:none; padding:0 0 0 2px; color:{t.secondary}; }}
        #ModelPanel QScrollBar:vertical {{ width:8px; margin:0; background:transparent; }}
        #ModelPanel QScrollBar::handle:vertical {{ background:{t.muted};
            border-radius:4px; min-height:26px; }}
        #ModelPanel QScrollBar::add-line:vertical, #ModelPanel QScrollBar::sub-line:vertical {{
            height:0; }}
        """)

    def wheelEvent(self, event):  # noqa: N802
        self.models.wheelEvent(event)

    def filter(self, query):
        self.models.wheel_remainder = 0
        self.models.scrollToTop()
        self.models.clear()
        vendor = None
        current = first = None
        indexes = list(range(len(self.picker.rows)))
        if not query:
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
            if group and vendor != group:
                vendor = group
                header = QListWidgetItem(group, self.models)
                header.setFlags(Qt.ItemFlag.ItemIsEnabled)
                header.setSizeHint(QSize(0, 30))
                font = header.font()
                font.setBold(True)
                header.setFont(font)
            item = QListWidgetItem(label + (f"   ·   {tier}" if tier else ""))
            item.setSizeHint(QSize(0, 33))
            item.setIcon(model_icon(self.picker, index, self.theme))
            item.setData(Qt.ItemDataRole.UserRole, index)
            item.setToolTip(row.get("description", label))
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
            self.reason.hide()
            self.favorite.hide()

    def describe(self, item):
        if item is None:
            return
        index = item.data(Qt.ItemDataRole.UserRole)
        if index is None:
            return
        row = self.picker.rows[index]
        self.favorite.setVisible(bool(index and self.picker.preferences))
        self.favorite.setText("★" if row.get("id") in self.picker.read_list("Favorites") else "☆")
        text = row.get(
            "description", row.get("label", "Choose a model automatically for this task.")
        )
        if warning := self.picker.itemData(index, Qt.ItemDataRole.ToolTipRole):
            text = warning
        self.detail.setText(text)
        levels = row.get("reasoning_efforts", []) if index else []
        current = (
            self.picker.effort
            if index == self.picker.currentIndex()
            else self.picker.remembered_effort(index)
        )
        offered = [r.get("reasoning_efforts") for r in self.picker.rows[1:]]
        if levels or not any(offered):
            self.reason.set_levels(levels, current)
        else:
            self.reason.show_locked(1 + max(len(o or ()) for o in offered))
        # A level applies as soon as it is picked, so the panel needs no Done button.
        self.apply.hide()

    def pick_effort(self, level):
        item = self.models.currentItem()
        if item is None or not (index := item.data(Qt.ItemDataRole.UserRole)):
            return
        self.picker.remember_effort(index, level)
        changed = index != self.picker.currentIndex()
        self.picker.setCurrentIndex(index)
        self.picker.effort = level
        if changed:
            self.picker.activated.emit(index)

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
        if isinstance(clicked, QListWidgetItem) and clicked.data(Qt.ItemDataRole.UserRole) is None:
            return
        item = self.models.currentItem()
        if item is None or (index := item.data(Qt.ItemDataRole.UserRole)) is None:
            return
        if index:
            key = self.picker.rows[index]["id"]
            recent = [key] + [k for k in self.picker.read_list("Recent") if k != key]
            self.picker.write_list("Recent", recent[:RECENT_LIMIT])
        # Clicking a new model that has effort levels picks it and keeps the panel open, so
        # the effort slider can be reached; a second click on it (or Enter) closes.
        stay = (
            isinstance(clicked, QListWidgetItem)
            and index
            and index != self.picker.currentIndex()
            and self.picker.rows[index].get("reasoning_efforts")
        )
        self.picker.setCurrentIndex(index)
        self.picker.effort = self.reason.value() if index else None
        if index:
            self.picker.remember_effort(index, self.picker.effort)
        if stay:
            self.describe(item)
            self.picker.activated.emit(index)
            return
        self.close()
        self.picker.activated.emit(index)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self.search.hasFocus():
            self.models.setFocus()
            self.models.keyPressEvent(event)
        else:
            super().keyPressEvent(event)
