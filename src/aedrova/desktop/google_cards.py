"""Google Docs, Slides and Sheets files as preview cards in the chat (mockup v3).

Preview on top, file row below. New files and a Bud's own edited decks show Google's image of
the page or slide, fetched off the UI thread and kept in memory only. Changes and approvals are
drawn from the card's marked lines. Titles and lines come from documents, so every label is
plain text, never rich text.
"""

import html
from pathlib import Path

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from aedrova.desktop import motion
from aedrova.desktop.agent_components import Card, announce, announce_layout
from aedrova.desktop.theme import LIGHT, google_colors

ACCENT = LIGHT.accent  # the same in both themes

# The owner-supplied Google Docs, Slides and Sheets icons.
ASSETS = Path(__file__).parent / "assets" / "google"
APPS = {
    "docs": ("Google Docs", "doc"),
    "slides": ("Google Slides", "deck"),
    "sheets": ("Google Sheets", "sheet"),
}
MARKS = ("same", "added", "removed")
UNAVAILABLE = "No longer available"
WIDTH = 440
DOC_WELL = 190  # a page's top, fading out
CELLS_WELL = 190  # the most a cell table shows before it scrolls
FADE = 48
MARKERS = 8  # strip markers that fit the card's width
MARKER = QSize(46, 28)  # a 16:9 slide with room for its outline


def dark():
    return QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128


def plain(text, name, *, wrap=False, **properties):
    label = QLabel(str(text))
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    for key, value in properties.items():
        label.setProperty(key, value)
    return label


def marked(items):
    """The card's marked lines, each a (text, mark) pair; anything else is left out."""
    result = []
    for item in items if isinstance(items, list) else ():
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            mark = item.get("mark")
            result.append((item["text"], mark if mark in MARKS else "same"))
    return result


class Title(QLabel):
    """The file's name on one line, cut with an ellipsis; the whole name in its tooltip."""

    def __init__(self, text):
        super().__init__(text)
        self.full = text
        self.setObjectName("GoogleCardTitle")
        self.setTextFormat(Qt.TextFormat.PlainText)
        # Tooltips guess at rich text; a document's title must show as written.
        self.setToolTip("<p>" + html.escape(text) + "</p>")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def elide(self):
        fitted = self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight, self.width())
        if fitted != self.text():
            self.setText(fitted)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.elide()

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() == event.Type.FontChange:
            self.elide()


class Fade(QWidget):
    """Content fading into the colour beneath it, so a cut edge reads as "more below"."""

    def __init__(self, parent, color):
        super().__init__(parent)
        self.color = color
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):  # noqa: N802
        solid = QColor(google_colors(dark())[self.color])
        clear = QColor(solid)
        clear.setAlpha(0)
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0, clear)
        gradient.setColorAt(1, solid)
        QPainter(self).fillRect(self.rect(), gradient)


class Sheet(QScrollArea):
    """Drawn content that scrolls inside the card, so an approval can always show all of it.

    The bottom fade stays while more is below, and leaves when the last line would sit under it.
    """

    def __init__(self, content, last, fade):
        super().__init__()
        self.last = last
        self.setObjectName("GoogleCardScroll")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidget(content)
        content.setAutoFillBackground(False)  # setWidget turns it on; the well shows through
        self.viewport().setAutoFillBackground(False)
        self.fade = Fade(self, fade)
        bar = self.verticalScrollBar()
        bar.valueChanged.connect(self.place)
        bar.rangeChanged.connect(self.place)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.place()

    def place(self, *_):
        view = self.viewport().geometry()
        self.fade.setGeometry(view.x(), view.bottom() + 1 - FADE, view.width(), FADE)
        bar = self.verticalScrollBar()
        ink = 0
        if self.last is not None:
            ink = self.last.mapTo(self.viewport(), QPoint(0, self.last.height())).y()
        self.fade.setVisible(bar.value() < bar.maximum() or ink <= view.height() - FADE)
        self.fade.raise_()
        # A keyboard stop only when there is something to scroll to.
        scrolls = bar.maximum() > 0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if scrolls else Qt.FocusPolicy.NoFocus)


class Well(QFrame):
    """The flat grey area a preview sits on."""

    def __init__(self, margins, height=None):
        super().__init__()
        self.setObjectName("GoogleCardWell")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(*margins)
        self.box.setSpacing(8)
        self.fade = None
        if height:
            self.setFixedHeight(height)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.fade is not None:
            self.fade.setGeometry(0, self.height() - FADE, self.width(), FADE)
            self.fade.raise_()


class Picture(QWidget):
    """Google's image of a page or a slide; an empty page of the same size while it loads."""

    def __init__(self, *, page):
        super().__init__()
        self.page = page  # a document page sits on top and runs off the bottom; a slide fills
        self.pixmap = None

    def has_image(self):
        return self.pixmap is not None

    def show_image(self, pixmap):
        self.pixmap = pixmap
        self.update()

    def paintEvent(self, event):  # noqa: N802
        colors = google_colors(dark())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        outline = QPainterPath()
        if self.page:
            outline.addRoundedRect(area.adjusted(0, 0, 0, 8), 3, 3)  # no bottom edge
        else:
            outline.addRoundedRect(area, 4, 4)
        painter.fillPath(outline, QColor(colors["paper"]))
        if self.pixmap is not None and not self.pixmap.isNull():
            size = self.pixmap.size()
            if self.page:
                scale = area.width() / size.width()
            else:
                scale = max(area.width() / size.width(), area.height() / size.height())
            width, height = size.width() * scale, size.height() * scale
            left = area.left() + (area.width() - width) / 2
            top = area.top() if self.page else area.top() + (area.height() - height) / 2
            painter.save()
            painter.setClipPath(outline)
            source = QRectF(self.pixmap.rect())
            painter.drawPixmap(QRectF(left, top, width, height), self.pixmap, source)
            painter.restore()
        painter.setPen(QPen(QColor(colors["edge"]), 1))
        painter.drawPath(outline)


class Stage(QWidget):
    """The slide area: 16:9 at any width, with the "Changed" tag in its corner."""

    def __init__(self):
        super().__init__()
        self.stack = QStackedLayout(self)
        self.tag = plain("Changed", "GoogleCardTag")
        self.tag.setParent(self)
        self.setFixedHeight(self.slide_height(WIDTH - 26))

    @staticmethod
    def slide_height(width):
        return round(width * 9 / 16)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.height() != self.slide_height(self.width()):
            self.setFixedHeight(self.slide_height(self.width()))  # 16:9 at any width
        self.tag.adjustSize()
        self.tag.move(self.width() - self.tag.width() - 6, 6)
        self.tag.raise_()


class Marker(QAbstractButton):
    """One slide on the strip: outlined when shown, a green dot when the change touched it."""

    def __init__(self, number, changed):
        super().__init__()
        self.number, self.changed = number, changed
        self.setCheckable(True)
        self.setFixedSize(MARKER)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        name = f"Slide {number}" + (", changed" if changed else "")
        self.setAccessibleName(name)
        self.setToolTip(name)

    def paintEvent(self, event):  # noqa: N802
        colors = google_colors(dark())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        slide = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        painter.setBrush(QColor(colors["paper"]))
        if self.isChecked():
            painter.setPen(QPen(QColor(colors["current"]), 2))
        else:
            painter.setPen(QPen(QColor(colors["edge"]), 1))
        painter.drawRoundedRect(slide, 3, 3)
        if self.hasFocus():
            ring = QColor(ACCENT)
            ring.setAlpha(150)  # the app's soft focus ring
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ring, 1))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        if self.changed:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors["added"]))
            painter.drawEllipse(QRectF(slide.right() - 8, slide.top() + 3, 5, 5))


class Verdict(QWidget):
    """A small drawn tick for an allowed edit, a dash for one that was not."""

    def __init__(self):
        super().__init__()
        self.approved = True
        self.setFixedSize(14, 14)

    def paintEvent(self, event):  # noqa: N802
        colors = google_colors(dark())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        muted = self.palette().color(QPalette.ColorRole.PlaceholderText)
        pen = QPen(QColor(colors["added"]) if self.approved else muted, 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        if self.approved:
            path = QPainterPath()
            path.moveTo(2.6, 7.4)
            path.lineTo(5.6, 10.4)
            path.lineTo(11.6, 3.9)
            painter.drawPath(path)
        else:
            painter.drawLine(3, 7, 11, 7)


class GoogleFileCard(QFrame):
    """A Google file a Bud made, changed or asks to change. In approval mode it asks first and
    then shrinks to one quiet line, as the approval card does."""

    open_requested = Signal(str)
    decided = Signal(bool)
    changed = Signal()  # its height may have changed, for whoever holds it

    def event(self, event):
        result = super().event(event)
        announce_layout(self, event)
        return result

    def __init__(self, card, *, load, bud_name, approval=False, parent=None):
        super().__init__(parent)
        self.card = dict(card)
        self.app = self.card.get("app") if self.card.get("app") in APPS else "docs"
        self.kind = str(self.card.get("kind") or "new")
        self.load, self.approval = load, bool(approval)
        self.resolved = not self.approval
        self.unavailable = self.settled = self.shown_once = False
        self.calls, self.markers, self.changed_slides = [], [], []
        self.picture = self.drawn = self.stage = self.tag = None
        self.wanted, self.showing = None, None  # the slide asked for, and the one on screen
        self.title_text = " ".join(str(self.card.get("title") or "").split())
        product, noun = APPS[self.app]
        self.setObjectName("GoogleCard")
        self.setMaximumWidth(WIDTH)
        # Never taller than its content: a stretched card would push its file row apart.
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.setAccessibleName(
            f"Approval needed: Edit {self.title_text}"
            if self.approval
            else f"{product} file {self.title_text}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.ask = None
        if self.approval:
            self.ask = QWidget()
            ask = QVBoxLayout(self.ask)
            ask.setContentsMargins(12, 12, 12, 10)
            ask.setSpacing(2)
            ask.addWidget(plain(f"Edit “{self.title_text}”?", "GoogleCardHeading", wrap=True))
            bud = str(bud_name or "").strip() or "your Bud"
            why = f"You picked this {noun}, so {bud} asks before changing it."
            ask.addWidget(plain(why, "GoogleCardWhy", wrap=True))
            layout.addWidget(self.ask)
        self.well = self.build_well()
        if self.well is not None:
            self.well.setProperty("top", not self.approval)
            layout.addWidget(self.well)
        self.row = self.build_row(product)
        layout.addWidget(self.row)
        self.foot = self.build_foot() if self.approval else None
        if self.foot is not None:
            layout.addWidget(self.foot)
        self.verdict_row = QWidget()
        verdict = QHBoxLayout(self.verdict_row)
        verdict.setContentsMargins(2, 4, 2, 4)
        verdict.setSpacing(6)
        self.verdict = Verdict()
        self.settled_text = plain("", "GoogleCardSettled", wrap=True)
        verdict.addWidget(self.verdict, 0, Qt.AlignmentFlag.AlignTop)
        verdict.addWidget(self.settled_text, 1)
        self.verdict_row.hide()
        layout.addWidget(self.verdict_row)
        if self.card.get("unavailable"):
            self.mark_unavailable()
        elif self.picture is not None and self.drawn is None:
            self.fetch(self.focus if self.app == "slides" else None)

    # ------------------------------------------------------------------ parts

    def build_well(self):
        if self.app == "sheets":
            cells = [c for c in self.card.get("cells") or () if isinstance(c, dict)]
            return self.build_cells(cells) if cells else None
        if self.app == "slides":
            return self.build_deck()
        lines = marked(self.card.get("excerpt"))
        well = Well((18, 14, 18, 0), DOC_WELL)
        if not lines:  # the page itself, as Google draws it
            self.picture = Picture(page=True)
            well.box.addWidget(self.picture)
            well.fade = Fade(well, "well")
            return well
        paper = QFrame()
        paper.setObjectName("GoogleCardPaper")
        box = QVBoxLayout(paper)
        box.setContentsMargins(24, 18, 24, 18)
        box.setSpacing(5)
        heading = self.card.get("heading")
        if isinstance(heading, str) and heading.strip():
            box.addWidget(plain(heading.strip(), "GoogleCardPaperHeading", wrap=True))
        last = self.add_lines(box, lines)
        box.addStretch(1)
        self.drawn = Sheet(paper, last, "well")
        well.box.addWidget(self.drawn)
        return well

    def add_lines(self, box, lines):
        label = None
        for text, mark in lines:
            label = plain(text, "GoogleCardLine", wrap=True, mark=mark)
            box.addWidget(label)
        return label

    def build_deck(self):
        count = self.card.get("slides")
        count = count if isinstance(count, int) and count > 0 else 0
        self.changed_slides = [n for n in self.card.get("changed") or () if isinstance(n, int)]
        self.focus = self.changed_slides[0] if self.changed_slides and self.kind != "new" else 1
        well = Well((12, 12, 12, 12))
        self.stage = Stage()
        self.tag = self.stage.tag
        self.picture = Picture(page=False)
        self.stage.stack.addWidget(self.picture)
        slide = self.card.get("slide")
        if self.kind == "proposed" and isinstance(slide, dict):
            frame = QFrame()
            frame.setObjectName("GoogleCardSlide")
            inner = QWidget()
            box = QVBoxLayout(inner)
            box.setContentsMargins(18, 14, 18, 14)
            box.setSpacing(4)
            title = slide.get("title")
            if isinstance(title, str) and title.strip():
                box.addWidget(plain(title.strip(), "GoogleCardSlideTitle", wrap=True))
            last = self.add_lines(box, marked(slide.get("bullets")))
            box.addStretch(1)
            self.drawn = Sheet(inner, last, "paper")
            hold = QVBoxLayout(frame)
            hold.setContentsMargins(1, 1, 1, 1)
            hold.addWidget(self.drawn)
            self.stage.stack.addWidget(frame)
            self.stage.stack.setCurrentWidget(frame)
            self.showing = self.focus
        self.tag.setVisible(self.focus in self.changed_slides)
        well.box.addWidget(self.stage)
        if count > 1:
            strip = QHBoxLayout()
            strip.setSpacing(5)
            start = 1
            if count > MARKERS:
                start = max(1, min(self.focus - 3, count - MARKERS + 1))
            for number in range(start, min(count, start + MARKERS - 1) + 1):
                marker = Marker(number, number in self.changed_slides)
                marker.setChecked(number == self.focus)
                marker.clicked.connect(lambda _=False, n=number: self.choose(n))
                self.markers.append(marker)
                strip.addWidget(marker)
            strip.addStretch(1)
            well.box.addLayout(strip)
        return well

    def build_cells(self, cells):
        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(14, 10, 14, 10)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        for column, name in enumerate(("Cell", "Before", "After")):
            grid.addWidget(plain(name, "GoogleCardCell", role="head"), 0, column)
        label = None
        for row, cell in enumerate(cells, start=1):
            old = cell.get("old")
            values = (
                (cell.get("cell"), "before"),
                ("" if old is None else old, "before"),
                (cell.get("new"), "after"),
            )
            for column, (value, role) in enumerate(values):
                label = plain("" if value is None else value, "GoogleCardCell", role=role)
                label.setWordWrap(column > 0)
                grid.addWidget(label, row, column, Qt.AlignmentFlag.AlignTop)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        well = Well((0, 0, 0, 0))
        sheet = Sheet(content, label, "well")
        sheet.setFixedHeight(min(content.sizeHint().height(), CELLS_WELL))
        well.box.addWidget(sheet)
        return well

    def build_row(self, product):
        row = QWidget()
        row.setObjectName("GoogleCardRow")
        box = QHBoxLayout(row)
        box.setContentsMargins(12, 10, 8, 10)
        box.setSpacing(10)
        icon = QLabel()
        icon.setFixedSize(20, 20)
        icon.setPixmap(QIcon(str(ASSETS / f"{self.app}.svg")).pixmap(QSize(20, 20)))
        box.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(0)
        self.title = Title(self.title_text)
        meta = self.card.get("meta")
        self.meta = plain(meta if isinstance(meta, str) and meta else product, "GoogleCardMeta")
        text.addWidget(self.title)
        text.addWidget(self.meta)
        box.addLayout(text, 1)
        verb = "Present" if self.app == "slides" and self.kind == "new" else "Open"
        self.action = QPushButton(verb)
        self.action.setObjectName("GoogleCardAction")
        self.action.setProperty("app", self.app)
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action.setAccessibleName(f"{verb} {self.title_text} in {product}")
        url = str(self.card.get("url") or "")
        self.action.clicked.connect(lambda: self.open_requested.emit(url))
        self.action.setVisible(url.startswith("https://"))
        box.addWidget(self.action, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def build_foot(self):
        foot = QFrame()
        foot.setObjectName("GoogleCardFoot")
        box = QHBoxLayout(foot)
        box.setContentsMargins(12, 10, 12, 10)
        box.setSpacing(6)
        box.addStretch(1)
        self.not_now = Card.action("Not now")
        self.allow = Card.action("Allow edit", primary=True)
        self.not_now.clicked.connect(lambda: self.decide(False))
        self.allow.clicked.connect(lambda: self.decide(True))
        box.addWidget(self.not_now)
        box.addWidget(self.allow)
        return foot

    # ------------------------------------------------------------------ previews

    def fetch(self, slide):
        # Imported here: the task view itself shows these cards.
        from aedrova.desktop.bud_task_view import Call

        file_id, load = str(self.card.get("file_id") or ""), self.load
        self.wanted = slide
        call = Call(lambda: load(file_id, slide))
        self.calls.append(call)
        call.signals.result.connect(lambda result: self.loaded(call, slide, result))
        QThreadPool.globalInstance().start(call)

    def loaded(self, call, slide, result):
        if call in self.calls:
            self.calls.remove(call)
        if not isValid(self) or self.unavailable or self.settled:
            return
        if slide != self.wanted:
            return  # a newer choice on the strip replaced this one
        data = result.get("value")
        pixmap = QPixmap()
        if isinstance(data, bytes) and data and pixmap.loadFromData(data):
            self.picture.show_image(pixmap)
            self.showing = slide
            if self.stage is not None:
                self.stage.stack.setCurrentWidget(self.picture)
                self.tag.setVisible(slide in self.changed_slides and self.kind != "new")
            return
        if self.showing is None and not self.picture.has_image():
            self.well.hide()  # nothing to show: the file row alone, at the same size
            return
        for marker in self.markers:  # keep what is on screen
            marker.setChecked(marker.number == self.showing)

    def choose(self, number):
        for marker in self.markers:
            marker.setChecked(marker.number == number)
        if self.drawn is not None and self.stage is not None and number in self.changed_slides:
            self.wanted = self.showing = number
            self.stage.stack.setCurrentIndex(1)
            self.tag.show()
            return
        if number != self.showing or self.stage.stack.currentWidget() is not self.picture:
            self.fetch(number)

    # ------------------------------------------------------------------ states

    def mark_unavailable(self):
        """The file was deleted or Aedrova lost access: the file row alone, saying so."""
        self.unavailable = True
        if self.well is not None:
            self.well.hide()
        self.action.hide()
        self.meta.setText(UNAVAILABLE)

    def decide(self, approved):
        """Ask once: the buttons wait while the answer is sent. Whoever holds the card settles it
        once the answer is accepted, or reopens it if it isn't."""
        if self.resolved:
            return
        self.resolved = True
        self.allow.setEnabled(False)
        self.not_now.setEnabled(False)
        self.decided.emit(bool(approved))

    def reopen(self):
        """The answer didn't go through: the same card asks again, as it was."""
        if not self.approval or self.settled:
            return
        self.resolved = False
        self.allow.setEnabled(True)
        self.not_now.setEnabled(True)

    def settle(self, approved):
        """Shrink to one quiet line naming the decision. Only the first decision counts."""
        if not self.approval or self.settled:
            return
        self.settled = self.resolved = True
        for part in (self.ask, self.well, self.row, self.foot):
            if part is not None:
                part.hide()
        title = self.title_text
        line = (
            f"You allowed the edit to {title}."
            if approved
            else f"You didn’t allow the edit to {title}."
        )
        self.verdict.approved = bool(approved)
        self.settled_text.setText(line)
        self.setAccessibleName(line)
        self.setProperty("settled", True)
        self.style().unpolish(self)
        self.style().polish(self)
        self.verdict_row.show()
        motion.fade_in(self.verdict_row, 140)  # settles into its line instead of snapping
        self.updateGeometry()

    def showEvent(self, event):  # noqa: N802
        first = not self.shown_once
        self.shown_once = True
        super().showEvent(event)
        if first:
            motion.rise_in(self)
            if not self.resolved:
                announce(self)  # an approval is waiting for the person
