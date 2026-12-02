from __future__ import annotations

import json

from PySide6.QtCore import QMimeData, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPen, QSyntaxHighlighter, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import QAbstractItemView, QApplication, QLabel, QPlainTextEdit, QStyledItemDelegate, QTableView, QTextEdit, QWidget

from .domain import DiffLine
from .minimap import CodeMiniMap
from .theme import colors, theme_manager

MIME_PAIR = "application/x-local-file-compare-cell"
ROW_COLORS = ("modified", "added", "deleted", "empty", "context")


class FileDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if index.column() in (1, 2) and index.data(Qt.ItemDataRole.UserRole):
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors()["line_number"]))
            x, y = option.rect.left() + 10, option.rect.center().y() - 4
            for dx in (0, 4):
                for dy in (0, 4, 8):
                    painter.drawEllipse(x + dx, y + dy, 2, 2)
            painter.restore()


class PairTable(QTableView):
    files_dropped = Signal(str, list)
    open_row = Signal(int)

    def __init__(self, source, proxy, parent=None):
        super().__init__(parent)
        self.source = source
        self.proxy = proxy
        self.setModel(proxy)
        self.setItemDelegate(FileDelegate(self))
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setAlternatingRowColors(False)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(60)
        self.pressed_index = None
        self.press_point = None
        self.drop_point = None
        self.drop_y = 0
        self.scroll_timer = QTimer(self)
        self.scroll_timer.setInterval(35)
        self.scroll_timer.timeout.connect(self._scroll_drag)
        self.empty = QLabel("先添加旧版和新版文件\n也可以将文件或文件夹拖入左右列表", self.viewport())
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setProperty("role", "muted")
        self.empty.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        proxy.modelReset.connect(self.update_empty)
        proxy.rowsInserted.connect(self.update_empty)
        proxy.rowsRemoved.connect(self.update_empty)
        proxy.layoutChanged.connect(self.update_empty)
        self.doubleClicked.connect(lambda index: self.open_row.emit(self.proxy.mapToSource(index).row()))

    def update_empty(self, *args):
        self.empty.setVisible(self.proxy.rowCount() == 0)
        self.empty.setText("没有符合筛选条件的文件" if self.source.rows else "先添加旧版和新版文件\n也可以将文件或文件夹拖入左右列表")
        self.empty.setGeometry(self.viewport().rect())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.empty.setGeometry(self.viewport().rect())

    def mousePressEvent(self, event):
        self.pressed_index = self.indexAt(event.position().toPoint())
        self.press_point = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton and self.press_point is not None and (event.position().toPoint() - self.press_point).manhattanLength() >= QApplication.startDragDistance():
            self.startDrag(Qt.DropAction.MoveAction)
            self.pressed_index = None
            self.press_point = None
            return
        super().mouseMoveEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.drop_point is not None:
            index = self.indexAt(self.drop_point)
            if index.isValid():
                column = 1 if index.column() <= 1 else 2
                rect = self.visualRect(self.model().index(index.row(), column))
                painter = QPainter(self.viewport())
                painter.setPen(QPen(QColor(colors()["accent_ink"]), 2, Qt.PenStyle.DashLine))
                painter.drawRect(rect.adjusted(1, 1, -2, -2))

    def startDrag(self, supported_actions):
        index = self.pressed_index
        if self.source.busy or index is None or not index.isValid() or index.column() not in (1, 2):
            return
        mapped = self.proxy.mapToSource(index)
        side = "old" if mapped.column() == 1 else "new"
        row = self.source.rows[mapped.row()]
        file = getattr(row, side)
        if not file:
            return
        mime = QMimeData()
        mime.setData(MIME_PAIR, json.dumps({"side": side, "row": mapped.row(), "uid": row.uid}).encode())
        mime.setText(file.relative)
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.MoveAction)

    def dragEnterEvent(self, event):
        if not self.source.busy and (event.mimeData().hasUrls() or (event.source() is self and event.mimeData().hasFormat(MIME_PAIR))):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self.source.busy:
            event.ignore()
            return
        if event.mimeData().hasUrls() or (event.source() is self and event.mimeData().hasFormat(MIME_PAIR)):
            self.drop_point = event.position().toPoint()
            self.viewport().update()
            self.drop_y = event.position().toPoint().y()
            if self.drop_y < 35 or self.drop_y > self.viewport().height() - 35:
                self.scroll_timer.start()
            else:
                self.scroll_timer.stop()
            event.acceptProposedAction()
        else:
            event.ignore()

    def _scroll_drag(self):
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() + (-18 if self.drop_y < 35 else 18))

    def dragLeaveEvent(self, event):
        self.scroll_timer.stop()
        self.drop_point = None
        self.viewport().update()
        event.accept()

    def dropEvent(self, event):
        self.scroll_timer.stop()
        self.drop_point = None
        self.viewport().update()
        if self.source.busy:
            event.ignore()
            return
        point = event.position().toPoint()
        index = self.indexAt(point)
        column = index.column() if index.isValid() else self.columnAt(point.x())
        side = "old" if column <= 1 else "new"
        if event.mimeData().hasUrls():
            paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
            self.files_dropped.emit(side, paths)
            event.acceptProposedAction()
            return
        if event.source() is not self or not event.mimeData().hasFormat(MIME_PAIR):
            event.ignore()
            return
        try:
            data = json.loads(bytes(event.mimeData().data(MIME_PAIR)))
            source = int(data["row"])
            if data["side"] != side or self.source.rows[source].uid != data["uid"]:
                event.ignore()
                return
            target = self.proxy.mapToSource(index).row() if index.isValid() else len(self.source.rows) - 1
            positions = [self.proxy.mapToSource(self.proxy.index(i, 1)).row() for i in range(self.proxy.rowCount())]
            self.source.move_file(side, source, target, positions)
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        except (ValueError, KeyError, IndexError, TypeError):
            event.ignore()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentIndex().isValid():
            self.open_row.emit(self.proxy.mapToSource(self.currentIndex()).row())
            return
        if event.key() == Qt.Key.Key_Delete:
            self.source.remove_selected()
            return
        super().keyPressEvent(event)


class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.number_width(), 0)

    def paintEvent(self, event):
        self.editor.paint_numbers(event)


class InlineHighlighter(QSyntaxHighlighter):
    def __init__(self, editor):
        super().__init__(editor.document())
        self.editor = editor

    def highlightBlock(self, text):
        index = self.currentBlock().blockNumber()
        if index >= len(self.editor.rows):
            return
        row = self.editor.rows[index]
        spans = row.old_spans if self.editor.side == "old" else row.new_spans
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(colors()["inline"]))
        fmt.setForeground(QColor(colors()["inline_ink"]))
        for start, end in spans:
            # Qt text positions count UTF-16 code units, including surrogate pairs.
            qt_start = len(text[:start].encode("utf-16-le")) // 2
            qt_length = len(text[start:end].encode("utf-16-le")) // 2
            self.setFormat(qt_start, qt_length, fmt)


class CodeEditor(QPlainTextEdit):
    def __init__(self, side: str, parent=None):
        super().__init__(parent)
        self.side = side
        self.rows: list[DiffLine] = []
        self._number_digits = 2
        self.current_hunk = -1
        self.minimap_enabled = True
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self.setFont(QFont("Consolas", 11))
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.number_area = LineNumberArea(self)
        self.minimap = CodeMiniMap(self)
        self.blockCountChanged.connect(self.update_margin)
        self.updateRequest.connect(self.update_numbers)
        self.highlighter = InlineHighlighter(self)
        theme_manager().changed.connect(self.apply_theme)
        self.update_margin()

    def apply_theme(self):
        self.refresh_highlights()
        self.highlighter.rehighlight()
        self.number_area.update()
        self.minimap.invalidate()
        self.viewport().update()

    def set_font_size(self, size: int):
        font = self.font()
        font.setPointSize(size)
        self.setFont(font)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.update_margin()
        self.minimap.invalidate()

    def number_width(self):
        return 22 + self.fontMetrics().horizontalAdvance("9") * self._number_digits

    def update_margin(self, *args):
        self.setViewportMargins(self.number_width(), 0, self.minimap.WIDTH if self.minimap_enabled else 0, 0)
        self.update_side_areas()

    def update_side_areas(self):
        view = self.viewport().geometry()
        self.number_area.setGeometry(QRect(self.contentsRect().left(), view.top(), self.number_width(), view.height()))
        self.minimap.setGeometry(QRect(view.right() + 1, view.top(), self.minimap.WIDTH, view.height()))
        self.minimap.update()

    def set_minimap_visible(self, visible: bool):
        self.minimap_enabled = visible
        self.minimap.setVisible(visible)
        self.update_margin()

    def update_numbers(self, rect, dy):
        if dy:
            self.number_area.scroll(0, dy)
        else:
            self.number_area.update(0, rect.y(), self.number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_margin()
        self.minimap.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "minimap"):
            self.update_side_areas()

    def paint_numbers(self, event):
        painter = QPainter(self.number_area)
        c = colors()
        painter.fillRect(event.rect(), QColor(c["gutter"]))
        painter.setFont(self.font())
        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        height = self.fontMetrics().height()
        while block.isValid() and top <= event.rect().bottom():
            bottom = top + int(self.blockBoundingRect(block).height())
            if block.isVisible() and bottom >= event.rect().top() and number < len(self.rows):
                row = self.rows[number]
                original = row.old_number if self.side == "old" else row.new_number
                text = row.old if self.side == "old" else row.new
                if row.hunk is not None and row.hunk == self.current_hunk:
                    painter.fillRect(0, top, 3, height, QColor(c["accent_ink"]))
                color = c[row.kind + "_ink"] if row.kind in ("deleted", "added", "modified") else c["line_number"]
                painter.setPen(QColor(color))
                label = str(original) if original is not None else "—" if text is None else ""
                painter.drawText(0, top, self.number_width() - 8, height, Qt.AlignmentFlag.AlignRight, label)
            block = block.next()
            top = bottom
            number += 1

    def set_rows(self, rows: list[DiffLine], current_hunk: int = -1):
        self.rows = rows
        maximum = max(((r.old_number if self.side == "old" else r.new_number) or 0 for r in rows), default=0)
        self._number_digits = max(2, len(str(maximum)))
        self.current_hunk = current_hunk
        texts = [r.old if self.side == "old" else r.new for r in rows]
        self.setPlainText("\n".join(t if t is not None else "" for t in texts))
        self.refresh_highlights()
        self.highlighter.rehighlight()
        self.update_margin()
        self.number_area.update()
        self.minimap.invalidate()

    def refresh_highlights(self):
        rows = self.rows
        c = colors()
        selections = []
        for index, row in enumerate(rows):
            text = row.old if self.side == "old" else row.new
            kind = "empty" if text is None else row.kind
            if kind not in ROW_COLORS:
                continue
            selection = QTextEdit.ExtraSelection()
            selection.cursor = QTextCursor(self.document().findBlockByNumber(index))
            selection.cursor.clearSelection()
            selection.format.setBackground(QColor(c[kind]))
            selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            selections.append(selection)
        # Draw character selections after full-row selections so their stronger
        # background is not covered by the row highlight.
        for index, row in enumerate(rows):
            text = row.old if self.side == "old" else row.new
            spans = row.old_spans if self.side == "old" else row.new_spans
            if text is None:
                continue
            block = self.document().findBlockByNumber(index)
            for start, end in spans:
                selection = QTextEdit.ExtraSelection()
                selection.cursor = QTextCursor(block)
                start16 = len(text[:start].encode("utf-16-le")) // 2
                end16 = len(text[:end].encode("utf-16-le")) // 2
                selection.cursor.setPosition(block.position() + start16)
                selection.cursor.setPosition(block.position() + end16, QTextCursor.MoveMode.KeepAnchor)
                selection.format.setBackground(QColor(c["inline"]))
                selection.format.setForeground(QColor(c["inline_ink"]))
                selections.append(selection)
        self.setExtraSelections(selections)

    def jump(self, hunk: int):
        self.current_hunk = hunk
        for index, row in enumerate(self.rows):
            if row.hunk == hunk:
                self.setTextCursor(QTextCursor(self.document().findBlockByNumber(index)))
                self.centerCursor()
                break
        self.number_area.update()
