"""Derive the slanted, lighter wordmark from the upright one.

Reads assets/aedrova-wordmark-upright.svg (the original, kept so this is repeatable), thins
every stroke by eroding the outline, leans the letters, and writes assets/aedrova-wordmark.svg
(or the path in argv[1]). The shape is computed, not typed, so weight and slant can be tuned.
"""

import math
import re
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QTransform

ASSETS = Path(__file__).resolve().parents[1] / "src" / "aedrova" / "desktop" / "assets"
SOURCE = ASSETS / "aedrova-wordmark-upright.svg"
TARGET = ASSETS / "aedrova-wordmark.svg"
THIN = 0.3  # outline erosion per side, in the source's units (stems are about 11 wide)
LEAN = 10  # degrees


def outline(source):
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    data = re.search(r' d="([^"]+)"', source).group(1)
    for contour in re.split(r"(?=M)", data):
        numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", contour)]
        points = list(zip(numbers[0::2], numbers[1::2], strict=False))
        if len(points) < 3:
            continue
        path.moveTo(QPointF(*points[0]))
        for x, y in points[1:]:
            path.lineTo(QPointF(x, y))
        path.closeSubpath()
    return path


def main(target):
    source = SOURCE.read_text()
    shape = outline(source)
    stroker = QPainterPathStroker()
    stroker.setWidth(THIN * 2)
    thinned = shape.subtracted(stroker.createStroke(shape))
    lean = QTransform()
    lean.shear(-math.tan(math.radians(LEAN)), 0)  # x grows with y, so the top leans right
    leaned = lean.map(thinned)
    box = leaned.boundingRect()
    pad = 1.0
    parts = []
    for polygon in leaned.toSubpathPolygons():
        points = [(p.x() - box.left() + pad, p.y() - box.top() + pad) for p in polygon]
        if len(points) >= 3:
            parts.append("M" + " ".join(f"{x:.2f},{y:.2f}" for x, y in points) + "Z")
    width, height = box.width() + 2 * pad, box.height() + 2 * pad
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.2f}" height="{height:.2f}" '
        f'viewBox="0 0 {width:.2f} {height:.2f}" fill="currentColor">\n'
        f'  <path fill-rule="evenodd" d="{" ".join(parts)}"/>\n</svg>\n'
    )
    Path(target).write_text(svg)
    print("wrote", target, f"{width:.1f}x{height:.1f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else TARGET)
