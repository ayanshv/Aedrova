"""The Bud shell: a Bud conversation as a page in the main window, with its own left rail.

Everything shown here is backed by real data: the Buds in this workspace, the conversations
this account has opened, and the live state of the Bud's task. Nothing is invented."""

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

NAV_WIDTH = 248
NAV_COLLAPSED = 56
EMERALD, AMBER, RED = "#10A37F", "#F59E0B", "#EF4444"


def tokens(dark):
    """The monochrome palette; colour is kept for state."""
    if dark:
        return {
            "canvas": "#212121",
            "side": "#171717",
            "text": "#ECECEC",
            "muted": "#9B9BA7",
            "line": "#2F2F2F",
            "hover": "#262626",
            "active": "#2A2A2A",
        }
    return {
        "canvas": "#FFFFFF",
        "side": "#F9F9F9",
        "text": "#0D0D0D",
        "muted": "#6E6E80",
        "line": "#E5E5E5",
        "hover": "#F0F0F0",
        "active": "#EBEBEB",
    }


def line_icon(name, color, size=18):
    """A 1.5px round-capped line icon in the Lucide manner."""
    ratio = 2
    image = QPixmap(size * ratio, size * ratio)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    s = size / 24.0
    painter.scale(s, s)
    path = QPainterPath()
    if name == "home":
        path.moveTo(4, 11)
        path.lineTo(12, 4)
        path.lineTo(20, 11)
        path.moveTo(6, 10)
        path.lineTo(6, 20)
        path.lineTo(18, 20)
        path.lineTo(18, 10)
    elif name == "meet":
        path.addEllipse(QPointF(12, 8.5), 3.5, 3.5)
        path.moveTo(5, 20)
        path.cubicTo(5, 15, 19, 15, 19, 20)
    elif name == "activity":
        path.moveTo(3, 12)
        path.lineTo(7, 12)
        path.lineTo(10, 5)
        path.lineTo(14, 19)
        path.lineTo(17, 12)
        path.lineTo(21, 12)
    elif name == "more":
        for x in (6, 12, 18):
            path.addEllipse(QPointF(x, 12), 0.6, 0.6)
    elif name == "back":
        path.moveTo(15, 5)
        path.lineTo(8, 12)
        path.lineTo(15, 19)
    elif name == "chevron":
        path.moveTo(7, 10)
        path.lineTo(12, 15)
        path.lineTo(17, 10)
    elif name == "panel":
        path.addRoundedRect(QRectF(3.5, 4.5, 17, 15), 3, 3)
        path.moveTo(9.5, 4.5)
        path.lineTo(9.5, 19.5)
    elif name == "chat":
        path.addRoundedRect(QRectF(4, 5, 16, 11), 4, 4)
        path.moveTo(9, 16)
        path.lineTo(8, 20)
        path.lineTo(13, 16)
    painter.drawPath(path)
    painter.end()
    return QIcon(image)


def visible_box(pixmap):
    """(left, top, right, bottom) in pixels of the part of a sprite that is not transparent."""
    image = pixmap.toImage()
    left, top, right, bottom = image.width(), image.height(), 0, 0
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).alpha() > 24:
                left, right = min(left, x), max(right, x + 1)
                top, bottom = min(top, y), max(bottom, y + 1)
    if right <= left or bottom <= top:
        return 0, 0, image.width(), image.height()
    return left, top, right, bottom


def round_avatar(pixmap, size):
    """A bud sprite clipped to a circle on a quiet disc."""
    out = QPixmap(size * 2, size * 2)
    out.setDevicePixelRatio(2)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addEllipse(QRectF(0, 0, size, size))
    painter.setClipPath(clip)
    painter.fillRect(QRectF(0, 0, size, size), QColor(128, 128, 128, 40))
    scaled = pixmap.scaled(
        int(size * 2 * 0.8),
        int(size * 2 * 0.8),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    # Centre what is drawn, not the picture's box: sprites carry uneven transparent padding.
    left, top, right, bottom = visible_box(scaled)
    painter.drawPixmap(
        round(size / 2 - (left + right) / 4),
        round(size / 2 - (top + bottom) / 4),
        scaled.width() // 2,
        scaled.height() // 2,
        scaled,
    )
    painter.end()
    return out


def status_for(chat):
    """(label, colour, pulsing) from the Bud's real task state, or None when idle."""
    if chat is None or not isValid(chat) or chat.closed:
        return None
    view = chat.task_view
    state = getattr(view, "state", None) if view else None
    if state == "awaiting_approval":
        return "Needs approval", AMBER, False
    if state in ("blocked", "failed"):
        return None
    if view and state and state not in ("completed", "cancelled"):
        return "Working", EMERALD, True
    if chat.busy or chat.job:
        return "Working", EMERALD, True
    return None


class NavButton(QPushButton):
    def __init__(self, icon_name, text):
        super().__init__(text)
        self.icon_name, self.full_text = icon_name, text
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.setFixedHeight(34)
        self.setAccessibleName(text)
        self.setToolTip(text)


class BudNav(QFrame):
    """Left rail: who this Bud is, a switcher, the places to go, and recent conversations."""

    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.setObjectName("BudNav")
        self.setFixedWidth(NAV_WIDTH)
        self.collapsed = False
        self.dot_phase = False
        column = QVBoxLayout(self)
        column.setContentsMargins(10, 10, 10, 10)
        column.setSpacing(6)

        top = self.top = QHBoxLayout()
        self.back = NavButton("back", "Workspace")
        self.back.setToolTip("Back to your workspace channels")
        self.back.clicked.connect(shell.leave)
        self.fold = NavButton("panel", "")
        self.fold.setFixedSize(34, 34)
        self.fold.setToolTip("Collapse sidebar")
        self.fold.setAccessibleName("Collapse sidebar")
        self.fold.clicked.connect(self.toggle_collapsed)
        top.addWidget(self.back, 1)
        top.addWidget(self.fold)
        column.addLayout(top)
        column.addSpacing(10)

        self.identity = QFrame()
        self.identity.setObjectName("BudIdentity")
        who = QHBoxLayout(self.identity)
        who.setContentsMargins(6, 4, 6, 4)
        who.setSpacing(10)
        self.avatar = QLabel()
        self.avatar.setFixedSize(36, 36)
        who.addWidget(self.avatar)
        names = QVBoxLayout()
        names.setSpacing(3)
        self.name = QLabel()
        self.name.setObjectName("BudName")
        font = QFont(self.name.font())
        font.setPixelSize(15)
        font.setWeight(QFont.Weight.DemiBold)
        font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 98.5)
        self.name.setFont(font)
        self.pill = QLabel()
        self.pill.setObjectName("BudPill")
        self.pill.setAccessibleName("Bud status")
        self.pill.hide()
        self.indicator = QLabel()
        self.indicator.setFixedSize(8, 8)
        self.indicator.hide()
        names.addWidget(self.indicator, 0, Qt.AlignCenter)
        names.addWidget(self.name)
        names.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignLeft)
        who.addLayout(names, 1)
        column.addWidget(self.identity)

        self.switcher = NavButton("chevron", "Switch Bud")
        self.switcher.setToolTip("Switch to another Bud in this workspace")
        self.switcher.clicked.connect(self.pick_bud)
        column.addWidget(self.switcher)
        column.addSpacing(8)

        self.items = {}
        for key, text, action in (
            ("home", "Home", shell.go_home),
            ("meet", "Meet your Bud", shell.meet),
            ("activity", "Activity", shell.toggle_activity),
        ):
            item = NavButton(key, text)
            item.clicked.connect(action)
            self.items[key] = item
            column.addWidget(item)
        self.more = NavButton("more", "More")
        self.more.clicked.connect(self.open_more)
        self.items["more"] = self.more
        column.addWidget(self.more)
        column.addSpacing(14)

        self.recent_title = QLabel("Recent chats")
        self.recent_title.setObjectName("BudSection")
        column.addWidget(self.recent_title)
        self.recent = QVBoxLayout()
        self.recent.setSpacing(1)
        column.addLayout(self.recent)
        column.addStretch(1)
        self.pulse = QTimer(self)
        self.pulse.setInterval(900)
        self.pulse.timeout.connect(self.beat)
        self.toggle_collapsed()

    # -- look -------------------------------------------------------------------------
    def restyle(self):
        t = tokens(self.shell.dark)
        rail = t["side"] if self.shell.dark else "#E6E6E7"
        self.setStyleSheet(f"""
          QFrame#BudNav {{background:{rail};border-right:1px solid {t["line"]};}}
          QFrame#BudNav QLabel {{background:transparent;color:{t["text"]};}}
          QLabel#BudSection {{color:{t["muted"]};font-size:11px;font-weight:600;
            padding:0 8px 4px 8px;}}
          QLabel#BudEmpty {{color:{t["muted"]};font-size:13px;padding:4px 8px;}}
          QLabel#BudPill {{color:{t["text"]};font-size:11px;font-weight:500;
            border:1px solid {t["line"]};border-radius:8px;padding:1px 8px;}}
          QFrame#BudNav QPushButton {{background:transparent;color:{t["text"]};border:0;
            border-radius:8px;text-align:left;padding:0 8px;font-size:14px;}}
          QFrame#BudNav QPushButton:hover {{background:{t["hover"]};}}
          QFrame#BudNav QPushButton:focus {{border:1px solid {t["muted"]};}}
          QFrame#BudNav QPushButton[current="true"] {{background:{t["active"]};}}
        """)
        ink = t["text"]
        for key, item in self.items.items():
            item.setIcon(line_icon(key, ink))
        self.back.setIcon(line_icon("back", ink))
        self.fold.setIcon(line_icon("panel", ink))
        self.switcher.setIcon(line_icon("chevron", ink))

    def refresh(self):
        """Pull identity, status, switcher and recents from the live chat."""
        chat = self.shell.chat
        if chat is None or not isValid(chat):
            return
        bud = chat.bud
        if bud.get("portrait"):
            from aedrova.desktop.personal_bud import portrait

            self.avatar.setPixmap(portrait(*bud["portrait"]).pixmap(36, 36))
        else:
            from aedrova.desktop.bud_art import appearance, sprite

            face = sprite(appearance(bud), str(bud.get("color", "")))
            self.avatar.setPixmap(round_avatar(face, 36))
        self.name.setText(bud["name"])
        self.name.setToolTip(bud["name"])
        self.refresh_status()
        self.items["activity"].setProperty("current", self.shell.drawer_open)
        self.items["activity"].style().unpolish(self.items["activity"])
        self.items["activity"].style().polish(self.items["activity"])
        self.fill_recent()
        self.set_collapsed_text()

    def alone(self):
        """A personal Bud is the only one: no switcher and no list of other conversations."""
        chat = self.shell.chat
        return chat is not None and isValid(chat) and bool(chat.bud.get("personal"))

    def refresh_status(self):
        found = status_for(self.shell.chat)
        if found is None:
            self.indicator.hide()
            self.pill.hide()
            self.pulse.stop()
            self.indicator.setGraphicsEffect(None)
            return
        label, colour, pulsing = found
        self.pill.setText("●  " + label)
        self.indicator.setStyleSheet(f"background:{colour};border-radius:4px;")
        self.indicator.setToolTip(label)
        self.indicator.setAccessibleName(label)
        self.indicator.setVisible(self.collapsed)
        self.pill.setStyleSheet(
            f"QLabel#BudPill{{color:{colour};border:1px solid {colour};"
            "border-radius:8px;padding:1px 8px;font-size:11px;font-weight:500;}"
        )
        self.pill.setVisible(not self.collapsed)
        self.pill.setAccessibleName("Bud status: " + label)
        reduced = getattr(self.shell.window, "reduced_motion", False)
        if pulsing and not reduced and self.collapsed:
            if not self.pulse.isActive():
                self.pulse.start()
        else:
            self.pulse.stop()
            self.indicator.setGraphicsEffect(None)

    def beat(self):
        """Pulse only the compact task indicator while work is in progress."""
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        self.dot_phase = not self.dot_phase
        effect = self.indicator.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(self.indicator)
            self.indicator.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", effect)
        animation.setDuration(900)
        animation.setStartValue(effect.opacity())
        animation.setEndValue(0.72 if self.dot_phase else 1.0)
        animation.setEasingCurve(QEasingCurve(QEasingCurve.Type.InOutSine))
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def fill_recent(self):
        while self.recent.count():
            part = self.recent.takeAt(0).widget()
            if part is not None:
                part.deleteLater()
        if self.alone():
            return
        rows = self.shell.recent_buds()
        if not rows:
            empty = QLabel("No recent conversations")
            empty.setObjectName("BudEmpty")
            self.recent.addWidget(empty)
            empty.setVisible(not self.collapsed)
            return
        current = self.shell.chat.bud["id"] if self.shell.chat else None
        for bud in rows:
            row = NavButton("chat", bud["name"])
            row.setIcon(line_icon("chat", tokens(self.shell.dark)["muted"], 16))
            row.setToolTip("Private conversation with " + bud["name"])
            row.setProperty("current", bud["id"] == current)
            row.clicked.connect(lambda _=False, i=bud["id"]: self.shell.open_bud(i))
            self.recent.addWidget(row)
        self.set_collapsed_text()

    # -- behaviour --------------------------------------------------------------------
    def pick_bud(self):
        menu = QMenu(self)
        for bud in self.shell.workspace_buds():
            action = menu.addAction(bud["name"])
            action.triggered.connect(lambda _=False, i=bud["id"]: self.shell.open_bud(i))
        if menu.isEmpty():
            menu.addAction("No other Buds in this workspace").setEnabled(False)
        menu.exec(self.switcher.mapToGlobal(self.switcher.rect().bottomLeft()))

    def open_more(self):
        chat = self.shell.chat
        menu = QMenu(self)
        if chat is not None and isValid(chat):
            menu.addAction("Configure " + chat.bud["name"]).triggered.connect(chat.configure)
            if not chat.daily_update.isHidden() or chat.daily_update.isEnabled():
                if chat.tasks:
                    menu.addAction("Daily update").triggered.connect(chat.open_daily_update)
                    menu.addAction("Profile").triggered.connect(chat.open_profile)
        menu.addAction("Back to workspace").triggered.connect(self.shell.leave)
        menu.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def toggle_collapsed(self):
        self.collapsed = not self.collapsed
        target = NAV_COLLAPSED if self.collapsed else NAV_WIDTH
        self.identity.setVisible(True)
        reduced = getattr(self.shell.window, "reduced_motion", False)
        self.set_collapsed_text()
        self.fold.setToolTip("Expand sidebar" if self.collapsed else "Collapse sidebar")
        self.fold.setAccessibleName(self.fold.toolTip())
        if reduced or not self.isVisible():
            self.setFixedWidth(target)
            return
        self.setMinimumWidth(0)
        self.setMaximumWidth(self.width())
        animation = QPropertyAnimation(self, b"maximumWidth", self)
        animation.setDuration(200)
        animation.setStartValue(self.width())
        animation.setEndValue(target)
        animation.setEasingCurve(QEasingCurve(QEasingCurve.Type.OutExpo))
        animation.finished.connect(lambda: self.setFixedWidth(target))
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def set_collapsed_text(self):
        for button in self.findChildren(NavButton):
            if button is self.fold:
                continue
            button.setText("" if self.collapsed else button.full_text)
        direction = QHBoxLayout.Direction
        self.top.setDirection(direction.TopToBottom if self.collapsed else direction.LeftToRight)
        self.identity.layout().setContentsMargins(0 if self.collapsed else 6, 4, 0, 4)
        self.identity.layout().setDirection(
            direction.TopToBottom if self.collapsed else direction.LeftToRight
        )
        self.name.setVisible(not self.collapsed)
        alone = self.alone()
        self.switcher.setVisible(not alone)
        self.recent_title.setVisible(not self.collapsed and not alone)
        for label in self.findChildren(QLabel, "BudEmpty"):
            label.setVisible(not self.collapsed and not alone)
        self.refresh_status()


class BudShell(QWidget):
    """The page: nav rail on the left, the Bud conversation (and its drawer) beside it."""

    def __init__(self, window):
        super().__init__()
        self.window, self.chat = window, None
        self.previous, self.hidden_sidebar, self.hidden_tools = 0, False, False
        self.drawer_open = False
        self.setObjectName("BudShell")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.nav = BudNav(self)
        row.addWidget(self.nav)
        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)
        self.poll = QTimer(self)
        self.poll.setInterval(1000)
        self.poll.timeout.connect(self.nav.refresh_status)
        self.restyle()

    @property
    def dark(self):
        theme = getattr(self.window, "theme", None)
        return bool(theme and theme.name == "dark")

    def restyle(self):
        t = tokens(self.dark)
        self.setStyleSheet(f"QWidget#BudShell{{background:{t['canvas']};}}")
        self.nav.restyle()

    def recent_buds(self):
        from aedrova.desktop.bud_dms import saved_ids

        rows = {b["id"]: b for b in self.workspace_buds(all_rows=True)}
        return [rows[i] for i in saved_ids(self.window) if i in rows][:8]

    def workspace_buds(self, all_rows=False):
        account = getattr(self.window, "account_dialog", None)
        rows = getattr(account, "snapshot", {}).get("dots", []) if account else []
        current = self.chat.bud["id"] if self.chat and not all_rows else None
        return [
            r
            for r in rows
            if r.get("workspace_id") == self.window.workspace_id and r["id"] != current
        ]

    def attach(self, chat):
        old = self.chat
        if old is not None and old is not chat and isValid(old) and not old.closed:
            old.shell = None
            old.reject()
        self.chat = chat
        chat.shell = self
        self.drawer_open = False
        while self.stack.count():
            widget = self.stack.widget(0)
            self.stack.removeWidget(widget)
            if widget is not chat:
                widget.deleteLater()
        self.stack.addWidget(chat)
        chat.finished.connect(lambda *_: self.chat_closed(chat))
        self.restyle()
        self.nav.refresh()
        self.poll.start()
        chat.show()

    def chat_closed(self, chat):
        if chat is self.chat and getattr(chat, "shell", None) is self:
            self.chat = None
            self.leave()

    def drawer_changed(self, is_open):
        self.drawer_open = is_open
        self.nav.refresh()

    # -- nav actions --------------------------------------------------------------------
    def go_home(self):
        if self.chat and isValid(self.chat):
            if self.chat.rail is not None:
                self.chat.close_rail()
            self.chat.composer.editor.setFocus()
            self.chat.scroll_to_end()

    def meet(self):
        chat = self.chat
        if not chat or not isValid(chat) or not chat.current():
            return
        if chat.rail is None:
            chat.toggle_rail()
        if chat.rail is not None:
            chat.rail.open_tab("Customize")

    def toggle_activity(self):
        chat = self.chat
        if not chat or not isValid(chat) or not chat.current():
            return
        if chat.rail is not None and chat.rail.pages.currentIndex() != 0:
            chat.rail.open_tab("Activity")
            return
        chat.toggle_rail()

    def open_bud(self, bud_id):
        from aedrova.desktop.bud_chat import open_bud_chat

        if self.chat and isValid(self.chat) and self.chat.bud["id"] == bud_id:
            return
        open_bud_chat(self.window, bud_id)

    def leave(self):
        """Back to the workspace exactly as it was."""
        window = self.window
        self.poll.stop()
        chat = self.chat
        self.chat = None
        if chat is not None and isValid(chat) and not chat.closed:
            chat.shell = None
            chat.reject()
        if self.hidden_sidebar:
            window.sidebar.show()
        window.header.show()
        if self.hidden_tools:
            window.primary_navigation.show()
        window.pages.removeWidget(self)
        window.bud_shell = None
        window.notice.setMinimumHeight(30)
        window._reset_notice()
        window.select_tab(self.previous if self.previous < window.pages.count() else 0)
        self.deleteLater()


def show_shell(window, chat):
    """Put `chat` on the shell page, creating the page the first time."""
    shell = getattr(window, "bud_shell", None)
    if shell is None or not isValid(shell):
        shell = BudShell(window)
        shell.previous = window.pages.currentIndex()
        window.pages.addWidget(shell)
        window.bud_shell = shell
        shell.hidden_sidebar = window.sidebar.isVisible()
        window.sidebar.hide()
        window.header.hide()
        shell.hidden_tools = window.primary_navigation.isVisible()
        window.primary_navigation.hide()
        window.notice.setMinimumHeight(0)
        if not window.notice.text() or window.notice.text().startswith("Demo workspace"):
            window.notice.hide()
    if shell.chat is not chat:
        shell.attach(chat)
    window.pages.setCurrentWidget(shell)
    shell.nav.refresh()
