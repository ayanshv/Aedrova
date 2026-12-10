"""Offline brand marks for the Bud connector gallery."""

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

COLORS = {
    "buffer": "#231F20",
    "codex": "#000000",
    "claude_code": "#D97757",
    "github": "#181717",
    "supabase": "#3ECF8E",
    "figma": "#F24E1E",
    "notion": "#000000",
    "stripe": "#635BFF",
    "instagram": "#E4405F",
    "tiktok": "#000000",
    "search": "#64748B",
    "vercel": "#000000",
}
ASSETS = Path(__file__).parent / "assets" / "connectors"


def connector_pixmap(provider, size=36, inset=7, radius=8):
    """Keep brand marks readable on both themes without network requests."""
    color = COLORS.get(provider)
    if color is None:
        return QPixmap()
    try:
        svg = (ASSETS / f"{provider}.svg").read_bytes()
    except OSError:
        return QPixmap()
    svg = svg.replace(b"<path ", f'<path fill="{color}" '.encode(), 1)
    renderer = QSvgRenderer(QByteArray(svg))
    if not renderer.isValid():
        return QPixmap()
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)
    renderer.render(painter, QRectF(inset, inset, size - 2 * inset, size - 2 * inset))
    painter.end()
    return pixmap
