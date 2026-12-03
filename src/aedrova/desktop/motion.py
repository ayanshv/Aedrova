"""One motion language: three durations, one easing curve, and respect for Reduce Motion.

Things that appear fade in quickly, things that change state take a little longer, and
nothing bounces. With less motion asked for, nothing travels and fades stay short.
What the keyboard opens or steps through does not animate at all.
"""

import sys

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    Qt,
    QVariantAnimation,
)
from PySide6.QtWidgets import QApplication, QGraphicsEffect, QGraphicsOpacityEffect, QWidget

from aedrova.desktop.appfilters import registry

FAST = 120  # hover, press, small state changes
BASE = 180  # things appearing: cards, popovers, pages
SLOW = 260  # larger moves: panels sliding, summaries expanding
PRESS = 120  # a button giving way under the pointer
RELEASE = 160  # and coming back
PRESSED_SCALE = 0.97
RISE = 6  # points a new message travels into place
SEND = 240  # a message you send: up from the composer into the conversation
SEND_RISE = 16  # how far it travels; far enough to read as "sent", short enough to stay quick
SEND_FADE = 0.55  # it is fully visible after this share of the motion, so it reads at once
FLIGHT = 320  # sent words travelling from the composer to their place in the conversation
FLIGHT_OVERSHOOT = 0.8  # a light settle as they arrive, never a bounce
LAND = 90  # the message taking over from the travelling words
HINT_BACK = 120  # the composer's hint returns once the words have left it
DEPARTURE_TTL = 0.8  # seconds a departure waits for its message to appear
CARD_RISE = 8  # and a card that wants an answer
CARD = 220
GLIDE = 200  # something already on screen moving to a new place


def _curve(first, second):
    curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
    curve.addCubicBezierSegment(QPointF(*first), QPointF(*second), QPointF(1.0, 1.0))
    return curve


def ease_out():
    """A strong ease-out: it answers at once and settles softly."""
    return _curve((0.23, 1.0), (0.32, 1.0))


def ease_in_out():
    """For something moving across the screen: it gathers speed, then slows."""
    return _curve((0.77, 0.0), (0.175, 1.0))


EASE = ease_out()


class _InputWatch(QObject):
    """Remembers whether the last thing the person did was press a key or click."""

    def __init__(self):
        super().__init__()
        self.keyboard = False

    def eventFilter(self, watched, event):  # noqa: N802
        kind = event.type()
        if kind in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride, QEvent.Type.Shortcut):
            self.keyboard = True
        elif kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            self.keyboard = False
        return False


INPUT = _InputWatch()


def watch_input():
    # Through the registry: app-wide filters crash the app while a web page exists.
    if INPUT not in registry.filters:
        registry.install(INPUT)


def by_keyboard():
    # A Mac menu shortcut can reach the app without a key event, so also ask whether
    # Command is held right now.
    held = QApplication.queryKeyboardModifiers() & Qt.KeyboardModifier.ControlModifier
    return (INPUT.keyboard and not registry.suspended) or bool(held)


def system_reduces_motion():
    """The computer's own Reduce Motion (Mac) or animation effects (Windows) setting."""
    try:
        import ctypes

        if sys.platform == "win32":
            animations = ctypes.c_int(1)
            # SPI_GETCLIENTAREAANIMATION
            ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(animations), 0)
            return bool(ok) and not animations.value
        if sys.platform == "darwin":
            objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
            ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
            objc.objc_getClass.restype = ctypes.c_void_p
            objc.objc_getClass.argtypes = [ctypes.c_char_p]
            objc.sel_registerName.restype = ctypes.c_void_p
            objc.sel_registerName.argtypes = [ctypes.c_char_p]
            address = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
            pointer = ctypes.c_void_p
            send = ctypes.CFUNCTYPE(pointer, pointer, pointer)(address)
            ask = ctypes.CFUNCTYPE(ctypes.c_bool, pointer, pointer)(address)
            workspace = send(
                objc.objc_getClass(b"NSWorkspace"), objc.sel_registerName(b"sharedWorkspace")
            )
            return bool(
                workspace
                and ask(
                    workspace,
                    objc.sel_registerName(b"accessibilityDisplayShouldReduceMotion"),
                )
            )
    except (OSError, AttributeError, ValueError):
        pass
    return False


def reduced():
    app = QApplication.instance()
    return bool(app and app.property("reduceMotion") is True)


def fade_in(widget, duration=BASE):
    """Fade a child widget in. With reduced motion the fade is kept, and kept short."""
    if widget is None:
        return None
    if reduced():
        duration = min(duration, FAST)
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(EASE)
    # Drop the effect afterwards: it costs repaint time and blurs some text on macOS.
    animation.finished.connect(lambda: widget.setGraphicsEffect(None))
    animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    return animation


def fade_in_window(window, duration=BASE):
    """Fade a top-level window or popover in."""
    if reduced():
        duration = min(duration, FAST)
    window.setWindowOpacity(0.0)
    animation = QPropertyAnimation(window, b"windowOpacity", window)
    animation.setDuration(duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(EASE)
    animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    return animation


class RiseEffect(QGraphicsEffect):
    """Fades a widget in while it settles upward, without moving it in its layout."""

    def __init__(self, parent, rise):
        super().__init__(parent)
        self.rise = rise
        self._progress = 0.0

    def get_progress(self):
        return self._progress

    def set_progress(self, value):
        self._progress = value
        self.update()

    progress = Property(float, get_progress, set_progress)

    def boundingRectFor(self, rect):  # noqa: N802
        return rect.adjusted(0, 0, 0, self.rise)

    def draw(self, painter):
        offset = QPoint()
        pixmap = self.sourcePixmap(Qt.CoordinateSystem.LogicalCoordinates, offset)
        painter.save()
        painter.setOpacity(self._progress)
        painter.drawPixmap(offset + QPoint(0, round(self.rise * (1 - self._progress))), pixmap)
        painter.restore()


def rise_in(widget, duration=CARD):
    """A card arriving: up a few points as it fades. Reduced motion only fades."""
    still = reduced()
    effect = RiseEffect(widget, 0 if still else CARD_RISE)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"progress", widget)
    animation.setDuration(FAST if still else duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(ease_out())
    animation.finished.connect(lambda: widget.setGraphicsEffect(None))
    animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    return animation


class Departure:
    """What left the composer: the words as a picture, and where their first letter was."""

    def __init__(self, pixmap, text_at, origin, cover=None):
        import time

        # Asked while the words travel: the screen area they pass under (the composer's label).
        self.cover = cover
        self.pixmap = pixmap
        self.text_at = text_at  # the first letter's position inside the picture
        self.origin = origin  # and on screen
        self.at = time.monotonic()


_departure = None


def depart(editor, cover=None):
    """Remember the words the person just sent, as they look in the composer.

    The picture has a transparent background, so only the words travel. Reduced motion
    records nothing, and the message simply fades in.
    """
    global _departure
    _departure = None
    if editor is None or reduced() or not editor.isVisible():
        return None
    text = editor.toPlainText()
    if not text.strip():
        return None
    from PySide6.QtGui import QPainter, QPalette, QPixmap, QTextDocument

    viewport = editor.viewport()
    cursor = editor.textCursor()
    cursor.setPosition(0)
    first = editor.cursorRect(cursor)
    document = QTextDocument()
    document.setDefaultFont(editor.font())
    document.setDocumentMargin(0)
    document.setPlainText(text)
    document.setTextWidth(max(40, viewport.width() - first.left() * 2))
    size = document.size().toSize()
    ratio = viewport.devicePixelRatioF()
    pixmap = QPixmap(max(1, size.width()) * ratio, max(1, size.height()) * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    from PySide6.QtGui import QAbstractTextDocumentLayout

    context = QAbstractTextDocumentLayout.PaintContext()
    context.palette.setColor(
        QPalette.ColorRole.Text, editor.palette().color(QPalette.ColorRole.Text)
    )
    document.documentLayout().draw(painter, context)
    painter.end()
    _departure = Departure(pixmap, QPoint(0, 0), viewport.mapToGlobal(first.topLeft()), cover)
    return _departure


def take_departure():
    """The words waiting to land, if they left just now. Each departure lands once."""
    import time

    global _departure
    departure, _departure = _departure, None
    if departure is None or time.monotonic() - departure.at > DEPARTURE_TTL:
        return None
    return departure


class _Words(QWidget):
    """The travelling words. They pass under `cover` (window coordinates) rather than over it."""

    def __init__(self, window, pixmap, cover):
        super().__init__(window)
        self.window_widget = window
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.pixmap, self.cover, self.opacity = pixmap, cover, 1.0
        self.resize(pixmap.deviceIndependentSize().toSize())

    def paintEvent(self, _event):  # noqa: N802
        from PySide6.QtGui import QPainter, QRegion

        painter = QPainter(self)
        painter.setOpacity(self.opacity)
        area = self.cover() if self.cover is not None else None
        if area is not None:
            top_left = self.mapFromGlobal(area.topLeft())
            hidden = area.translated(top_left - area.topLeft())
            painter.setClipRegion(QRegion(self.rect()).subtracted(QRegion(hidden)))
        painter.drawPixmap(0, 0, self.pixmap)


def fly(window, departure, target, landed):
    """Carry the sent words to where their message's first letter is drawn.

    `target` is asked on every frame, so the words follow the conversation if it scrolls
    while they travel. They settle with a light overshoot, then hand over: `landed` starts
    the message's own fade while the words fade out.
    """
    words = _Words(window, departure.pixmap, departure.cover)
    start = window.mapFromGlobal(departure.origin) - departure.text_at
    words.move(start)
    words.show()
    words.raise_()
    curve = QEasingCurve(QEasingCurve.Type.OutBack)
    curve.setOvershoot(FLIGHT_OVERSHOOT)
    travel = QVariantAnimation(words)
    travel.setDuration(FLIGHT)
    travel.setStartValue(0.0)
    travel.setEndValue(1.0)
    travel.setEasingCurve(curve)

    def step(value):
        end = window.mapFromGlobal(target()) - departure.text_at
        words.move(start + (end - start) * value)
        words.update()

    def arrive():
        step(1.0)
        landed()
        out = QVariantAnimation(words)
        out.setDuration(LAND)
        out.setStartValue(1.0)
        out.setEndValue(0.0)
        out.setEasingCurve(ease_out())

        def fade(value):
            words.opacity = value
            words.update()

        out.valueChanged.connect(fade)
        out.finished.connect(words.deleteLater)
        out.start()

    travel.valueChanged.connect(step)
    travel.finished.connect(arrive)
    travel.start()
    return words


def hint_after(editor, delay=HINT_BACK):
    """Keep a field's hint out of sight while sent words leave it, then fade it back.

    The hint's colour is used rather than its text, which the conversation resets as soon as
    a message lands.
    """
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QPalette

    role = QPalette.ColorRole.PlaceholderText
    original = editor.palette().color(role)

    def tint(alpha):
        palette = editor.palette()
        color = palette.color(role)
        color.setAlphaF(original.alphaF() * alpha)
        palette.setColor(role, color)
        editor.setPalette(palette)

    tint(0.0)

    def back():
        animation = QVariantAnimation(editor)
        animation.setDuration(FAST)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(ease_out())
        animation.valueChanged.connect(tint)
        animation.finished.connect(lambda: tint(1.0))
        animation.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)

    QTimer.singleShot(delay, editor, back)


def stagger_delays(count, *, step=70, delay=0):
    """When each piece starts: the gaps shrink, so a group lands as one movement."""
    delays, at, gap = [], delay, float(step)
    for _ in range(count):
        delays.append(round(at))
        at += max(30.0, gap)
        gap *= 0.8
    return delays


def reveal(widgets, *, step=70, duration=SLOW, delay=0):
    """Bring a screen's pieces in one after another, top to bottom.

    Everything starts fully transparent so nothing flashes, then each piece fades in a
    beat after the one above. With reduced motion everything simply appears.
    """
    from PySide6.QtCore import QTimer

    widgets = [w for w in widgets if w is not None]
    if reduced():
        return
    effects = []
    for widget in widgets:
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)
        effects.append(effect)

    def start(widget, effect):
        try:
            animation = QPropertyAnimation(effect, b"opacity", widget)
        except RuntimeError:  # the screen changed before this piece's turn
            return
        animation.setDuration(duration)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(EASE)
        animation.finished.connect(lambda: widget.setGraphicsEffect(None))
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    starts = stagger_delays(len(widgets), step=step, delay=delay)
    for at, widget, effect in zip(starts, widgets, effects, strict=True):
        QTimer.singleShot(at, lambda w=widget, e=effect: start(w, e))


def appear_window(window, duration=480, rise=14):
    """A window arriving: it fades up while settling a few points into place, never popping in."""
    from PySide6.QtCore import QVariantAnimation

    window.setWindowOpacity(0.0)
    home = window.pos()
    still = reduced()
    if still:
        duration = min(duration, FAST)
    lift = 0 if still or window.isFullScreen() or window.isMaximized() else rise
    animation = QVariantAnimation(window)
    animation.setDuration(duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(EASE)

    def step(value):
        window.setWindowOpacity(float(value))
        if lift:
            window.move(home.x(), home.y() + round(lift * (1.0 - float(value))))

    animation.valueChanged.connect(step)
    animation.finished.connect(lambda: (window.setWindowOpacity(1.0), window.move(home)))
    animation.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)
    return animation
