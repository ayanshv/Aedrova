"""The picture above an empty screen's words. It eases in the first time, then holds still."""

from PySide6.QtCore import QVariantAnimation

from aedrova.desktop import motion
from aedrova.desktop.brand import BrandMark
from aedrova.desktop.working_spot import WorkingSpot

SEEN = set()  # which empty screens have already arrived since the app opened
SETTLE_MS = 900
SETTLE = 1.6  # seconds of the spot's own movement spent arriving


def first_arrival(widget, key, pieces):
    """Fade a picture and its words in, once per screen. False when nothing should move."""
    if key in SEEN or not widget.window().isVisible():
        return False
    SEEN.add(key)
    if motion.reduced():
        return False
    motion.reveal([widget, *pieces], step=70)
    return True


class EmptyMark(BrandMark):
    """The logo that welcomes an empty channel. It fades in once and never moves."""

    def __init__(self, key, parent=None, *, pieces=()):
        super().__init__(76)
        self.key, self.pieces = key, pieces

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        first_arrival(self, self.key, self.pieces)


class EmptySpot(WorkingSpot):
    def __init__(self, key, parent=None, *, pieces=()):
        super().__init__(parent, size=96, core=24, hidden=False)
        self.key = key
        self.pieces = pieces  # the words, which follow the spot in
        self.arrival = None

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not first_arrival(self, self.key, self.pieces):
            return
        self.arrival = QVariantAnimation(self)
        self.arrival.setDuration(SETTLE_MS)
        self.arrival.setStartValue(0.0)
        self.arrival.setEndValue(SETTLE)
        self.arrival.setEasingCurve(motion.ease_out())
        self.arrival.valueChanged.connect(self.move_to)
        self.arrival.start()

    def paintEvent(self, event):  # noqa: N802
        """The quiet brand mark, as in the concept's empty states, instead of the Bud glow."""
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainter

        from aedrova.desktop.brand import paint_brand_mark

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = self.palette().window().color().lightness() < 128
        box = QRectF(self.rect())
        box.setWidth(min(box.width(), 64))
        box.setHeight(min(box.height(), 40))
        box.moveCenter(QRectF(self.rect()).center())
        painter.setOpacity(0.9)
        paint_brand_mark(painter, box, light=dark)

    def move_to(self, seconds):
        self.time = float(seconds)
        self.update()
