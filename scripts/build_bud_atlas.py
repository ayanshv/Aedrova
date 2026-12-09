"""Pack the six Bud illustrations from a transparent sheet into the 3x2 atlas the app reads.

Usage: python scripts/build_bud_atlas.py SHEET.png [OUT.png]

Each Bud is found as its own connected shape, scaled to the same size and set on the same
baseline in a 512 pixel tile, so the sheet's own layout does not matter.
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

TILE = 512
FIT_HEIGHT = 440
FIT_WIDTH = 440
BASELINE = 498
DEFAULT_OUT = Path(__file__).parents[1] / "src/aedrova/desktop/assets/buds/reference-atlas.png"


def find_buds(alpha):
    labels, count = ndimage.label(ndimage.binary_dilation(alpha > 8, iterations=6))
    sizes = ndimage.sum(alpha > 8, labels, range(1, count + 1))
    keep = [i + 1 for i in np.argsort(sizes)[::-1][:6]]
    boxes = []
    for label in keep:
        ys, xs = np.where((labels == label) & (alpha > 8))
        boxes.append((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    # Two rows of three, left to right.
    boxes.sort(key=lambda b: (b[1] + b[3]) / 2)
    rows = [sorted(boxes[:3]), sorted(boxes[3:])]
    return [box for row in rows for box in sorted(row, key=lambda b: b[0])]


def main(sheet, out=DEFAULT_OUT):
    image = Image.open(sheet).convert("RGBA")
    alpha = np.asarray(image)[..., 3]
    atlas = Image.new("RGBA", (TILE * 3, TILE * 2), (0, 0, 0, 0))
    for index, box in enumerate(find_buds(alpha)):
        bud = image.crop(box)
        scale = min(FIT_HEIGHT / bud.height, FIT_WIDTH / bud.width)
        bud = bud.resize((round(bud.width * scale), round(bud.height * scale)), Image.LANCZOS)
        x = (index % 3) * TILE + (TILE - bud.width) // 2
        y = (index // 3) * TILE + BASELINE - bud.height
        atlas.alpha_composite(bud, (x, y))
    atlas.save(out, optimize=True)
    print(out, atlas.size)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUT)
