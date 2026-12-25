"""Workroom semantic palette: neutral surfaces, blue action and quiet state hierarchy."""

import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFontDatabase, QPalette

from aedrova.desktop import openai_look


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
    link: str = "#AE3100"


LIGHT = Theme(
    "light",
    "#FFFFFF",  # canvas: the design is white all the way through
    "#FFFFFF",  # bg
    "#FFFFFF",  # rail
    "#FFFFFF",  # sidebar
    "#F1F1F1",  # surface: selected rows, the mode switch, quiet fills
    "#F1F1F1",  # hover
    "#E0E0E0",  # border: one hairline
    "#000000",  # text
    "#3D3D3D",  # secondary
    "#6B6B6B",  # muted: the design's #8F8F8F is 3.2:1 on white, this is 4.6:1
    "#E03202",  # accent: orange, deep enough for white text
    "#FFEDE5",
    "#AE3100",
    "#FFFFFF",
    ("#E2725B", "#10A37F", "#D6336C", "#6C5CE7"),
    "#FFFFFF",
    "#FFFFFF",
    "#FFFFFF",
    "#F1F1F1",
    "#C72C02",
    "#AD2602",
    "#CC2D02",  # link text: the fill orange is 4.0:1 on grey rows, this is 4.7:1
)
DARK = Theme(
    "dark",
    "#22211E",  # canvas: warm putty
    "#191815",  # bg: warm paper
    "#22211E",  # rail
    "#1F1E1B",  # sidebar: the stage, a step below the canvas
    "#2A2926",  # surface: inset
    "#302F2B",  # hover
    "#3B3A35",  # border
    "#F4F3EE",  # text
    "#CFCEC8",  # secondary
    "#A09F97",  # muted
    "#E03202",  # accent: the same orange as light
    "#43220F",
    "#FFC49C",
    "#FFFFFF",
    ("#C45A45", "#0E8A6B", "#B82A5B", "#5B4BD1"),
    "#26251F",
    "#26251F",
    "#26251F",
    "#2A2926",
    "#C72C02",
    "#AD2602",
    "#FFB585",  # link text on dark: the fill orange is too faint for small words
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


def selection(theme):
    """(background, text) for selected text: the Mac's own highlight colour where there is one."""
    native = mac_highlight(QColor(theme.bg).lightness() < 128)
    return (native, theme.text) if native else (theme.accent_bg, theme.accent_text)


def mac_highlight(dark):
    """The highlight colour chosen in System Settings, or "" off a Mac.

    It is read again for each theme change, so a new choice shows after a restart at latest.
    """
    if sys.platform != "darwin":
        return ""
    try:
        return _mac_highlight(dark)
    except Exception:  # the colour is a nicety: never let it stop the app drawing
        return ""


@lru_cache
def _mac_highlight(dark):
    from AppKit import NSAppearance, NSColor, NSColorSpace

    found = []

    def read():
        colour = NSColor.selectedTextBackgroundColor().colorUsingColorSpace_(
            NSColorSpace.sRGBColorSpace()
        )
        parts = colour.redComponent(), colour.greenComponent(), colour.blueComponent()
        found.append(QColor.fromRgbF(*parts).name())

    name = "NSAppearanceNameDarkAqua" if dark else "NSAppearanceNameAqua"
    NSAppearance.appearanceNamed_(name).performAsCurrentDrawingAppearance_(read)
    return found[0]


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
        (QPalette.ColorRole.Highlight, selection(theme)[0]),
        (QPalette.ColorRole.HighlightedText, selection(theme)[1]),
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


def stylesheet(t: Theme, *, reduced_transparency=False):

    family = title_font_family()
    checkbox = (Path(__file__).parent / "assets/checkbox-checked.svg").as_posix()
    white = t.name == "light"
    permission_ink, permission_bg = permission_warning(t)
    capsule = t.bg
    if reduced_transparency:
        capsule = t.surface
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
    # Sign-in: the brand orange, the same as every other main button.
    field = "#FFFFFF" if white else "#242424"
    submit = t.accent
    submit_hover = t.accent_hover
    submit_pressed = t.accent_pressed
    submit_edge = t.accent
    submit_ink = t.primary_text
    # Apple allows its button in white with an outline, or black; Google sits beside it to match.
    provider = "#FFFFFF" if white else "#000000"
    provider_ink = "#000000" if white else "#FFFFFF"
    provider_edge = "#DADDE3" if white else "#3A3A3A"
    provider_hover = "#F4F5F7" if white else "#161616"
    return (
        f"""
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
    QPushButton#BudConnectAction {{ border-radius: 12px; padding: 5px 12px; font-weight: 600; }}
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
    QFrame#ChannelHeader {{ border: none; }}
    QWidget#SettingsSidebar QPushButton {{ color: {t.secondary}; font-size: 13px;
        border-radius: 8px; text-align: left; }}
    QWidget#SettingsSidebar QPushButton:checked {{ color: {t.text}; background: {t.hover}; }}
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
    QPushButton#LoginSubmit:focus:enabled {{ border-color: {ring}; }}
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
    QFrame#InsetGroup {{ background: {t.surface}; border: 1px solid {t.surface};
        border-radius: 12px; }}
    QFrame#InsetSeparator {{ background: {t.border}; border: none; margin-left: 46px; }}
    QPushButton#InsetRow {{ background: transparent; border: none; border-radius: 12px;
        padding: 0; text-align: left; }}
    QPushButton#InsetRow:hover {{ background: {t.hover}; }}
    QPushButton#InsetRow QLabel#InsetTitle {{ font-size: 14px; font-weight: 500; }}
    QPushButton#InsetRow[primary="true"] {{ background: {t.accent_bg};
        border: 1px solid {t.accent if t.name == "dark" else t.accent_bg}; }}
    QPushButton#InsetRow[primary="true"]:hover {{ background: {t.accent_bg}; }}
    QPushButton#InsetRow[primary="true"] QLabel#InsetTitle {{
        color: {t.link if t.name == "dark" else t.accent_text}; font-weight: 600; }}
    QPushButton#InsetRow QLabel {{ background: transparent; }}
    QPushButton#SidebarRow {{ padding: 7px 10px; border-radius: 8px; font-weight: 500;
        text-align: left; color: {t.secondary}; font-size: 14px; min-height: 20px; }}
    QPushButton#SidebarRow:hover {{ background: {t.hover}; }}
    QLabel[role='section'] {{ color: {t.secondary}; font-size: 12px; font-weight: 600; }}
    QLabel[role='muted'] {{ font-size: 13px; }}
    QPushButton#HeaderGhost {{ background: transparent; border: none; color: {t.secondary};
        padding: 6px 10px; border-radius: 8px; font-weight: 500; }}
    QPushButton#HeaderGhost:hover {{ background: {t.hover}; color: {t.text}; }}
    QDialog#BuildsWindow QListWidget[accountList="true"] {{ background: transparent;
        border: none; border-top: 1px solid {t.border}; border-radius: 0; padding: 0; }}
    QDialog#BuildsWindow QListWidget[accountList="true"]::item {{ padding: 10px 4px;
        border-radius: 0; border-bottom: 1px solid {t.border}; }}
    QDialog#BuildsWindow QListWidget[accountList="true"]::item:selected {{
        background: {t.hover}; color: {t.text}; }}
    QDialog#BuildsWindow QPlainTextEdit {{ background: transparent; border: none;
        border-top: 1px solid {t.border}; border-radius: 0; padding: 12px 4px; }}
    QFrame#RunCard {{ border: 1px solid {t.border}; border-radius: 8px; background: transparent; }}
    QPushButton#RunCardHead {{ background: transparent; border: none; border-radius: 8px;
        text-align: left; padding: 0; }}
    QPushButton#RunCardHead:hover {{ background: {t.hover}; }}
    QFrame#RunCard QLabel {{ font-size: 12px; background: transparent; }}
    QPushButton#RunCardHead QLabel {{ font-weight: 500; }}
    QFrame#RunCardBody {{ border: none; border-top: 1px solid {t.border};
        background: transparent; }}
    QPushButton#AgentRunRow {{ background: transparent; border: none; border-radius: 8px;
        text-align: left; padding: 0; }}
    QPushButton#AgentRunRow:hover {{ background: {t.hover}; }}
    QPushButton#AgentRunRow:focus {{ border: 1px solid {t.accent}; }}
    QPushButton#WorkspaceAction {{ padding: 0; border: none; border-radius: 12px;
        background: transparent; }}
    QPushButton#WorkspaceAction:hover {{ background: {t.hover}; }}
    QPushButton#WorkspaceAction:focus {{ border: 1px solid {ring}; }}
    QPushButton#WorkspaceAction[role="primary"] {{ background: {t.accent}; }}
    QPushButton#WorkspaceAction[role="primary"]:hover {{ background: {t.accent_hover}; }}
    QPushButton#WorkspaceAction:disabled {{ background: transparent; }}
    QComboBox {{ background: {control}; border: 1px solid transparent;
        border-radius: 8px; padding: 10px; min-width: 75px; }}
    QComboBox#AgentPermissions {{ padding: 4px 8px; font-size: 13px; min-width: 0px; }}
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
        selection-background-color: {selection(t)[0]}; selection-color: {selection(t)[1]};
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
    QProgressBar#WorkspaceUsageRing {{ background: transparent; border: none;
        min-width: 16px; max-width: 16px; min-height: 16px; max-height: 16px; }}
    QTabWidget::pane {{ border: none; }}
    QTabBar::tab {{ background: transparent; padding: 8px 14px; border-radius: 8px; }}
    QTabBar::tab:selected {{ background: {t.hover}; color: {t.text}; }}
    QListWidget[accountList="true"] {{ background: {t.surface};
        border: 1px solid {t.border}; border-radius: 8px; padding: 6px; }}
    QListWidget[accountList="true"]::item {{ padding: 7px; border-radius: 8px; }}
    QListWidget[accountList="true"]::item:selected {{
        background: {t.accent_bg}; color: {t.accent_text}; }}
    QWidget#Chat, QWidget#Thread {{ background: transparent; border: none; }}
    QFrame#Rail {{ background: transparent; border: none; }}
    QFrame#Topbar {{ background: {t.header}; }}
    QFrame#ChannelHeader {{ background: {t.bg}; }}
    QLabel {{ background: transparent; border: none; }}
    QLabel#OutgoingMessage {{ background: {t.hover}; color: {t.text}; padding: 8px 12px;
        border-radius: 16px; }}
    QLabel[role='muted'] {{ color: {t.muted}; font-size: 13px; }}
    QLabel[update='older'] {{ color: {t.secondary}; }}
    QLabel#MessageTimestamp {{ color: {t.secondary}; font-size: 13px; }}
    QLabel#ShortcutFooter {{ color: {t.secondary}; font-size: 12px; }}
    QLabel[role='section'] {{ color: {t.secondary}; font-size: 12px; font-weight: 600; }}
    QLabel[role='title'] {{ font-family: "{family}"; font-size: 16px; font-weight: 600; }}
    QLabel[role='display'] {{ font-family: "{family}"; font-size: 24px; font-weight: 600; }}
    QLabel[role='heading'] {{ font-family: "{family}"; font-size: 20px; font-weight: 600; }}
    QLabel[role='badge'] {{ color: {t.secondary}; font-size: 13px; font-weight: 500; }}
    QLabel[role='error'] {{ color: {"#B4232F" if white else "#FF8A92"}; font-size: 12px; }}
    QFrame#Composer {{ background: {composer}; border: 1px solid {t.border}; border-radius: 16px; }}
    QFrame#Composer[focused='true'] {{ border: 1px solid {t.muted}; }}
    QFrame#Composer QPushButton[role="primary"] {{
        border-radius: 16px; min-height: 0; min-width: 0; padding: 0; }}
    QWidget#Segments QPushButton#SidebarRow:checked {{ background: {t.border}; color: {t.text};
        font-weight: 600; }}
    QWidget#Segments {{ background: {t.bg}; border-left: 1px solid {t.border}; }}
    QFrame#Composer QComboBox#AgentPermissions, QFrame#Composer QPushButton#AskAgent {{
        color: {t.muted}; font-weight: 500; font-size: 13px; }}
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
    QLabel#ComposerCue {{ color: {t.muted}; font-size: 13px; font-weight: 500; padding-left: 8px; }}
    QWidget#WorkspaceTools QPushButton {{ padding: 5px 9px; font-size: 13px; min-height: 22px; }}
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
    QWidget#Segments {{ background: transparent; border: none;
        border-radius: 8px; }}
    QPushButton {{ background: transparent; border: 1px solid transparent;
        border-radius: 8px; padding: 8px 12px; text-align: left; font-weight: 500; }}
    QPushButton:hover {{ background: {t.hover}; }}
    QPushButton:pressed {{ background: {t.border}; }}
    QPushButton:focus, QLineEdit:focus, QPlainTextEdit:focus, QListView:focus {{
        border: 1px solid {ring}; }}
    QPushButton:checked {{ background: {t.hover}; color: {t.text}; }}
    QPushButton:disabled {{ color: {t.muted}; }}
    QPushButton[role='primary'] {{ background: {t.accent}; color: {t.primary_text};
        padding: 8px 16px; border-radius: 12px; font-weight: 600; text-align: center; }}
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
    QPushButton[role='tab'] {{ padding: 6px 12px; border-radius: 8px; font-size: 12px;
        color: {t.secondary}; }}
    QWidget#Segments QPushButton[role='tab'] {{ min-height: 18px; }}
    QPushButton#MoreChatTools {{ border-radius: 8px; text-align: center; }}
    QPushButton[role='tab']:checked {{ background: {t.hover}; color: {t.text};
        border: none; font-weight: 600; }}
    QPushButton#Pinned {{ background: transparent; color: {t.secondary};
        border: none; border-left: 2px solid {t.border}; border-radius: 0;
        padding: 5px 10px; font-size: 12px; }}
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
    QFrame#Sidebar QLabel[role='section'] {{ color: {t.secondary}; font-size: 13px;
        font-weight: 600; }}
    QFrame#Sidebar QPushButton[role='icon'] {{ font-size: 18px; font-weight: 400;
        color: {t.secondary}; border-radius: 8px; }}
    QFrame#Sidebar QPushButton[role='icon']:hover {{ background: {t.hover}; color: {t.text}; }}
    QLabel#SidebarEmpty {{ color: {t.muted}; font-size: 13px; }}
    QListWidget#Navigation {{ border: none; background: transparent; outline: none; }}
    QListWidget#Navigation::item {{ height: 34px; border-radius: 8px; padding-left: 10px;
        font-size: 14px; color: {t.secondary}; }}
    QListWidget#Navigation::item:hover {{ background: {t.hover}; color: {t.text}; }}
    QListWidget#Navigation::item:selected {{ background: {t.border}; color: {t.text};
        font-weight: 600; }}
    QListView#Messages {{ border: 1px solid transparent; background: transparent; outline: none; }}
    QListWidget#Switcher {{ background: transparent; border: none; }}
    QListWidget#Switcher::item {{ padding: 14px; border-radius: 8px; }}
    QListWidget#Switcher::item:selected {{ background: {t.accent_bg}; color: {t.accent_text}; }}
    QPlainTextEdit, QTextEdit#BuildResponse, QTextEdit#ComposerEditor {{ background: {t.surface};
        border: 1px solid {t.border}; border-radius: 8px;
        padding: 8px; selection-background-color: {selection(t)[0]}; {placeholder} }}
    QTextEdit#ComposerEditor, QTextEdit#ComposerEditor:focus {{
        background: transparent; border: 1px solid transparent; }}
    QPlainTextEdit#BuildRequest {{ border: 1px solid {t.border};
        background: {t.surface}; border-radius: 8px; padding: 12px; }}
    QPlainTextEdit#BuildRequest:focus {{ border-color: {ring}; }}
    QPlainTextEdit#ProfileBio {{ background: {t.surface}; border: 1px solid {t.border};
        border-radius: 8px; padding: 12px; color: {t.text}; }}
    QPlainTextEdit#ProfileBio:focus {{ border-color: {ring}; }}
    QLineEdit {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px;
        padding: 10px; selection-background-color: {selection(t)[0]}; {placeholder} }}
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
    QToolTip {{ background: #0D0D0D; color: #FFFFFF; border: none;
        border-radius: 12px; padding: 7px 12px; font-size: 12px; font-weight: 500; }}
    QListWidget#DotList {{ border: none; border-radius: 12px;
        background: {t.surface}; padding: 5px; }}
    QListWidget#DotList::item {{ padding: 8px 10px; border: none; border-radius: 8px; }}
    QListWidget#DotList::item:selected {{ background: {t.accent_bg}; color: {t.accent_text}; }}
    """
        + ("" if reduced_transparency else aura_styles(t))
        + openai_look.styles(t)
    )


class RoundedTooltips(QObject):
    """Tooltips are drawn as small rounded cards, without the square window frame behind them."""

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Type.Polish and obj.metaObject().className() == "QTipLabel":
            obj.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            obj.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
            obj.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
        return False
