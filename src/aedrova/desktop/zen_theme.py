"""Shared appearance tokens for onboarding and its painted illustrations."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from aedrova.desktop.theme import DARK, LIGHT, stylesheet


def resolve_theme(mode, scheme=None):
    if scheme is None:
        scheme = QApplication.instance().styleHints().colorScheme()
    return DARK if mode == "dark" or (mode == "system" and scheme == Qt.ColorScheme.Dark) else LIGHT


def visual_theme(widget):
    while widget is not None:
        theme = getattr(widget, "theme", None)
        if theme is not None:
            return theme
        widget = widget.parentWidget()
    return LIGHT


def tone(theme, color):
    if theme.name == "light":
        return color
    value = color.upper()
    if value in {"WHITE", "#FFFFFF", "#F7FAFE"}:
        return theme.bg
    if value in {"#F5F5F7", "#F0F7FF", "#F2F8FF", "#F4F9FF", "#EFF6FF"}:
        return theme.surface
    if value in {"#EDF5FF", "#EAF3FF", "#E0EFFF", "#E2EFFF", "#DCEFFF", "#DFEFFF", "#CBE5FF"}:
        return theme.accent_bg
    if value == "#E8E4FB":
        return theme.surface
    if value in {"#283A52", "#1D1D1F"}:
        return theme.text
    if value in {"#176CCD", "#175FAD", "#1877DB", "#2367A7", "#1478E8", "#23558A"}:
        return theme.accent_text
    if value == "#4D7198":
        return theme.secondary
    if value in {"#4092E7", "#368BE8"}:
        return theme.accent
    if value in {
        "#DFE7F0",
        "#D8E9FB",
        "#B5D5FA",
        "#DEE7F0",
        "#DCE9F6",
        "#E2ECF6",
        "#DAE7F5",
        "#CAE1F8",
        "#D7E7F7",
        "#C6DEF6",
        "#E8E8EB",
        "#E2EBF5",
        "#C9DEF4",
    }:
        return theme.border
    return color


def onboarding_styles(theme):
    note_fill = "rgba(255,255,255,0.7)" if theme.name == "light" else theme.surface
    return (
        stylesheet(theme)
        + f"""
        QDialog {{background:{theme.bg};}}
        QDialog#EmbeddedProfile {{background:transparent;}}
        QScrollArea#ZenSettings {{background:transparent;border:0;}}
        QWidget#ZenSettingsBody {{background:{theme.bg};border:0;}}
        QPushButton {{border-radius:8px;padding:8px 16px;}}
        QPushButton#OnboardingBack {{background:transparent;border:0;color:{theme.muted};
            padding:8px 0;}}
        QPushButton#OnboardingBack:hover {{color:{theme.text};}}
        QFrame#FeatureRow {{background:{
            "rgba(255,255,255,0.80)" if theme.name == "light" else theme.surface
        };border:1px solid {theme.border};border-radius:12px;}}
        QFrame#FeatureRow[active="true"] {{border:1px solid #E58BC8;}}
        QLabel#StepBadge {{background:{theme.accent};color:{theme.primary_text};
            border-radius:12px;font-weight:600;font-size:12px;}}
        QFrame#StepNote {{background:{note_fill};
            border:1px solid {theme.border};border-radius:8px;}}
        QFrame#SlackDrop {{background:{
            "rgba(255,255,255,0.7)" if theme.name == "light" else theme.surface
        };
            border:1px dashed {theme.border};border-radius:12px;}}
        QListWidget {{background:transparent;border:1px solid {theme.border};
            border-radius:8px;padding:4px;}}
        QListWidget::item {{padding:4px 6px;}}
        QProgressBar {{background:{theme.border};border:0;border-radius:2px;}}
        QProgressBar::chunk {{background:{theme.accent};border-radius:2px;}}
        QFrame#PermissionRow {{background:{
            "rgba(255,255,255,0.88)" if theme.name == "light" else theme.surface
        };border:1px solid {theme.border};border-radius:12px;}}
        QFrame#PermissionRow[asking="true"] {{border:1px solid {theme.accent};}}
        QScrollArea#ZenSettings > QWidget > QWidget {{background:transparent;}}
        QPushButton#OnboardingContinue {{background:{theme.accent};color:{theme.primary_text};
            border-radius:8px;text-align:center;font-weight:600;padding:8px 18px;}}
        QPushButton#OnboardingContinue:focus {{border:2px solid rgba(255,255,255,0.75);}}
        QLabel#ZenHeading {{font-size:30px;font-weight:600;}}
        QLabel#ZenOpening {{color:{theme.text};font-size:56px;font-weight:600;}}
        QLabel#ZenOpeningText {{color:{theme.muted};font-size:18px;}}
        QLabel#ZenOpening[compact="true"] {{font-size:42px;}}
        QLabel[role='muted'] {{color:{theme.muted};font-size:13px;}}
        QPushButton#OnboardingContinue:hover {{background:{theme.accent_text};}}
        QPushButton#OnboardingContinue:disabled {{background:{theme.surface};color:{theme.muted};}}
        QLineEdit {{background:{theme.bg};border:1px solid {theme.border};border-radius:12px;
            padding:11px;}}
        QLineEdit:focus {{border-color:{theme.accent};}}
    """
    )
