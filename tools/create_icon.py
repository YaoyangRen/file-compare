from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

image = QImage(128, 128, QImage.Format.Format_ARGB32)
image.fill(Qt.GlobalColor.transparent)
painter = QPainter(image)
painter.setRenderHint(QPainter.RenderHint.Antialiasing)
painter.setPen(Qt.PenStyle.NoPen)
painter.setBrush(QColor("#245edb"))
painter.drawRoundedRect(QRectF(3, 3, 122, 122), 26, 26)
painter.setBrush(QColor("#245edb"))
painter.setPen(QPen(QColor("#ffffff"), 4))
painter.drawRoundedRect(QRectF(25, 22, 54, 74), 6, 6)
painter.setBrush(QColor("#ffffff"))
painter.setPen(Qt.PenStyle.NoPen)
painter.drawRoundedRect(QRectF(44, 36, 58, 74), 6, 6)
for y, color, width in ((53, "#245edb", 30), (67, "#d28d13", 22), (81, "#2c8b59", 30), (95, "#245edb", 19)):
    painter.setPen(QPen(QColor(color), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(57, y, 57 + width, y)
painter.end()
folder = Path(__file__).resolve().parents[1] / "assets"
folder.mkdir(exist_ok=True)
assert image.save(str(folder / "app.ico")), "Could not save application icon"
