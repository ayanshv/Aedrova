"""Offline brand marks for the Bud connector gallery."""

from html import escape
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Plain lettermarks share one ink: they name a tool without imitating its brand.
LETTERMARK = "#3F4654"
BROWSER_TOOLS = (
    "adobe_cc",
    "sketch",
    "loom",
    "linkedin",
    "hootsuite",
    "gusto",
    "jirav",
    "google_scholar",
    "pitchbook",
    "statista",
    "g2",
    "similarweb",
    "exploding_topics",
    "usertesting",
)
COLORS = {
    "buffer": "#231F20",
    "codex": "#000000",
    "claude_code": "#D97757",
    "github": "#181717",
    "supabase": "#3ECF8E",
    "figma": "#F24E1E",
    "notion": "#000000",
    "stripe": "#635BFF",
    "search": "#64748B",
    "vercel": "#000000",
    "linear": "#5E6AD2",
    **dict.fromkeys(BROWSER_TOOLS, LETTERMARK),
}
ASSETS = Path(__file__).parent / "assets" / "connectors"


def lettermark_svg(name):
    """The same plain lettermark the website uses, for a tool with no bundled mark."""
    letter = escape((str(name or "").strip()[:1] or "?").upper())
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<rect x="6" y="6" width="88" height="88" rx="22" fill="none" stroke="currentColor" '
        'stroke-width="6"/><text x="50" y="50" dy="0.35em" text-anchor="middle" '
        'font-family="system-ui, -apple-system, sans-serif" font-size="50" font-weight="600" '
        f'fill="currentColor">{letter}</text></svg>'
    ).encode()


def connector_pixmap(provider, size=36, inset=7, radius=8, *, name=None):
    """Keep brand marks readable on both themes without network requests.

    With ``name``, a provider the app has no mark for gets a plain lettermark instead of
    an empty pixmap."""
    color = COLORS.get(provider)
    svg = None
    if color is not None:
        try:
            svg = (ASSETS / f"{provider}.svg").read_bytes()
        except OSError:
            svg = None
    if svg is None:
        if not name:
            return QPixmap()
        color, svg = LETTERMARK, lettermark_svg(name)
    if b"currentColor" in svg:
        # Qt's SVG renderer ignores dy, so set the baseline that dy="0.35em" would give.
        svg = svg.replace(b'y="50" dy="0.35em"', b'y="67.5"')
        svg = svg.replace(b"currentColor", color.encode())
        # A lettermark draws its own frame, so it fills the tile.
        inset = max(1, round(inset / 3))
    else:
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
