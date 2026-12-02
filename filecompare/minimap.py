from __future__ import annotations

import math
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QWidget


class CodeMiniMap(QWidget):
    """Cached document miniature; scrolling only repaints the viewport overlay."""

    WIDTH = 86
    BACKGROUNDS = {"modified": "#fff0c7", "added": "#ddf1e4", "deleted": "#fbe0e5"}
    MARKERS = {"modified": "#d7a128", "added": "#459565", "deleted": "#cb6076"}

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setFixedWidth(self.WIDTH)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setToolTip("代码缩略图：点击或拖动定位，颜色标出修改、新增和删除。")
        self.setAccessibleName(("旧版" if editor.side == "old" else "新版") + "代码缩略图")
        self.setAccessibleDescription("展示文件全文与差异位置，可点击、拖动或使用滚轮浏览。")
        self._cache: QPixmap | None = None
        self._dragging = False
        self._drag_offset = 0.
        editor.verticalScrollBar().valueChanged.connect(lambda _: self.update())
        editor.verticalScrollBar().rangeChanged.connect(lambda _minimum, _maximum: self.update())

    def invalidate(self):
        self._cache = None
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.invalidate()

    def row_pitch(self) -> float:
        return min(3., self.height() / max(1, len(self.editor.rows)))

    def content_height(self) -> float:
        return len(self.editor.rows) * self.row_pitch()

    def visible_row_count(self) -> float:
        block = self.editor.firstVisibleBlock()
        height = self.editor.blockBoundingRect(block).height() if block.isValid() else self.editor.fontMetrics().lineSpacing()
        return self.editor.viewport().height() / max(1., height)

    def viewport_rectangle(self) -> QRectF:
        count = len(self.editor.rows)
        if not count or not self.height():
            return QRectF()
        content_height = self.content_height()
        bar = self.editor.verticalScrollBar()
        fraction = min(1., self.visible_row_count() / count)
        height = min(content_height, max(8., content_height * fraction))
        position = (bar.value() - bar.minimum()) / max(1, bar.maximum() - bar.minimum())
        return QRectF(1., position * max(0., content_height - height), self.width() - 7., height)

    def _build_cache(self):
        ratio = self.devicePixelRatioF()
        image = QPixmap(max(1, math.ceil(self.width() * ratio)), max(1, math.ceil(self.height() * ratio)))
        image.setDevicePixelRatio(ratio)
        image.fill(QColor("#f8f9fc"))
        painter = QPainter(image)
        painter.setClipRect(self.rect())
        painter.setPen(QColor("#e4e9f1"))
        painter.drawLine(0, 0, 0, self.height())
        rows, pitch = self.editor.rows, self.row_pitch()
        # Draw contiguous change bands together, including a narrow overview rail.
        index = 0
        while index < len(rows):
            row = rows[index]
            if row.kind not in self.MARKERS:
                index += 1
                continue
            side_has_text = (row.old if self.editor.side == "old" else row.new) is not None
            end = index + 1
            while end < len(rows) and rows[end].kind == row.kind and ((rows[end].old if self.editor.side == "old" else rows[end].new) is not None) == side_has_text:
                end += 1
            top, height = index * pitch, max(2., (end - index) * pitch)
            color = self.BACKGROUNDS[row.kind] if side_has_text else "#edf0f5"
            painter.fillRect(QRectF(1., top, self.width() - 7., height), QColor(color))
            painter.fillRect(QRectF(self.width() - 5., top, 3., height), QColor(self.MARKERS[row.kind]))
            index = end
        font = QFont("Consolas")
        font.setPixelSize(3)
        painter.setFont(font)
        painter.setPen(QColor("#8795aa"))
        for index, row in enumerate(rows):
            text = row.old if self.editor.side == "old" else row.new
            if not text:
                continue
            text = text.expandtabs(4)[:120]
            y = index * pitch
            if pitch >= 2.5:
                painter.drawText(QPointF(4., y + 2.5), text)
            else:
                # At less than a pixel per row, compact text runs retain indentation
                # and line structure without rasterizing an enormous source image.
                for token in re.finditer(r"\S+", text):
                    left = 4. + token.start() * .65
                    if left >= self.width() - 8:
                        break
                    right = min(self.width() - 8., 4. + token.end() * .65)
                    painter.drawLine(QPointF(left, math.floor(y) + .5), QPointF(right, math.floor(y) + .5))
        painter.end()
        self._cache = image

    def paintEvent(self, event):
        if self._cache is None:
            self._build_cache()
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._cache)
        rectangle = self.viewport_rectangle()
        if not rectangle.isEmpty():
            painter.fillRect(rectangle, QColor(73, 117, 190, 27))
            painter.setPen(QPen(QColor(73, 117, 190, 125), 1))
            painter.drawRect(rectangle.adjusted(.5, .5, -.5, -.5))

    def scroll_to_y(self, y: float):
        if not self.editor.rows:
            return
        target = y / max(.001, self.row_pitch()) - self.visible_row_count() / 2
        self.editor.verticalScrollBar().setValue(round(target))

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.editor.rows:
            super().mousePressEvent(event)
            return
        rectangle = self.viewport_rectangle()
        if not rectangle.contains(event.position()):
            self.scroll_to_y(event.position().y())
            rectangle = self.viewport_rectangle()
        self._dragging = True
        self._drag_offset = max(0., min(rectangle.height(), event.position().y() - rectangle.top()))
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event):
        if not self._dragging:
            super().mouseMoveEvent(event)
            return
        rectangle = self.viewport_rectangle()
        track = self.content_height() - rectangle.height()
        if track > 0:
            position = max(0., min(1., (event.position().y() - self._drag_offset) / track))
            bar = self.editor.verticalScrollBar()
            bar.setValue(round(bar.minimum() + position * (bar.maximum() - bar.minimum())))
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        if event.pixelDelta().y():
            steps = event.pixelDelta().y() / max(1, self.editor.fontMetrics().lineSpacing())
        else:
            steps = event.angleDelta().y() / 120 * QApplication.wheelScrollLines()
        bar = self.editor.verticalScrollBar()
        bar.setValue(round(bar.value() - steps))
        event.accept()
