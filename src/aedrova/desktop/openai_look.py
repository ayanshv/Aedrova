"""The quiet, OpenAI-style look: soft grey fields, hairlines, pill actions and top tabs.

Colours come from the Theme tokens, so light and dark follow the same rules. Appended last to
the app stylesheet so it refines the earlier rules instead of replacing them.
"""

from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainterPath, QRegion
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QStyledItemDelegate,
    QWidget,
)


class RoundedMask(QObject):
    """Clips a widget to rounded corners, whatever its children paint."""

    def __init__(self, widget, radius):
        super().__init__(widget)
        self.widget, self.radius = widget, radius
        widget.installEventFilter(self)
        self.apply()

    def apply(self):
        path = QPainterPath()
        path.addRoundedRect(self.widget.rect().toRectF(), self.radius, self.radius)
        self.widget.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self.apply()
        return False


def floating_window(vertical):
    """The workspace is one sheet that fills the window, edge to edge."""
    vertical.setContentsMargins(0, 0, 0, 0)
    sheet = QFrame()
    sheet.setObjectName("FloatingSheet")
    body = QHBoxLayout(sheet)
    body.setContentsMargins(0, 0, 0, 0)
    body.setSpacing(0)
    vertical.addWidget(sheet, 1)
    return body


def install_top_tabs(header_layout, tab_buttons, index, select=None):
    """Header keeps Conversation and one "Workspace" menu for Project, Work, Files and People.

    The tab buttons stay as objects (hidden, still checkable) so keyboard use, tests and tab
    syncing do not change; the menu button names the open page when it is not Conversation.
    """
    from PySide6.QtWidgets import QPushButton

    from aedrova.desktop.controls import AppMenu

    bar = QFrame()
    bar.setObjectName("TopTabs")
    row = QHBoxLayout(bar)
    row.setContentsMargins(2, 2, 2, 2)
    row.setSpacing(1)
    for tab in tab_buttons:
        tab.setObjectName("TopTab")
        tab.setIcon(QIcon())
        tab.setFixedHeight(26)
        tab.setMinimumWidth(tab.fontMetrics().horizontalAdvance(tab.text()) + 46)
        row.addWidget(tab)
        tab.hide()
    more = QPushButton("Workspace  ⌄")
    more.setObjectName("TopTab")
    more.setCheckable(True)
    more.setFixedHeight(26)
    more.setAccessibleName("Open another workspace page")
    row.addWidget(more)
    bar.more = more

    def sync():
        for position, tab in enumerate(tab_buttons):
            if position and tab.isChecked():
                more.setText(tab.text().strip() + "  ⌄")
                more.setChecked(True)
                return
        more.setText("Workspace  ⌄")
        more.setChecked(False)

    def choose():
        menu = AppMenu(more)
        for tab in tab_buttons:
            menu.addAction(tab.text().strip(), tab.click)
        extras = bar.extras() if callable(getattr(bar, "extras", None)) else ()
        if extras:
            menu.addSeparator()
        for title, action in extras:  # what the quiet chrome no longer shows
            menu.addAction(title, action)
        menu.exec(more.mapToGlobal(more.rect().bottomLeft()))
        sync()

    bar.sync = sync
    people = QPushButton("People")
    people.setObjectName("PeoplePill")
    people.setFixedHeight(28)
    people.setAccessibleName("Open the people page")
    people.setCursor(Qt.CursorShape.PointingHandCursor)
    people.clicked.connect(lambda: tab_buttons[4].click())
    bar.people = people
    more.clicked.connect(lambda: choose())
    for tab in tab_buttons:
        tab.toggled.connect(lambda _=False: sync())
    header_layout.insertWidget(index, people)
    header_layout.insertWidget(index + 1, bar)
    return bar


def fade(color):
    """A quieter copy that can still be read, for controls that are not ready yet."""
    value = QColor(color)
    return f"rgba({value.red()},{value.green()},{value.blue()},150)"


def styles(t):
    dark = t.name == "dark"
    return f"""
    QWidget#Root {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
        stop:0 {"#4A2412" if dark else "#FFB27A"}, stop:1 {"#5E3418" if dark else "#FFD3A8"}); }}
    QFrame#FloatingSheet {{ background: {t.bg}; }}
    QPushButton#HeaderGhost {{ background: transparent; border: none; padding: 4px 10px;
        font-size: 12.5px; font-weight: 500; border-radius: 8px; }}
    QPushButton#HeaderGhost:hover {{ background: {t.surface}; }}
    QFrame#SharePeople {{ border-top: 1px solid {t.border}; border-bottom: 1px solid {t.border};
        padding: 6px 0; }}
    QPushButton#CopyLink {{ background: #E03202; color: #FFFFFF; border: none; border-radius: 12px;
        padding: 6px 18px; font-weight: 500; }}
    QPushButton#PeoplePill {{ border: 1px solid {t.border};
        border-radius: 12px; background: transparent;
        padding: 0 14px; font-size: 12.5px; color: {t.secondary}; }}
    QPushButton#PeoplePill:hover {{ background: {t.surface}; }}
    QStackedWidget#SettingsCard {{ background: {t.elevated}; border-radius: 16px; }}
    QLabel#SettingsAccountName {{ font-size: 14px; font-weight: 500; }}
    QPushButton#SettingsNavButton:checked {{ background: {t.surface}; }}
    QWidget#BuildPage QPushButton[role="outline"] {{ background: transparent; min-height: 30px;
        max-height: 30px; padding: 0 16px; border-radius: 16px; font-weight: 500;
        border: 1px solid {t.border}; }}
    QWidget#BuildPage QPushButton[role="outline"]:hover {{ background: {t.surface}; }}
    QWidget#BuildPage QLineEdit#HomeSearch, QWidget#BuildPage QComboBox {{ min-height: 30px;
        max-height: 30px; border-radius: 12px; padding: 0 12px; }}
    QWidget#BuildPage QLineEdit#HomeSearch {{ min-height: 32px; max-height: 32px; }}
    QWidget#BuildPage QComboBox {{ background: transparent; border: 1px solid {t.border};
        padding: 0 12px; }}
    QPushButton#SessionCard {{ background: {t.bg};
        border: 1px solid {t.border}; border-radius: 12px;
        text-align: left; }}
    QPushButton#SessionCard:hover {{ background: {t.surface}; }}
    QLabel#SessionCardTitle {{ font-size: 13.5px; font-weight: 500; }}
    QLineEdit#HomeSearch {{ background: {t.surface};
        border: none; border-radius: 16px; padding: 6px 14px; }}
    QPushButton#ViewToggle {{ border: none;
        border-radius: 12px; padding: 0 12px; background: transparent;
        color: {t.muted}; }}
    QPushButton#ViewToggle:checked {{ background: {t.surface}; color: {t.text}; }}
    QFrame#ChannelRail {{ background: {t.bg}; border-left: 1px solid {t.border}; }}
    QLabel#RailHeading {{ color: {t.secondary}; font-size: 11px; }}
    QLabel#RailTitle {{ color: {t.text}; font-size: 13px; }}
    QLabel#RailMuted {{ color: {t.secondary}; font-size: 12px; }}
    QPushButton#RailLink {{ border: none; background: transparent; color: {t.text};
        font-size: 12.5px; padding: 4px 0; text-align: left; }}
    QLabel#RailAvatar {{ border-radius: 12px; border: 2px solid {t.bg}; color: #FFFFFF;
        font-size: 9px; font-weight: 600; background: #E2725B; }}
    QLabel#RailAvatar[tone="1"] {{ background: #10A37F; }}
    QLabel#RailAvatar[tone="2"] {{ background: #D6336C; }}
    QLabel#RailAvatar[tone="3"] {{ background: #6C5CE7; }}
    QPushButton#FollowSwitch {{ border: none; border-radius: 8px; padding: 3px 12px;
        background: {t.surface}; font-size: 12px; }}
    QPushButton#FollowSwitch:checked {{ background: #E03202; color: #FFFFFF; }}
    QPushButton#RecentBuilds {{ background: transparent; border: none; border-radius: 8px;
        padding: 6px 8px; color: {t.secondary}; font-size: 12px; font-weight: 600;
        min-width: 140px; text-align: left; }}
    QPushButton#RecentBuilds:hover {{ background: {t.hover}; }}
    QPushButton#BuildOnThis {{ background: {t.accent}; color: {t.primary_text}; border: none;
        border-radius: 16px; padding: 0 12px; font-size: 12.5px; font-weight: 500; }}
    QScrollArea#BuildRun, QWidget#BuildRunPage {{ background: transparent; }}
    QLabel#RunPrompt {{ background: {t.surface}; color: {t.text}; border-radius: 16px;
        padding: 10px 14px; font-size: 14px; }}
    QLabel#WhyTitle {{ color: {t.text}; font-size: 14px; font-weight: 600; }}
    QLabel#WhyQuote {{ color: {t.secondary}; font-size: 13.5px; }}
    QPushButton#WhySource {{ background: transparent; border: none; padding: 0; margin: 0;
        min-height: 20px; color: {t.muted}; font-size: 12.5px; font-weight: 400;
        text-align: left; }}
    QPushButton#WhySource:enabled:hover, QPushButton#WhySource:enabled:focus {{
        color: {t.text}; text-decoration: underline; }}
    QLabel#WhyResult {{ font-size: 12.5px; color: {t.muted}; }}
    QWidget#WhyMark {{ color: {t.muted}; }}
    QLabel#WhyResult[state="checked"], QWidget#WhyMark[state="checked"] {{
        color: {"#6FCE9F" if t.name == "dark" else "#0B7A4B"}; }}
    QLabel#WhyResult[state="unchecked"], QWidget#WhyMark[state="unchecked"],
    QLabel#WhyResult[state="missing"], QWidget#WhyMark[state="missing"] {{
        color: {t.accent_text}; }}
    QWidget#BuildRun QFrame#AgentTool[state="running"] {{ border-color: {t.border}; }}
    QWidget#BuildRun QWidget#RunSteps, QWidget#BuildRun QFrame#AgentCardPanel {{
        background: {t.surface if t.name == "dark" else t.bg}; border: none;
        border-radius: 12px; }}
    QWidget#BuildPage QFrame#BuildSide {{ background: {t.surface if t.name == "dark" else t.bg};
        border: none; border-radius: 12px; }}
    QFrame#SideRule {{ background: {t.border}; border: none; }}
    QPushButton#SideTab {{ background: transparent; color: {t.muted}; border: none;
        border-radius: 8px; padding: 4px 10px; min-height: 20px; }}
    QPushButton#SideTab:checked {{ background: {t.surface}; color: {t.text}; }}
    QPushButton#SideTab:disabled {{ color: {fade(t.muted)}; }}
    QLabel#ReviewNote {{ padding: 22px 24px; }}
    QLineEdit#SideAddress {{ background: {t.surface}; color: {t.muted}; border: none;
        border-radius: 12px; min-height: 24px; max-height: 24px; padding: 0 8px; }}
    QLabel#BuildTitle {{ font-size: 38px; font-weight: 400; }}
    QLabel#BuildHint {{ font-size: 11.5px; color: {t.muted}; }}
    QFrame#TopTabs {{ background: transparent; border-radius: 8px; }}
    QPushButton#TopTab {{ background: transparent; border: none; border-radius: 8px;
        padding: 0 7px; font-size: 12.5px; color: {t.muted}; text-align: center; }}
    QPushButton#TopTab:hover {{ color: {t.text}; }}
    QPushButton#TopTab:checked {{ background: {t.hover if dark else t.bg}; color: {t.text};
        font-weight: 600; }}
    QFrame#Sidebar {{ background: {t.sidebar}; border: none; }}
    QFrame#Sidebar QPushButton#SidebarFooter {{ border: none;
        border-top: 1px solid {t.border}; border-radius: 0;
        text-align: left;
        padding: 0 10px; font-weight: 400; font-size: 14px; background: transparent; }}
    QFrame#Sidebar QLabel[role='section'] {{ color: {t.muted}; font-size: 12.5px;
        font-weight: 500; letter-spacing: 0; }}
    QListWidget#Navigation::item {{ height: 38px; border-radius: 8px; padding-left: 10px; }}
    QListWidget#Navigation[people="true"]::item {{ height: 38px; }}
    QListWidget#Navigation::item:selected {{ background: {t.hover}; color: {t.text};
        font-weight: 400; }}
    QFrame#Sidebar QPushButton#SidebarRow {{ padding: 0 10px; min-height: 36px; max-height: 36px;
        font-weight: 400; font-size: 14px; }}
    QFrame#ModeSwitch {{ background: {t.surface}; border-radius: 16px; }}
    QPushButton#ModeTab {{ background: transparent; border: 1px solid transparent;
        border-radius: 16px; padding: 0; text-align: center; font-size: 13px; font-weight: 500;
        color: {t.secondary}; }}
    QPushButton#ModeTab:hover {{ color: {t.text}; }}
    QPushButton#ModeTab:checked {{ background: {t.sidebar}; color: {t.text};
        border: 1px solid {"rgba(255,255,255,0.12)" if dark else "rgba(0,0,0,0.12)"}; }}
    QFrame#ChannelHeader {{ background: {t.bg}; border: none; }}
    QPushButton[role='outline'] {{ background: {t.surface}; border: none; border-radius: 8px;
        padding: 5px 12px; font-weight: 550; }}
    QPushButton[role='outline']:hover {{ background: {t.hover}; border: none; }}
    QPushButton[role='primary'] {{ background: {t.accent}; color: {t.primary_text};
        border-radius: 16px; padding: 7px 18px; min-height: 22px; font-weight: 600; }}
    QPushButton#LoginSubmit {{ min-height: 44px; }}  /* the rule above squashed it to 24px */
    QPushButton[role='primary']:hover {{ background: {t.accent_hover}; }}
    QPushButton[role='primary']:pressed {{ background: {t.accent_pressed}; }}
    QPushButton[role='primary']:disabled {{ background: {t.hover}; color: {t.muted}; }}
    QLineEdit {{ background: {t.surface}; border: 1.5px solid transparent;
        border-radius: 12px; padding: 8px 14px; }}
    QLineEdit:focus {{ border: 1.5px solid {t.accent}; background: {t.surface}; }}
    QFrame#Composer {{ background: {t.composer}; border: none; border-radius: 16px; }}
    QFrame#Composer[focused='true'] {{ background: {t.composer}; border: none; }}
    QFrame#ConversationHeader {{ background: {t.bg}; border: none;
        border-bottom: 1px solid {t.border}; }}
    QLabel#SpaceSymbol {{ color: {t.text}; font-weight: 400; font-size: 17px; }}
    QLabel#ComposerHint {{ font-size: 11px; padding: 0 4px; color: {t.muted}; }}
    QFrame#ContextStrip {{ background: {t.surface}; border-top-left-radius: 14px;
        border-top-right-radius: 14px;
        border-bottom-left-radius: 0; border-bottom-right-radius: 0; }}
    QLabel#ContextPart {{ color: {t.muted}; font-size: 12px; background: transparent; }}
    QFrame#InsetGroup {{ background: {t.surface}; border: none; border-radius: 12px; }}
    QPushButton#InsetRow[primary="true"], QPushButton#InsetRow[primary="true"]:hover {{
        background: {t.surface}; border-color: transparent; }}
    QPushButton#InsetRow[primary="true"]:focus {{ border-color: {t.muted}; }}
    QPushButton#InsetRow[primary="true"] QLabel#InsetTitle {{ color: {t.text}; }}
    QPushButton#InsetRow:hover {{ background: {t.hover}; }}
    QPushButton#InsetRow QLabel#InsetTitle {{ font-size: 13.5px; font-weight: 600; }}
    QLabel#StatusChip {{ background: {t.bg}; color: {t.muted}; border-radius: 8px;
        padding: 2px 9px; font-size: 11.5px; font-weight: 600; }}
    QLabel#StatusChip[kind="good"] {{ background: {"#16301F" if dark else "#E6F6EC"};
        color: {"#6FD39A" if dark else "#17753F"}; }}
    QLabel#StatusChip[kind="bad"] {{ background: {"#3A1D1D" if dark else "#FDECEC"};
        color: {"#F19292" if dark else "#B42318"}; }}
    QLabel#StatusChip[kind="live"] {{ background: {t.accent_bg}; color: {t.accent_text}; }}
    QDialog QWidget#SettingsSidebar QPushButton:checked,
    QDialog QWidget#SettingsSidebar QPushButton:checked:hover {{ background: {t.surface};
        color: {t.text}; font-weight: 600; }}
    QDialog QWidget#SettingsSidebar QPushButton:hover {{ background: {t.surface}; }}
    QLineEdit:focus {{ border: 1px solid {t.muted}; }}
    QListWidget[accountList="true"]::item:selected,
    QListWidget#Navigation::item:selected:active {{ background: {t.hover}; color: {t.text}; }}
    QPushButton#HeaderBrowser {{ background: {t.surface}; border: none; border-radius: 8px;
        padding: 5px 12px; min-height: 22px; font-size: 12.5px; font-weight: 550; }}
    QPushButton#HeaderBrowser:checked {{ background: {t.hover}; }}
    QPushButton#SidebarFooter {{ background: transparent; border: none; text-align: left;
        padding: 6px 10px; border-radius: 8px; font-weight: 600; font-size: 13px; }}
    QPushButton#SidebarFooter:hover {{ background: {t.hover}; }}
    QFrame#AgentCardPanel {{ background: {t.surface}; border: none; border-radius: 4px; }}
    QLabel#AgentCardCode {{ background: {t.bg}; border: none; border-radius: 8px;
        padding: 9px 12px; }}
    QFrame#AgentCardPanel QPushButton[role='outline'] {{ background: transparent;
        border: none; color: {t.secondary}; padding: 0 10px; }}
    QFrame#AgentCardPanel QPushButton[role='outline']:hover {{ background: {t.hover};
        color: {t.text}; }}
    QFrame#RunCard {{ background: transparent; border: none; }}
    QPushButton#RunCardHead {{ background: transparent; border: none; color: {t.muted};
        text-align: left; }}
    QPushButton#RunCardHead:hover {{ color: {t.text}; }}
    QLabel#ReviewTab {{ background: {t.surface}; border-radius: 8px; padding: 3px 12px;
        font-weight: 600; font-size: 12.5px; }}
    QFrame#ValueGroup {{ background: {t.surface}; border: none; border-radius: 4px; }}
    QFrame#ValueLine {{ background: {t.border}; border: none; margin: 0 16px; }}
    QWidget#ValueRow {{ background: transparent; }}
    QWidget#ValueRow QLabel {{ background: transparent; }}
    QLabel#ValueTitle {{ font-size: 13.5px; font-weight: 600; }}
    QWidget#ValueRow QLineEdit {{ background: {t.bg}; padding: 6px 12px; min-width: 180px; }}
    QWidget#ValueRow QPushButton:!default[role='outline'] {{ background: {t.bg}; }}
    QPushButton[chip="true"]:checked, QPushButton#CategoryTab:checked {{ background: {t.hover};
        color: {t.text}; }}
    QPushButton#ComposerTool {{ background: transparent; border: none; border-radius: 8px;
        color: {t.muted}; font-size: 13px; font-weight: 600; padding: 0; }}
    QPushButton#ComposerTool:hover {{ background: {t.hover}; color: {t.text}; }}
    QPushButton#ThreadTab {{ background: transparent; border: none; padding: 0 10px;
        font-size: 12.5px; color: {t.muted}; border-radius: 8px; }}
    QPushButton#ThreadTab:hover {{ background: {t.surface}; color: {t.text}; }}
    QDialog {{ background: {t.bg if not dark else t.elevated}; }}
    QDialog QLabel[role='heading'] {{ font-size: 19px; font-weight: 620; }}
    """


def person_icon(name, tone, theme, size=22):
    """A round initials avatar for a sidebar row, in the same colours the messages use."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QFont, QPainter, QPixmap

    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(theme.avatars[tone % len(theme.avatars)]))
    box = QRectF(0, 0, size * ratio, size * ratio)
    painter.drawEllipse(box)
    painter.setPen(QColor("#FFFFFF"))
    font = QFont()
    font.setPixelSize(int(size * ratio * 0.42))
    font.setBold(True)
    painter.setFont(font)
    letters = "".join(part[0] for part in name.split()[:2]).upper() or "?"
    painter.drawText(box, Qt.AlignmentFlag.AlignCenter, letters)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return QIcon(pixmap)


class ContextStrip(QFrame):
    """The quiet strip above the composer: where this message goes and who will see it."""

    def __init__(self):
        super().__init__()
        from PySide6.QtWidgets import QLabel

        self.setObjectName("ContextStrip")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 7, 14, 7)
        row.setSpacing(18)
        self.where, self.who, self.threads = QLabel(), QLabel(), QLabel()
        for part in (self.where, self.who, self.threads):
            part.setObjectName("ContextPart")
            row.addWidget(part)
        row.addStretch(1)

    def show_channel(self, channel):
        if channel.direct:
            self.where.setText(f"○  {channel.name}")
            self.who.setText("Direct message")
            self.threads.setText("Only you two")
            return
        self.where.setText(f"#  {channel.name}")
        self.who.setText(
            "Private · invited people" if channel.private else "Everyone in the workspace"
        )
        self.threads.setText("Replies in threads")


class Scrim(QFrame):
    """A soft dim over the app while a small dialog is open, so the dialog reads as a card."""

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("Scrim")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setStyleSheet("QFrame#Scrim { background: rgba(10, 10, 24, 80); }")
        window.installEventFilter(self)
        self.fit()

    def fit(self):
        self.setGeometry(self.parentWidget().rect())

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self.fit()
        return False


def show_scrim(dialog):
    """Dims the app behind a short dialog. Full pages such as Settings stay undimmed."""
    parent = dialog.parentWidget()
    if parent is None or dialog.width() > 720 or getattr(dialog, "no_scrim", False):
        return
    window = QWidget.window(parent)  # some dialogs define their own `window` attribute
    if not window.isVisible() or window.findChild(Scrim) is not None:
        return
    scrim = Scrim(window)
    scrim.show()
    scrim.raise_()
    dialog.scrim = scrim


def hide_scrim(dialog):
    scrim = getattr(dialog, "scrim", None)
    if scrim is not None:
        dialog.scrim = None
        scrim.hide()
        scrim.setParent(None)  # gone from the window's children at once, not after the event loop
        scrim.deleteLater()


UNREAD_ROLE = int(Qt.ItemDataRole.UserRole) + 2


class UnreadBadgeDelegate(QStyledItemDelegate):
    """A channel row with its unread count set quietly at the right, not in the name."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        count = index.data(UNREAD_ROLE) or 0
        if not count:
            return
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        font = painter.font()
        font.setPointSizeF(max(8.0, font.pointSizeF() - 1.5))
        font.setWeight(font.Weight.DemiBold)
        painter.setFont(font)
        text = str(count) if count < 100 else "99+"
        width = max(18, painter.fontMetrics().horizontalAdvance(text) + 12)
        rect = QRectF(option.rect.right() - width - 8, option.rect.center().y() - 9, width, 18)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 0))
        painter.setPen(QColor(option.palette.color(option.palette.ColorRole.Text)))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()
