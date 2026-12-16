"""Workroom semantic palette: neutral surfaces, blue action and quiet state hierarchy."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFontDatabase, QPalette


@dataclass(frozen=True)
class Theme:
    name: str
    canvas: str
    bg: str
    rail: str
    sidebar: str
    surface: str
    hover: str
    border: str
    text: str
    secondary: str
    muted: str
    accent: str
    accent_bg: str
    accent_text: str
    primary_text: str
    avatars: tuple[str, ...]
    header: str
    elevated: str
    composer: str
    preview: str
    accent_hover: str
    accent_pressed: str
    link: str = "#1954D1"


LIGHT = Theme(
    "light",
    "#F5F6F8",
    "#FFFFFF",
    "#F5F6F8",
    "#F5F6F8",
    "#F5F6F8",
    "#EBEBEE",
    "#E4E7EC",
    "#20242C",
    "#414955",
    "#5B6573",
    "#246BFD",
    "#EDF3FF",
    "#1954D1",
    "#FFFFFF",
    ("#E4E7EC", "#EDEDEF", "#E4E4E7", "#E9E9EC"),
    "#FFFFFF",
    "#FFFFFF",
    "#FFFFFF",
    "#F5F6F8",
    "#1954D1",
    "#004C99",
)
DARK = Theme(
    "dark",
    "#1B1B1B",
    "#222222",
    "#181818",
    "#1F1F1F",
    "#292929",
    "#353535",
    "#444444",
    "#F2F2F2",
    "#BDBDBD",
    "#B0B0B0",
    LIGHT.accent,
    "#353535",
    "#D6D6D6",
    LIGHT.primary_text,
    ("#383838", "#303030", "#3E3E3E", "#353535"),
    "#1E1E1E",
    "#303030",
    "#292929",
    "#F5F6F8",
    LIGHT.accent_hover,
    LIGHT.accent_pressed,
    "#8FBCFF",
)


def syntax_colors(theme: Theme):
    """Code colours for the review panel: a small, muted set, never the diff's red or green."""
    if theme.name == "dark":
        return {
            "keyword": "#D2A8FF",
            "string": "#A5D6FF",
            "comment": "#8B949E",
            "number": "#79C0FF",
            "function": "#FFA657",
            "type": "#E3B341",
        }
    return {
        "keyword": "#8250DF",
        "string": "#0B6E99",
        "comment": "#6E7781",
        "number": "#0550AE",
        "function": "#953800",
        "type": "#9A6700",
    }


def diff_tints(theme: Theme):
    """Row tints and +/− sign colours for added and removed lines."""
    if theme.name == "dark":
        return {
            "add_bg": "#1E3326",
            "add_bar": "#3FB950",
            "remove_bg": "#3A2224",
            "remove_bar": "#F85149",
            "fold_text": theme.muted,
        }
    return {
        "add_bg": "#E8F5EC",
        "add_bar": "#1A7F37",
        "remove_bg": "#FCECEC",
        "remove_bar": "#CF222E",
        "fold_text": theme.muted,
    }


def link_color(dark):
    return DARK.link if dark else LIGHT.link


def palette(theme: Theme):
    result = QPalette()
    for role, color in (
        (QPalette.ColorRole.Window, theme.bg),
        (QPalette.ColorRole.WindowText, theme.text),
        (QPalette.ColorRole.Base, theme.bg),
        (QPalette.ColorRole.AlternateBase, theme.surface),
        (QPalette.ColorRole.Text, theme.text),
        (QPalette.ColorRole.Button, theme.surface),
        (QPalette.ColorRole.ButtonText, theme.text),
        (QPalette.ColorRole.Highlight, theme.accent_bg),
        (QPalette.ColorRole.HighlightedText, theme.accent_text),
        (QPalette.ColorRole.PlaceholderText, theme.muted),
        (QPalette.ColorRole.ToolTipBase, theme.elevated),
        (QPalette.ColorRole.ToolTipText, theme.text),
    ):
        result.setColor(role, QColor(color))
    if theme.name == "dark":
        for role, color in (
            (QPalette.ColorRole.Midlight, theme.hover),
            (QPalette.ColorRole.Mid, theme.border),
            (QPalette.ColorRole.Dark, theme.rail),
            (QPalette.ColorRole.Light, theme.elevated),
        ):
            result.setColor(role, QColor(color))
    for role in (
        QPalette.ColorRole.Text,
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.ButtonText,
        QPalette.ColorRole.PlaceholderText,
    ):
        result.setColor(QPalette.ColorGroup.Disabled, role, QColor(theme.muted))
    return result


def permission_warning(theme):
    """Owner-selected Full access orange with theme-specific subtle surfaces."""
    return "#ED8B4A", "#3C2B20" if theme.name == "dark" else "#FFF0E4"


TITLE_FONT = "Plus Jakarta Sans"
_title_font_family = None


def title_font_family():
    """Registers the bundled title font once and returns its family, or a system fallback."""
    global _title_font_family
    if _title_font_family is None:
        path = Path(__file__).parent / "assets" / "fonts" / "PlusJakartaSans.ttf"
        found = QFontDatabase.addApplicationFont(str(path))
        families = QFontDatabase.applicationFontFamilies(found) if found >= 0 else []
        _title_font_family = families[0] if families else TITLE_FONT
    return _title_font_family


def aura_styles(t):
    """The workspace's bars and lists are see-through, so the colour behind them shows."""
    veil = QColor(t.header)
    bar = f"rgba({veil.red()},{veil.green()},{veil.blue()},140)"
    return f"""
    QFrame#Topbar {{ background: {bar}; }}
    QFrame#ChannelHeader, QFrame#Rail, QWidget#Segments {{ background: transparent; }}
    QDialog#ConversationPeople, QDialog#ConversationFiles {{ background: transparent; }}
    QDialog#ConversationPeople QListWidget#ChatResults,
    QDialog#ConversationFiles QListWidget#ChatResults {{ background: transparent;
        border: none; padding: 0; }}
    QDialog#ConversationPeople QListWidget#ChatResults::item,
    QDialog#ConversationFiles QListWidget#ChatResults::item {{ background: {t.surface};
        border: 1px solid {t.border}; border-radius: 12px; margin: 0 0 8px 0; }}
    QDialog#ConversationPeople QListWidget#ChatResults::item:hover,
    QDialog#ConversationFiles QListWidget#ChatResults::item:hover {{ background: {t.hover}; }}
    QWidget#Root QLabel[role='muted'], QWidget#Root QLabel[role='section'],
    QWidget#Root QLabel#ShortcutFooter {{ color: {t.secondary}; }}
    """


def google_colors(dark):
    """Google file cards: a flat grey well, paper, and Google's suggestion marks."""
    if dark:
        return {
            "well": "#2A2A2A", "paper": "#202020", "edge": "#3A3A3A", "ink": "#DADCE0",
            "heading": "#E8EAED", "added": "#81C995", "removed": "#F28B82",
            "tag": "#22382A", "tag_ink": "#81C995", "docs": "#8AB4F8", "slides": "#FDD663",
            "current": "#F4B400",
        }  # fmt: skip
    return {
        "well": "#F1F3F4", "paper": "#FFFFFF", "edge": "#E0E3E7", "ink": "#3C4043",
        "heading": "#202124", "added": "#188038", "removed": "#D93025",
        "tag": "#E6F4EA", "tag_ink": "#137333", "docs": "#1A73E8", "slides": "#B06000",
        "current": "#F4B400",
    }  # fmt: skip


def google_card_styles(t):
    g = google_colors(t.name == "dark")
    hair = "#2C2C2C" if t.name == "dark" else "#EEF0F3"
    tint = QColor(t.accent)
    ring = f"rgba({tint.red()}, {tint.green()}, {tint.blue()}, 150)"
    return f"""
    QFrame#GoogleCard {{ background: {t.bg}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QFrame#GoogleCard[settled="true"] {{ background: transparent; border: none; }}
    QFrame#GoogleCard QLabel {{ background: transparent; }}
    QFrame#GoogleCardWell {{ background: {g["well"]};
        border: none; border-radius: 0; }}
    QFrame#GoogleCardWell[top="true"] {{ border-top-left-radius: 11px;
        border-top-right-radius: 11px; }}
    QScrollArea#GoogleCardScroll {{ background: transparent; border: none; }}
    QScrollArea#GoogleCardScroll > QWidget#qt_scrollarea_viewport {{
        background: transparent; }}
    QFrame#GoogleCardPaper {{ background: {g["paper"]}; border: 1px solid {g["edge"]};
        border-bottom: none; border-top-left-radius: 3px; border-top-right-radius: 3px; }}
    QFrame#GoogleCardSlide {{ background: {g["paper"]}; border: 1px solid {g["edge"]};
        border-radius: 4px; }}
    QLabel#GoogleCardPaperHeading {{ color: {g["heading"]}; font-size: 12px;
        font-weight: 600; }}
    QLabel#GoogleCardSlideTitle {{ color: {g["heading"]}; font-size: 14px;
        font-weight: 500; }}
    QLabel#GoogleCardLine {{ color: {g["ink"]}; font-size: 11px; }}
    QLabel#GoogleCardLine[mark="added"] {{ color: {g["added"]}; text-decoration: underline; }}
    QLabel#GoogleCardLine[mark="removed"] {{ color: {g["removed"]};
        text-decoration: line-through; }}
    QFrame#GoogleCard QLabel#GoogleCardTag {{ color: {g["tag_ink"]}; background: {g["tag"]};
        font-size: 10px;
        border-radius: 4px; padding: 1px 6px; }}
    QLabel#GoogleCardCell {{ color: {t.text}; font-size: 12px; }}
    QLabel#GoogleCardCell[role="head"] {{ color: {t.muted}; font-weight: 600; }}
    QLabel#GoogleCardCell[role="before"] {{ color: {t.muted}; }}
    QLabel#GoogleCardTitle {{ color: {t.text}; font-size: 13.5px; font-weight: 600; }}
    QLabel#GoogleCardMeta {{ color: {t.muted}; font-size: 12px; }}
    QLabel#GoogleCardHeading {{ color: {t.text}; font-size: 13.5px; font-weight: 600; }}
    QLabel#GoogleCardWhy, QLabel#GoogleCardSettled {{ color: {t.muted}; font-size: 12px; }}
    QLabel#GoogleCardSettled {{ font-size: 12.5px; }}
    QPushButton#GoogleCardAction {{ background: transparent; border: 1px solid transparent;
        color: {g["docs"]}; font-size: 12.5px; font-weight: 500; padding: 6px 8px;
        border-radius: 8px; min-height: 0; }}
    QPushButton#GoogleCardAction[app="slides"] {{ color: {g["slides"]}; }}
    QPushButton#GoogleCardAction:hover {{ background: {hair}; }}
    QPushButton#GoogleCardAction:focus {{ border-color: {ring}; }}
    QFrame#GoogleCardFoot {{ background: transparent; border: none;
        border-top: 1px solid {hair}; border-radius: 0; }}
    """


def stylesheet(t: Theme, *, reduced_transparency=False):

    family = title_font_family()
    checkbox = (Path(__file__).parent / "assets/checkbox-checked.svg").as_posix()
    white = t.name == "light"
    permission_ink, permission_bg = permission_warning(t)
    capsule = t.bg
    if reduced_transparency:
        capsule = t.surface
    selected = t.accent_bg
    tint = QColor(t.accent)
    # A soft focus ring, never a hard outline.
    ring = f"rgba({tint.red()}, {tint.green()}, {tint.blue()}, 150)"
    overlay = t.bg if white else t.elevated
    tour_card = (
        "qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FFFFFF,stop:1 #F6EFFF)" if white else overlay
    )
    control = t.bg if white else t.surface
    composer = capsule if white else t.composer
    placeholder = "" if white else f"placeholder-text-color: {t.muted};"
    from aedrova.desktop.login_preview import STAGE

    stage = STAGE[t.name]
    # Sign-in: a near-black pill on the light card, a near-white one on the dark card.
    field = "#FFFFFF" if white else "#242424"
    submit = (
        "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #3B404D,stop:1 #16181E)"
        if white
        else "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:1 #DCDFE5)"
    )
    submit_hover = (
        "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #4A5060,stop:1 #22252D)"
        if white
        else "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:1 #E9EBEF)"
    )
    submit_pressed = "#16181E" if white else "#D2D5DC"
    submit_edge = "#16181E" if white else "#FFFFFF"
    submit_ink = "#FFFFFF" if white else "#16181D"
    # Apple allows its button in white with an outline, or black; Google sits beside it to match.
    provider = "#FFFFFF" if white else "#000000"
    provider_ink = "#000000" if white else "#FFFFFF"
    provider_edge = "#DADDE3" if white else "#3A3A3A"
    provider_hover = "#F4F5F7" if white else "#161616"
    return f"""
    QFrame#DictationStrip, QFrame#UploadProgress {{ background: {t.canvas};
        border: none; border-radius: 12px; }}
    QFrame#DictationStrip QLabel {{ color: {t.text}; font-size: 12px; }}
    QFrame#TypingBubble {{ background: {t.surface}; border-radius: 12px; }}
    QProgressBar#UploadMeter {{ border: none; background: {t.surface};
        height: 3px; max-height: 3px; border-radius: 1px; }}
    QProgressBar#UploadMeter::chunk {{ background: {t.accent}; border-radius: 1px; }}
    QDialog#Connectors {{ background: {t.bg}; }}
    QDialog#EmbeddedConnectors {{ background: transparent; }}
    QFrame#ConnectorRail {{ background: {t.canvas}; border-right: 1px solid {t.border}; }}
    QWidget#ConnectorGallery {{ background: transparent; }}
    QWidget#ConnectorPage {{ background: {t.bg}; }}
    QFrame#ConnectorCard {{ background: {t.bg}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QFrame#ConnectorCard:hover {{ border-color: {t.accent}; }}
    QFrame#ConnectorFeature {{ background: {t.canvas}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QLabel#ConnectorGlyph {{ background: {t.canvas}; border-radius: 8px; color: {t.text}; }}
    QDialog#BudSetup {{ background: {t.canvas}; }}
    QFrame#BudSetupPanel {{ background: transparent; border: none; }}
    QPushButton#BudBack {{ background: transparent; border: 0; color: {t.muted};
        padding: 8px 6px; }}
    QPushButton#BudBack:hover {{ color: {t.text}; }}
    QWidget#BudSetupPage {{ background: transparent; }}
    QWidget#BudRoleCard {{ background: {t.surface}; border: 1px solid {t.border};
        border-radius: 16px; }}
    QFrame#BudConnectRow {{ background: transparent; border-radius: 12px; }}
    QFrame#BudConnectRow:hover {{ background: {t.surface}; }}
    QLabel#BudConnectIcon {{ background: {t.surface}; border-radius: 8px; }}
    QLabel#BudConnectName {{ color: {t.text}; font-weight: 600; }}
    QPushButton#BudConnectAction {{ border-radius: 16px; padding: 5px 12px; font-weight: 600; }}
    QPushButton#BudConnectAction[connected="true"] {{ color: #3FB27F; background: transparent;
        border-color: transparent; }}
    QLineEdit#BudIntroName {{ border-radius: 12px; padding: 0 12px; font-size: 15px; }}
    QFrame#BudSetupPanel QScrollArea {{ background: transparent; border: none; }}
    QPushButton#BudContinue {{ border-radius: 8px; padding: 8px 18px; font-weight: 600; }}
    QToolButton[budAppearance="true"] {{ border: 1px solid transparent;
        border-radius: 12px; padding: 6px; }}
    QToolButton[budAppearance="true"]:hover {{ background: {t.hover}; }}
    QToolButton[budAppearance="true"]:checked {{ border: 1px solid {t.accent};
        background: {t.accent_bg}; }}
    QToolButton[budAppearance="true"] {{ color: {t.text}; background: transparent;
        font-size: 12px; }}
    QToolButton[budAppearance="true"]:focus {{ border: 1px solid {ring}; }}
    QToolButton[budAppearance="true"]:pressed {{ background: {t.border}; }}
    QToolButton[budAppearance="true"]:disabled {{ color: {t.muted}; }}
    QTabBar#BudTabs::tab {{ background: transparent; color: {t.muted}; padding: 6px 12px;
        margin: 0 2px; border: none; border-bottom: 2px solid transparent; font-size: 13px; }}
    QTabBar#BudTabs::tab:hover {{ color: {t.text}; }}
    QTabBar#BudTabs::tab:selected {{ color: {t.text}; border-bottom: 2px solid {t.accent}; }}
    QTabBar#BudTabs::tab:focus {{ color: {t.text}; }}

    QWidget {{ color: {t.text}; font-size: 14px; }}
    QFrame#Topbar {{ border-bottom: 1px solid {t.border}; }}
    QFrame#GettingStarted {{ background: {t.surface}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QFrame#ChannelHeader {{ border-bottom: 1px solid {t.border}; }}
    QWidget#SettingsSection {{ border-bottom: 1px solid {t.border}; }}
    QLabel#AgentIdentity {{ color: {t.accent_text}; background: {t.accent_bg};
        font-size: 12px; padding: 2px 6px; border-radius: 4px; }}
    QMainWindow, QStackedWidget#AccountPages, QWidget#AccountPage {{ background: {t.bg}; }}
    QDialog {{ background: {overlay}; }}
    QDialog#ConversationPeople, QDialog#ConversationFiles {{ background: {t.bg}; }}
    QWidget#DialogContent {{ background: transparent; }}
    QDialog#AccountDialog {{ background: {t.bg}; border: none; }}
    QWidget#AccountLoginCard {{ background: transparent; border: none;
        border-radius: 0; }}
    QDialog#AccountDialog[loginStage="true"] {{ background: {stage["stage"]}; }}
    QWidget#AccountLoginCard QLabel#LoginTitle {{ font-size: 24px; font-weight: 600;
        color: {t.text}; }}
    QWidget#AccountLoginCard QLabel#LoginSubtitle {{ font-size: 14px; color: {t.secondary}; }}
    QLabel#LoginFieldCaption {{ color: {t.text}; font-weight: 600; font-size: 13px; }}
    QLineEdit#LoginField {{ background: {field}; border: 1px solid {stage["edge"]};
        border-radius: 16px; padding: 0 16px; font-size: 14px; }}
    QLineEdit#LoginField:hover:enabled {{ border-color: {t.muted}; }}
    QLineEdit#LoginField:focus {{ border-color: {ring}; }}
    QLineEdit#LoginField:read-only {{ color: {t.secondary}; background: {t.surface}; }}
    QCheckBox#LoginRemember {{ color: {t.secondary}; }}
    QPushButton#LoginInlineAction, QPushButton#LoginFooterAction {{ background: transparent;
        border: 1px solid transparent; padding: 6px 4px; font-weight: 500; color: {t.text}; }}
    QPushButton#LoginInlineAction:hover, QPushButton#LoginFooterAction:hover {{
        color: {t.accent_text}; background: transparent; }}
    QPushButton#LoginSubmit {{ background: {submit}; color: {submit_ink};
        border: 1px solid {submit_edge}; border-radius: 16px; font-weight: 600;
        font-size: 14px; padding: 0 42px 0 18px; text-align: center; }}
    QPushButton#LoginSubmit:hover:enabled {{ background: {submit_hover}; }}
    QPushButton#LoginSubmit:pressed:enabled {{ background: {submit_pressed}; }}
    QPushButton#LoginSubmit:focus:enabled {{ border-color: {t.accent}; }}
    QPushButton#LoginSubmit:disabled {{ background: {t.hover}; color: {t.muted};
        border-color: {t.border}; }}
    QPushButton#LoginBack {{ border-radius: 16px; padding: 8px 16px; }}
    QFrame#LoginDivider {{ background: {stage["edge"]}; border: none; }}
    QPushButton#LoginProviderButton {{ background: {provider}; color: {provider_ink};
        border: 1px solid {provider_edge}; border-radius: 16px; font-weight: 500;
        font-size: 14px; text-align: center; padding: 0 18px; }}
    QPushButton#LoginProviderButton:hover:enabled {{ background: {provider_hover}; }}
    QPushButton#LoginProviderButton:pressed:enabled {{ background: {provider_edge}; }}
    QPushButton#LoginProviderButton:focus:enabled {{ border-color: {ring}; }}
    QPushButton#LoginProviderButton:disabled {{ color: {t.muted}; }}
    QFrame#InsetGroup {{ background: {t.surface}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QFrame#InsetSeparator {{ background: {t.border}; border: none; margin-left: 46px; }}
    QPushButton#InsetRow {{ background: transparent; border: none; border-radius: 12px;
        padding: 0; text-align: left; }}
    QPushButton#InsetRow:hover {{ background: {t.hover}; }}
    QPushButton#InsetRow QLabel {{ background: transparent; }}
    QPushButton#SidebarRow {{ padding: 7px 10px; border-radius: 8px; font-weight: 500;
        text-align: left; color: {t.secondary}; font-size: 13px; min-height: 20px; }}
    QPushButton#SidebarRow:hover {{ background: {t.hover}; }}
    QPushButton#WorkspaceAction {{ padding: 0; border: none; border-radius: 12px;
        background: transparent; }}
    QPushButton#WorkspaceAction:hover {{ background: {t.hover}; }}
    QPushButton#WorkspaceAction:focus {{ border: 1px solid {ring}; }}
    QPushButton#WorkspaceAction[role="primary"] {{ background: {t.accent}; }}
    QPushButton#WorkspaceAction[role="primary"]:hover {{ background: {t.accent_hover}; }}
    QPushButton#WorkspaceAction:disabled {{ background: transparent; }}
    QComboBox {{ background: {control}; border: 1px solid transparent;
        border-radius: 8px; padding: 10px; min-width: 75px; }}
    QComboBox#AgentPermissions {{ padding: 4px 8px; font-size: 12px; min-width: 0px; }}
    QComboBox#AgentPermissions[permissionMode="full"] {{
        background: {permission_bg}; color: {permission_ink}; }}
    QDialog#FullAccessConfirmation QLabel[role="heading"] {{
        font-family: "{family}"; font-size: 24px; }}
    QLabel#FullAccessScope {{ background: {t.surface}; color: {t.secondary};
        border-radius: 8px; padding: 10px 12px; font-size: 12px; }}
    QPushButton#ConfirmFullAccess {{ background: {permission_bg}; color: {permission_ink};
        border: 1px solid {t.border}; border-radius: 12px; padding: 0 16px; }}
    QPushButton#ConfirmFullAccess:hover {{ border-color: {permission_ink}; }}
    QComboBox::drop-down {{ border: none; width: 30px; background: transparent; }}
    QComboBox:focus {{ border-color: {ring}; }}
    QComboBox::down-arrow {{ image: none; border: none; width: 0px; height: 0px; }}
    QComboBox QAbstractItemView {{ background: {overlay}; color: {t.text};
        border: none; border-radius: 8px; padding: 6px;
        selection-background-color: {t.accent_bg}; selection-color: {t.accent_text};
        outline: none; }}
    QFrame#ChoicePopup {{ background: transparent; border: none;
        border-radius: 16px; padding: 0; }}
    QListView#ChoiceList, QListView#ChoiceList:focus {{ background: transparent;
        border: none; outline: none; }}
    QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 5px 12px;
        border-radius: 8px; }}
    QCheckBox {{ spacing: 9px; padding: 4px 0; }}
    QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid {t.muted};
        border-radius: 8px; background: {t.surface}; }}
    QCheckBox::indicator:checked {{ image: url("{checkbox}"); border: none;
        background: transparent; }}
    QRadioButton {{ spacing: 9px; padding: 4px 0; }}
    QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {t.muted};
        border-radius: 8px; background: {t.surface}; }}
    QRadioButton::indicator:checked {{ width: 6px; height: 6px; border: 5px solid {t.accent};
        border-radius: 8px; background: #FFFFFF; }}
    QRadioButton::indicator:focus {{ border-color: {ring}; }}
    QRadioButton::indicator:checked:focus {{ border-color: {t.accent}; }}
    QRadioButton:disabled {{ color: {t.muted}; }}
    QProgressBar {{ border: none; border-radius: 3px; background: {t.surface};
        max-height: 6px; min-height: 6px; }}
    QProgressBar::chunk {{ background: {t.accent}; border-radius: 3px; }}
    QTabWidget::pane {{ border: none; }}
    QTabBar::tab {{ background: {t.surface}; padding: 10px 18px; }}
    QTabBar::tab:selected {{ background: {t.accent_bg}; color: {t.accent_text}; }}
    QListWidget[accountList="true"] {{ background: {t.surface};
        border: 1px solid {t.border}; border-radius: 8px; padding: 6px; }}
    QListWidget[accountList="true"]::item {{ padding: 7px; border-radius: 8px; }}
    QListWidget[accountList="true"]::item:selected {{
        background: {t.accent_bg}; color: {t.accent_text}; }}
    QWidget#Chat, QWidget#Thread {{ background: transparent; border: none; }}
    QFrame#Rail {{ background: {"transparent" if white else t.rail}; border: none; }}
    QFrame#Topbar {{ background: {t.header}; }}
    QFrame#ChannelHeader {{ background: {t.bg}; }}
    QLabel {{ background: transparent; border: none; }}
    QLabel[role='muted'] {{ color: {t.muted}; font-size: 12px; }}
    QLabel[update='older'] {{ color: {t.secondary}; }}
    QLabel#MessageTimestamp {{ color: {t.secondary}; font-size: 12px; }}
    QLabel#ShortcutFooter {{ color: {t.secondary}; font-size: 12px; }}
    QLabel[role='section'] {{ color: {t.muted}; font-size: 12px; font-weight: 500; }}
    QLabel[role='title'] {{ font-family: "{family}"; font-size: 18px; font-weight: 700; }}
    QLabel[role='display'] {{ font-family: "{family}"; font-size: 30px; font-weight: 700; }}
    QLabel[role='heading'] {{ font-family: "{family}"; font-size: 24px; font-weight: 700; }}
    QLabel[role='badge'] {{ color: {t.secondary}; font-size: 12px; font-weight: 500; }}
    QLabel[role='error'] {{ color: {"#B4232F" if white else "#FF8A92"}; font-size: 12px; }}
    QFrame#Composer {{ background: {composer}; border: 1px solid {t.border}; border-radius: 12px; }}
    QFrame#Composer[focused='true'] {{ border: 1px solid {ring}; }}
    QFrame#Composer QComboBox#AgentPermissions, QFrame#Composer QPushButton#AskAgent {{
        color: {t.muted}; font-weight: 500; }}
    QFrame#Composer QComboBox#AgentPermissions:hover,
    QFrame#Composer QPushButton#AskAgent:hover {{ color: {t.text}; }}
    QFrame#Composer QComboBox#AgentPermissions[permissionMode="full"] {{
        color: {permission_ink}; }}
    QScrollArea#AttachmentScroll, QWidget#AttachmentRow {{ background: transparent; }}
    QFrame#AttachmentImageCard {{ background: {t.surface if white else "#161616"};
        border: 1px solid {t.border}; border-radius: 16px; }}
    QLabel#AttachmentImagePreview {{ background: transparent; border: none; }}
    QFrame#AttachmentTextCard {{ background: {t.bg if white else t.hover};
        border: 1px solid {t.border}; border-radius: 12px; }}
    QLabel#AttachmentTile {{ background: {t.text if white else "#161616"};
        border: none; border-radius: 12px; }}
    QLabel#AttachmentTitle {{ color: {t.text}; background: transparent; font-size: 15px;
        font-weight: 600; }}
    QLabel#AttachmentKind {{ color: {t.muted}; background: transparent; font-size: 13px; }}
    QPushButton#AttachmentReveal {{ color: {t.muted}; background: transparent; border: none;
        padding: 0; min-height: 0; font-size: 13px; text-decoration: underline; }}
    QPushButton#AttachmentReveal:hover {{ color: {t.text}; }}
    QPushButton#AttachmentRemove {{ border: none; background: transparent; padding: 0;
        min-width: 24px; max-width: 24px; min-height: 24px; max-height: 24px;
        qproperty-rest: rgba(0, 0, 0, 140); qproperty-fill: rgba(0, 0, 0, 200);
        qproperty-mark: #FFFFFF; }}
    QFrame#AttachmentTextCard QPushButton#AttachmentRemove {{ qproperty-rest: transparent;
        qproperty-fill: {t.hover if white else t.border}; qproperty-mark: {t.muted}; }}
    QFrame#EditBanner {{ background: transparent; border: none; }}
    QFrame#EditBanner QLabel#EditTitle {{ color: {t.text}; font-size: 12px; font-weight: 600; }}
    QFrame#EditBanner QLabel#EditHint {{ color: {t.muted}; font-size: 12px; font-weight: 500; }}
    QFrame#EditBanner QPushButton#EditCancel {{ color: {t.muted}; background: transparent;
        border: none; border-radius: 8px; padding: 0 6px; min-height: 0; font-size: 12px;
        font-weight: 500; }}
    QFrame#EditBanner QPushButton#EditCancel:hover {{ color: {t.text}; background: {t.hover}; }}
    QLabel#ComposerCue {{ color: {t.muted}; font-size: 12px; font-weight: 500; padding-left: 8px; }}
    QWidget#WorkspaceTools QPushButton {{ padding: 5px 9px; font-size: 12px; min-height: 22px; }}
    QLabel#SpaceSymbol {{ color: {t.link}; font-size: 20px; }}
    QFrame#Quiet {{ background: transparent; border-top: 1px solid {t.border}; }}
    QFrame#AudioCallStage {{ background: {t.surface}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QFrame#AudioParticipant {{ background: {t.bg}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QFrame#AudioParticipant[speaking="true"] {{ border: 1px solid {t.accent}; }}
    QFrame#TeamSection {{ background: transparent; border: none;
        border-radius: 12px; }}
    QSlider::groove:horizontal {{ height: 6px; background: {t.border}; border-radius: 3px; }}
    QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 3px; }}
    QSlider::handle:horizontal {{ background: {t.bg}; border: 2px solid {t.accent}; width: 16px;
        margin: -6px 0; border-radius: 8px; }}
    QSlider::handle:horizontal:hover {{ background: {t.accent_bg}; }}
    QSlider::handle:horizontal:focus {{ border: 3px solid {ring}; }}
    QSlider::handle:horizontal:disabled {{ border-color: {t.muted}; }}
    QFrame#BudStyleCard {{ background: {t.surface}; border: none; border-radius: 12px; }}
    QLabel#BudStyleValue {{ color: {t.text}; background: {t.hover};
        border-radius: 8px; padding: 3px 8px; font-weight: 600; }}
    QLabel#BudVoicePreview {{ color: {t.text}; background: {t.accent_bg};
        border-left: 3px solid {t.accent}; border-radius: 8px; padding: 8px 12px; }}
    QSlider#BudStyleSlider::groove:horizontal {{ background: {t.border}; height: 8px;
        border-radius: 4px; }}
    QSlider#BudStyleSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 4px; }}
    QSlider#BudStyleSlider::handle:horizontal {{ background: {t.accent}; width: 19px;
        border: 3px solid {t.bg}; margin: -8px 0; border-radius: 12px; }}
    QSlider#BudStyleSlider::handle:horizontal:hover {{ background: {t.accent_hover}; }}
    QSlider#BudStyleSlider::handle:horizontal:focus {{ border-color: {t.text}; }}
    QSlider#BudStyleSlider::handle:horizontal:disabled {{ background: {t.muted}; }}
    QFrame#CallBar {{ background: transparent; border: none;
        border-radius: 12px; }}
    QFrame#PermissionRow {{ background: {t.surface}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QFrame#PermissionRow[asking="true"] {{ border: 1px solid {ring}; }}
    QFrame#PermissionRow[dimmed="true"] QLabel {{ color: {t.muted}; }}
    QFrame#PermissionRow QLabel {{ background: transparent; }}
    QFrame#TourCard {{ background: {tour_card};
        border: 1px solid {t.border}; border-radius: 16px; }}
    QFrame#TourCard QLabel {{ background: transparent; }}
    QFrame#TourCard QLabel#TourHeading {{
        font-family: "{family}"; font-size: 20px; font-weight: 700; }}
    QFrame#TourCard QLabel[role='muted'] {{ font-size: 13px; }}
    QPushButton#TourSkip, QPushButton#TourBack {{ border: none; background: transparent;
        color: {t.muted}; padding: 4px 8px; font-size: 13px; }}
    QPushButton#TourSkip:hover, QPushButton#TourBack:hover {{ color: {t.text}; }}
    QPushButton#TourBack:disabled {{ color: transparent; }}
    QPushButton#TourNext {{ background: {t.accent}; color: {t.primary_text}; border: none;
        border-radius: 8px; padding: 8px 18px; font-weight: 600; }}
    QPushButton#TourNext:hover {{ background: {t.accent_text}; }}
    QWidget#BrowserPanel {{ background: {t.bg}; border-left: 1px solid {t.border}; }}
    QFrame#BrowserToolbar {{ background: transparent; border-bottom: 1px solid {t.border}; }}
    QFrame#BrowserBanner, QFrame#BrowserApproval, QFrame#BrowserNotice {{
        background: {t.accent_bg}; border-bottom: 1px solid {t.border}; }}
    QWidget#BrowserWelcome {{ background: transparent; }}
    QFrame#UsagePopover {{ background: {overlay}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QFrame#UsagePopover QLabel {{ background: transparent; }}
    QLabel#UsageValue {{ font-weight: 600; }}
    QProgressBar#WorkspaceUsageBar {{ background: {t.border}; border: none; border-radius: 2px; }}
    QProgressBar#WorkspaceUsageBar::chunk {{ background: {t.accent}; border-radius: 2px; }}
    QWidget#Segments {{ background: transparent; border: none;
        border-radius: 8px; }}
    QPushButton {{ background: transparent; border: 1px solid transparent;
        border-radius: 8px; padding: 8px 12px; text-align: left; font-weight: 500; }}
    QPushButton:hover {{ background: {t.hover}; }}
    QPushButton:pressed {{ background: {t.border}; }}
    QPushButton:focus, QLineEdit:focus, QPlainTextEdit:focus, QListView:focus {{
        border: 1px solid {ring}; }}
    QPushButton:checked {{ background: {t.accent_bg}; color: {t.accent_text}; }}
    QPushButton:disabled {{ color: {t.muted}; }}
    QPushButton[role='primary'] {{ background: {t.accent}; color: {t.primary_text};
        padding: 9px 18px; border-radius: 8px; font-weight: 600; text-align: center; }}
    QPushButton[role='primary']:hover {{ background: {t.accent_hover}; }}
    QPushButton[role='primary']:pressed {{ background: {t.accent_pressed}; }}
    QPushButton[role='primary']:disabled {{ background: {t.hover}; color: {t.muted}; }}
    QPushButton[onboardingAction='true'][role='primary'] {{ border-radius: 8px; }}
    QPushButton[onboardingAction='true']:focus:enabled {{ border-color: {t.text}; }}
    QPushButton[onboardingAction='true'][role='outline']:pressed:enabled {{
        background: {t.hover}; }}
    QPushButton[role='outline'] {{ border: 1px solid {t.border}; background: {t.bg}; }}
    QPushButton[role='outline']:hover {{ background: {t.surface}; border-color: {t.muted}; }}
    QPushButton[role='icon'] {{ padding: 0px; text-align: center; }}
    QPushButton[role='workspace'] {{ border-radius: 8px; font-size: 18px;
        font-weight: 600; text-align: center; padding: 0px; }}
    QPushButton[role='workspace']:checked {{ background: {t.text if white else t.accent_bg};
        color: {t.bg if white else t.accent_text}; }}
    QPushButton[role='tab'] {{ padding: 9px 12px; border-radius: 0px; font-size: 12px;
        color: {t.secondary}; }}
    QWidget#Segments QPushButton[role='tab'] {{ min-height: 18px; }}
    QPushButton#MoreChatTools {{ border-radius: 8px; text-align: center; }}
    QPushButton[role='tab']:checked {{ background: transparent; color: {t.accent_text};
        border: none; border-bottom: 2px solid {t.accent}; font-weight: 600; }}
    QPushButton#Pinned {{ background: {t.accent_bg}; color: {t.secondary};
        border: 1px solid {t.border}; border-radius: 8px; padding: 12px 17px; font-size: 12px; }}
    QLineEdit#Search {{ background: {t.surface}; color: {t.muted}; border: 1px solid {t.border};
        border-radius: 8px; padding: 8px 16px; font-size: 12px; }}
    QListWidget#ConversationRecipients {{ background: transparent; border: none;
        outline: none; padding: 0; }}
    QListWidget#ConversationRecipients::item {{ padding: 4px 10px; border: none;
        border-radius: 8px; color: {t.text}; }}
    QListWidget#ConversationRecipients::item:selected {{ background: {t.accent_bg};
        color: {t.accent_text}; }}
    QListWidget#ConversationRecipients::item:hover {{ background: {t.hover}; }}
    QListWidget#ConversationRecipients::item:disabled {{ color: {t.muted};
        font-size: 12px; background: transparent; }}
    QListWidget#MentionPicker {{ background: {t.surface if white else overlay};
        border: 1px solid {t.border};
        border-radius: 12px; outline: none; padding: 4px; }}
    QListWidget#MentionPicker::item {{ padding: 4px 8px; border-radius: 8px; }}
    QListWidget#MentionPicker::item:selected {{ background: {t.accent_bg}; color: {t.text}; }}
    QListWidget#MentionPicker::item:hover {{ background: {t.hover}; }}
    QListWidget#MentionPicker::item:disabled {{ color: {t.muted}; font-size: 12px; }}
    QListWidget#Navigation {{ border: none; background: transparent; outline: none; }}
    QListWidget#Navigation::item {{ height: 30px; border-radius: 4px; padding-left: 10px; }}
    QListWidget#Navigation::item:selected {{ background: {selected}; color: {t.accent_text};
        border-left: 2px solid {t.accent}; }}
    QListWidget#Navigation::item:hover {{ background: {t.hover}; }}
    QListView#Messages {{ border: 1px solid transparent; background: transparent; outline: none; }}
    QListWidget#Switcher {{ background: transparent; border: none; }}
    QListWidget#Switcher::item {{ padding: 14px; border-radius: 8px; }}
    QListWidget#Switcher::item:selected {{ background: {t.accent_bg}; color: {t.accent_text}; }}
    QPlainTextEdit, QTextEdit#BuildResponse, QTextEdit#ComposerEditor {{ background: {t.surface};
        border: 1px solid {t.border}; border-radius: 8px;
        padding: 8px; selection-background-color: {t.accent_bg}; {placeholder} }}
    QTextEdit#ComposerEditor, QTextEdit#ComposerEditor:focus {{
        background: transparent; border: 1px solid transparent; }}
    QPlainTextEdit#BuildRequest {{ border: 1px solid {t.border};
        background: {t.surface}; border-radius: 8px; padding: 12px; }}
    QPlainTextEdit#BuildRequest:focus {{ border-color: {ring}; }}
    QPlainTextEdit#ProfileBio {{ background: {t.surface}; border: 1px solid {t.border};
        border-radius: 8px; padding: 12px; color: {t.text}; }}
    QPlainTextEdit#ProfileBio:focus {{ border-color: {ring}; }}
    QLineEdit {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px;
        padding: 10px; selection-background-color: {t.accent_bg}; {placeholder} }}
    QScrollArea {{ border: none; background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 7px; margin: 6px 1px; }}
    QScrollBar::handle:vertical {{ background: {t.border}; min-height: 32px; border-radius: 3px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QScrollBar:horizontal {{ background: transparent; height: 7px; margin: 1px 6px; }}
    QScrollBar::handle:horizontal {{ background: {t.border}; min-width: 32px; border-radius: 3px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
    QListWidget#ChatResults {{ background: {t.bg}; border: 1px solid {t.border};
        border-radius: 12px; padding: 10px; outline: none; }}
    QListWidget#ChatResults::item {{ padding: 14px 12px; border: none;
        border-radius: 8px; color: {t.text}; }}
    QListWidget#ChatResults::item:hover {{ background: {t.hover}; }}
    QListWidget#ChatResults::item:selected {{ background: {t.accent_bg}; color: {t.text}; }}
    QListWidget#EmojiGrid {{ background: {t.bg}; border: none; border-radius: 8px;
        outline: none; font-size: 20px; }}
    QListWidget#EmojiGrid::item {{ padding: 0; margin: 2px; border-radius: 8px; }}
    QListWidget#EmojiGrid::item:hover {{ background: {t.hover}; }}
    QListWidget#EmojiGrid::item:selected {{ background: {t.accent_bg}; }}
    QFrame#ReactionBar {{ background: {t.bg}; border: 1px solid {t.border};
        border-radius: 8px; }}
    QFrame#ReactionBar QPushButton {{ border: none; border-radius: 8px;
        background: transparent; padding: 0; margin: 0;
        text-align: center; font-size: 16px; }}
    QFrame#ReactionBar QPushButton:checked {{ background: {t.accent_bg}; }}
    QFrame#ReactionBar QPushButton:hover {{ background: {t.hover}; }}
    QMenu {{ background: {overlay}; border: none; padding: 8px; border-radius: 16px; }}
    QMenu#AppMenu {{ background: transparent; border: none; padding: 24px 28px 32px 28px; }}
    QMenu::item {{ padding: 10px 24px 10px 12px; border-radius: 8px; }}
    QMenu::separator {{ height: 1px; background: {t.border}; margin: 6px 8px; }}
    QMenu::item:disabled {{ color: {t.muted}; }}
    QMenu::item:selected {{ background: {t.accent_bg}; }}
    QMenu::item:selected:enabled {{ color: {t.accent_text}; }}
    QToolButton:focus {{ border: 1px solid {ring}; border-radius: 8px; }}
    QToolButton:disabled, QComboBox:disabled {{ color: {t.muted}; }}
    QComboBox:hover:enabled {{ background: {t.hover}; border-color: transparent; }}
    QLineEdit:hover:enabled {{ border-color: {t.muted}; }}
    QComboBox:focus, QLineEdit:focus {{ border-color: {ring}; }}
    QCheckBox:disabled {{ color: {t.muted}; }}
    QCheckBox::indicator:disabled {{ border-color: {t.border}; background: {t.hover}; }}
    QCheckBox::indicator:focus {{ border-color: {ring}; }}
    QDialogButtonBox QPushButton {{ text-align: center; min-width: 72px; }}
    QMessageBox {{ min-width: 420px; }}
    QMessageBox QPushButton {{ min-width: 96px; text-align: center; }}
    QDialogButtonBox QPushButton:default {{ background: {t.accent}; color: {t.primary_text}; }}
    QFrame#CallToolbar {{ background: {t.surface}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QToolButton#CallControl {{ background: transparent; color: {t.text};
        border: 1px solid transparent; border-radius: 8px; padding: 6px 10px;
        font-size: 12px; }}
    QToolButton#CallControl:hover, QToolButton#CallControl:checked {{ background: {t.hover}; }}
    QToolButton#CallControl:focus {{ border-color: {ring}; }}
    QToolButton#CallControl:disabled {{ color: {t.muted}; }}
    QToolButton#CallControl[danger='true'] {{ color: {"#B4232F" if white else "#FF8A92"}; }}
    QScrollArea#BudProfile, QWidget#BudProfileBody,
    QScrollArea#BudWork, QWidget#BudWorkBody {{ background: transparent; border: none; }}
    QScrollArea#AgentStream, QWidget#AgentStreamContent,
    QFrame#AgentMessage {{ background: transparent; border: none; }}
    QLabel#AgentWorkNotes {{ color: {t.secondary}; padding: 3px 0 8px 0;
        background: transparent; }}
    QFrame#AgentTool {{ background: transparent; border: 1px solid {t.border};
        border-radius: 12px; }}
    QFrame#AgentTool[state="running"] {{ border-color: {t.accent}; }}
    QFrame#AgentTool[state="failed"] {{ border-color: {"#D6455D" if white else "#FF8A92"}; }}
    QPushButton#AgentDisclosure {{ background: transparent; border: none;
        color: {t.muted}; text-align: left; padding: 0; font-size: 12px; }}
    QPushButton#AgentDisclosure:hover {{ color: {t.text}; }}
    QPushButton#AgentDisclosure:focus {{ border: 1px solid {ring}; border-radius: 8px; }}
    QFrame#AgentCard {{ background: transparent; border: none; }}
    QFrame#AgentCardPanel {{ background: {t.surface}; border: 1px solid {t.border};
        border-radius: 12px; }}
    QFrame#AgentCardPanel QLabel {{ background: transparent; }}
    QLabel#AgentCardCode {{ background: {t.canvas}; border: 1px solid {t.border};
        border-radius: 8px; padding: 8px 10px; font-size: 12px; }}
    QPushButton[chip="true"]:checked {{ border: 1px solid {t.accent}; color: {t.link}; }}
    QPlainTextEdit#AgentCommandOutput {{ background: #14161B; color: #D7DAE0; border: none;
        border-radius: 8px; padding: 8px 10px; font-size: 12px;
        font-family: "SF Mono", Menlo, Consolas, Monaco, "Courier New", monospace; }}
    QAbstractButton {{ outline: none; }}
    QToolTip {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border};
        border-radius: 8px; padding: 5px 9px; font-size: 12px; }}
    QListWidget#DotList {{ border: none; border-radius: 12px;
        background: {t.surface}; padding: 5px; }}
    QListWidget#DotList::item {{ padding: 8px 10px; border: none; border-radius: 8px; }}
    QListWidget#DotList::item:selected {{ background: {t.accent_bg}; color: {t.accent_text}; }}
    {google_card_styles(t)}
    """ + ("" if reduced_transparency else aura_styles(t))


class RoundedTooltips(QObject):
    """Tooltips are drawn as small rounded cards, without the square window frame behind them."""

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Type.Polish and obj.metaObject().className() == "QTipLabel":
            obj.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            obj.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
            obj.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
        return False
