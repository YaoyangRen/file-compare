from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor, QBrush

from .domain import FileEntry, PairItem
from .theme import colors


def result_label(row: PairItem) -> str:
    if row.error:
        return "读取失败"
    if row.source == "规则冲突":
        return f"待确认 · {len(row.candidates)} 个候选" if row.candidates else "待确认 · 字段重复"
    if row.source == "名称过短":
        return row.match_note
    if row.result:
        if not row.old:
            return "新增文件"
        if not row.new:
            return "删除文件"
        if not row.result.different:
            return "相同"
        if not row.result.hunks:
            return "格式有变化"
        return f"修改 {row.result.modified} / 增 {row.result.added} / 删 {row.result.deleted}"
    if row.candidates:
        return f"待确认 · {len(row.candidates)} 个候选"
    if not row.old:
        return "仅新版存在"
    if not row.new:
        return "仅旧版存在"
    return "待比较"


class PairModel(QAbstractTableModel):
    changed = Signal()
    selection_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[PairItem] = []
        self.history: list[list[PairItem]] = []
        self.selected: dict[str, int | None] = {"old": None, "new": None}
        self.active: tuple[str, int] | None = None
        self.busy = False

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 6

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return ("序号", "旧版文件", "新版文件", "配对方式", "比较结果", "")[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row, column = self.rows[index.row()], index.column()
        file = row.old if column == 1 else row.new if column == 2 else None
        if role == Qt.ItemDataRole.DisplayRole:
            if column == 0:
                return str(index.row() + 1)
            if column in (1, 2):
                return f"    {file.relative}\n    {file.size / 1024:.1f} KB" if file else "    无对应文件"
            return {3: "手动" if row.manual else row.source, 4: result_label(row), 5: "查看"}[column]
        if role == Qt.ItemDataRole.UserRole:
            return file.relative if file else None
        if role == Qt.ItemDataRole.ToolTipRole:
            notes = ([f"匹配字段：{row.match_key}"] if row.match_key else []) + ([row.match_note] if row.match_note else [])
            if file:
                return "\n".join([str(file.path)] + notes)
            return "\n".join(notes + [row.error or ("\n".join(f"{c.file.relative} · {c.reason}" for c in row.candidates) if row.candidates else result_label(row))])
        if role == Qt.ItemDataRole.ForegroundRole:
            c = colors()
            if column == 5:
                return QBrush(QColor(c["accent_ink"]))
            if column == 3 and row.manual:
                return QBrush(QColor(c["accent_ink"]))
            if column == 4:
                color = c["deleted_ink"] if row.error or not row.new else c["added_ink"] if not row.old else c["modified_ink"] if row.candidates or (row.result and row.result.different) else c["muted"]
                return QBrush(QColor(color))
            if not file and column in (1, 2):
                return QBrush(QColor(c["muted"]))
        if role == Qt.ItemDataRole.BackgroundRole:
            side = "old" if column == 1 else "new" if column == 2 else None
            if side and self.selected[side] == index.row():
                return QBrush(QColor(colors()["accent_soft"]))
        if role == Qt.ItemDataRole.TextAlignmentRole and column in (0, 3, 5):
            return int(Qt.AlignmentFlag.AlignCenter)
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.ItemIsDropEnabled if not self.busy else Qt.ItemFlag.NoItemFlags
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if index.column() in (1, 2) and not self.busy:
            flags |= Qt.ItemFlag.ItemIsDropEnabled
            file = self.rows[index.row()].old if index.column() == 1 else self.rows[index.row()].new
            if file:
                flags |= Qt.ItemFlag.ItemIsDragEnabled
        return flags

    def _save(self):
        self.history.append([row.clone() for row in self.rows])
        self.history = self.history[-20:]

    def set_rows(self, rows: list[PairItem], record: bool = True):
        if record:
            self._save()
        self.beginResetModel()
        self.rows = [r for r in rows if r.old or r.new]
        self.selected = {"old": None, "new": None}
        self.active = None
        self.endResetModel()
        self.changed.emit()

    def choose(self, side: str, row: int):
        self.selected[side] = None if self.selected[side] == row else row
        self.active = (side, row) if self.selected[side] is not None else None
        if self.rows:
            self.dataChanged.emit(self.index(0, 1), self.index(len(self.rows) - 1, 2), [Qt.ItemDataRole.BackgroundRole])
        self.selection_changed.emit()

    def move_file(self, side: str, source: int, target: int, positions: list[int] | None = None):
        if self.busy or source == target or not (0 <= source < len(self.rows) and 0 <= target < len(self.rows)):
            return
        rows = [r.clone() for r in self.rows]
        positions = positions if positions is not None else list(range(len(rows)))
        if source not in positions or target not in positions:
            return
        from_index, to_index = positions.index(source), positions.index(target)
        values = [getattr(rows[i], side) for i in positions]
        moved = values.pop(from_index)
        if moved is None:
            return
        values.insert(to_index, moved)
        for offset in range(min(from_index, to_index), max(from_index, to_index) + 1):
            i = positions[offset]
            setattr(rows[i], side, values[offset])
            rows[i].manual, rows[i].source = True, "手动"
            rows[i].invalidate()
        self.set_rows(rows)
        index = next(i for i, r in enumerate(self.rows) if getattr(r, side) is moved)
        self.choose(side, index)

    def pair(self, old_index: int, new_index: int):
        if self.busy:
            return
        rows = [r.clone() for r in self.rows]
        rows[old_index].new, rows[new_index].new = rows[new_index].new, rows[old_index].new
        for i in {old_index, new_index}:
            rows[i].manual, rows[i].source = True, "手动"
            rows[i].invalidate()
        self.set_rows(rows)

    def unpair(self, side: str, index: int):
        if self.busy or not self.rows[index].old or not self.rows[index].new:
            return
        rows = [r.clone() for r in self.rows]
        file = getattr(rows[index], side)
        setattr(rows[index], side, None)
        rows[index].manual = True
        rows[index].source = "手动"
        rows[index].invalidate()
        rows.append(PairItem(old=file if side == "old" else None, new=file if side == "new" else None, source="手动", manual=True))
        self.set_rows(rows)

    def remove_selected(self):
        if self.busy or not self.active:
            return
        side, index = self.active
        rows = [r.clone() for r in self.rows]
        setattr(rows[index], side, None)
        rows[index].manual, rows[index].source = True, "手动"
        rows[index].invalidate()
        self.set_rows(rows)

    def undo(self):
        if self.history and not self.busy:
            rows = self.history.pop()
            self.set_rows(rows, record=False)

    def update_result(self, uid, result=None, error=""):
        for index, row in enumerate(self.rows):
            if row.uid == uid:
                row.result, row.error = result, error
                self.dataChanged.emit(self.index(index, 4), self.index(index, 4))
                break


class DifferenceFilter(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.only_different = False
        self.search = ""

    def filterAcceptsRow(self, source_row, source_parent):
        row = self.sourceModel().rows[source_row]
        if self.only_different and row.result is not None and not row.result.different:
            return False
        if self.search and self.search not in " ".join(f.relative.casefold() for f in (row.old, row.new) if f):
            return False
        return True
