"""Put two crops side by side at equal height.

python compare_images.py out.png a.png ax ay aw ah b.png bx by bw bh
"""

import sys

from PySide6.QtGui import QGuiApplication, QImage, QPainter

app = QGuiApplication([])
out, a, b = sys.argv[1], sys.argv[2:7], sys.argv[7:12]


def crop(spec):
    image = QImage(spec[0])
    x, y, w, h = (int(v) for v in spec[1:5])
    return image.copy(x, y, w, h).scaledToHeight(1280)


left, right = crop(a), crop(b)
sheet = QImage(left.width() + right.width() + 20, 1290, QImage.Format.Format_RGB32)
sheet.fill(0xFFFFFF)
painter = QPainter(sheet)
painter.drawImage(0, 5, left)
painter.drawImage(left.width() + 20, 5, right)
painter.end()
sheet.save(out)
