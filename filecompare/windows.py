from __future__ import annotations

import json
import os
from dataclasses import asdict, replace
from pathlib import Path

from PySide6.QtCore import QSettings, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSpinBox, QSplitter, QStyle, QToolButton, QVBoxLayout, QWidget

from .dialogs import CandidateDialog, OptionsDialog
from .domain import CompareOptions, DiffLine, FileEntry, MatchOptions, PairItem
from .matching import MATCH_MODES, describe_matching, infer_and_match, match_by_name_rule
from .pair_model import DifferenceFilter, PairModel, result_label
from .report import export_report
from .preferences import SettingsSnapshot, load_appearance
from .settings_dialog import SettingsDialog
from .theme import theme_manager
from .widgets import CodeEditor, PairTable
from .workers import CompareWorker


def button(text, slot=None, primary=False):
    widget = QPushButton(text)
    widget.setObjectName("primary" if primary else "secondary")
    if slot:
        widget.clicked.connect(slot)
    return widget


def muted(text=""):
    label = QLabel(text)
    label.setProperty("role", "muted")
    return label


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.setWindowTitle("文件比较 · 批量文本与代码对比")
        self.resize(1200, 800)
        self.setMinimumSize(980, 620)
        self.settings = settings if settings is not None else QSettings()
        try:
            self.options = CompareOptions(**json.loads(self.settings.value("options", "{}")))
        except (ValueError, TypeError):
            self.options = CompareOptions()
        try:
            self.match_options = MatchOptions(**json.loads(self.settings.value("match_options", "{}")))
        except (ValueError, TypeError):
            self.match_options = MatchOptions()
        self.preserve_manual = self.settings.value("preserve_manual", True, type=bool)
        self.threshold = self.settings.value("threshold", 85, type=int)
        self.threshold = max(50, min(99, self.threshold))
        self.auto_match_import = self.settings.value("auto_match_import", True, type=bool)
        self.appearance = load_appearance(self.settings)
        theme_manager().apply(self.appearance)
        self.rules = []
        self.worker: CompareWorker | None = None
        self.closing = False
        self.windows: list[DifferenceWindow] = []
        self.model = PairModel(self)
        self.proxy = DifferenceFilter(self)
        self.proxy.setSourceModel(self.model)
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(18, 16, 18, 12)
        layout.setSpacing(12)
        toolbar = QHBoxLayout()
        self.add_old = self.import_button("添加旧文件", "old")
        self.add_new = self.import_button("添加新文件", "new")
        self.auto_button = button("自动匹配", self.auto_match)
        toolbar.addWidget(self.add_old)
        toolbar.addWidget(self.add_new)
        toolbar.addWidget(self.auto_button)
        toolbar.addStretch()
        self.options_button = button("比较选项", self.edit_options)
        self.settings_button = button("设置", self.edit_settings)
        self.settings_button.setToolTip("文件匹配、比较选项、主题与阅读设置（Ctrl+,）")
        self.export_button = button("导出报告", self.export)
        self.compare_button = button("开始比较", self.start_compare, True)
        self.compare_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        toolbar.addWidget(self.options_button)
        toolbar.addWidget(self.settings_button)
        toolbar.addWidget(self.export_button)
        toolbar.addWidget(self.compare_button)
        layout.addLayout(toolbar)

        rule_frame = QFrame()
        rule_frame.setObjectName("ruleBanner")
        rule_layout = QVBoxLayout(rule_frame)
        rule_layout.setContentsMargins(12, 8, 8, 8)
        rule_layout.setSpacing(6)
        rule_controls = QHBoxLayout()
        rule_controls.addWidget(QLabel("匹配方式"))
        self.match_mode = QComboBox()
        for label, value in MATCH_MODES:
            self.match_mode.addItem(label, value)
        self.match_mode.setMinimumWidth(190)
        rule_controls.addWidget(self.match_mode)
        self.match_count = QSpinBox()
        self.match_count.setRange(1, 255)
        self.match_count.setSuffix(" 个字符")
        self.match_count.setKeyboardTracking(False)
        self.match_count.setToolTip("按文件名字符计数，不包含文件夹路径。")
        rule_controls.addWidget(self.match_count)
        self.match_exclude_extension = QCheckBox("不含扩展名")
        rule_controls.addWidget(self.match_exclude_extension)
        rule_controls.addStretch()
        self.rule_button = button("匹配设置 / 预览", self.edit_matching)
        rule_controls.addWidget(self.rule_button)
        rule_layout.addLayout(rule_controls)
        self.rule_label = QLabel(describe_matching(self.match_options) + " · 添加新旧文件后开始匹配。")
        self.rule_label.setTextFormat(Qt.TextFormat.PlainText)
        self.rule_label.setWordWrap(True)
        rule_layout.addWidget(self.rule_label)
        self.sync_match_controls()
        self.match_mode.currentIndexChanged.connect(self.matching_changed)
        self.match_count.valueChanged.connect(self.matching_changed)
        self.match_exclude_extension.toggled.connect(self.matching_changed)
        layout.addWidget(rule_frame)

        editbar = QHBoxLayout()
        title = QLabel("文件配对")
        title.setStyleSheet("font-weight:600;")
        editbar.addWidget(title)
        editbar.addStretch()
        self.pair_button = button("配对所选", self.pair_selected)
        self.unpair_button = button("解除配对", self.unpair_selected)
        self.up_button = button("↑ 上移", lambda: self.move_selected(-1))
        self.down_button = button("↓ 下移", lambda: self.move_selected(1))
        self.undo_button = button("撤销", self.model.undo)
        self.remove_button = button("移除所选", self.model.remove_selected)
        self.clear_button = button("清空", self.clear_files)
        for item in (self.pair_button, self.unpair_button, self.up_button, self.down_button, self.undo_button, self.remove_button, self.clear_button):
            editbar.addWidget(item)
        layout.addLayout(editbar)
        self.table = PairTable(self.model, self.proxy)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 44)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 88)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, 185)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(5, 54)
        self.table.clicked.connect(self.table_click)
        self.table.files_dropped.connect(self.add_paths)
        self.table.open_row.connect(self.open_detail)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.table_menu)
        layout.addWidget(self.table, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(muted("同一行配对；可独立拖动左右文件，双击查看差异。"))
        bottom.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索文件名")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(220)
        self.search.textChanged.connect(self.filter_rows)
        bottom.addWidget(self.search)
        self.only_different = QCheckBox("仅看差异")
        self.only_different.toggled.connect(self.filter_rows)
        bottom.addWidget(self.only_different)
        layout.addLayout(bottom)
        self.count_label = muted()
        self.statusBar().addWidget(self.count_label, 1)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(170)
        self.progress.hide()
        self.statusBar().addPermanentWidget(self.progress)
        self.cancel_button = button("取消", self.cancel_task)
        self.cancel_button.hide()
        self.statusBar().addPermanentWidget(self.cancel_button)
        self.message = muted("就绪")
        self.statusBar().addPermanentWidget(self.message)
        self.model.changed.connect(self.model_changed)
        self.model.selection_changed.connect(self.update_actions)
        QShortcut(QKeySequence.StandardKey.Undo, self, activated=self.model.undo)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.start_compare)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.edit_settings)
        theme_manager().changed.connect(self.refresh_colors)
        geometry = self.settings.value("main_geometry")
        if geometry:
            self.restoreGeometry(geometry)
        self.model_changed()

    def import_button(self, text, side):
        widget = QToolButton()
        widget.setText(text)
        widget.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        widget.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon))
        widget.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        widget.clicked.connect(lambda: self.pick_files(side))
        menu = QMenu(widget)
        menu.addAction("选择多个文件…", lambda: self.pick_files(side))
        menu.addAction("选择文件夹（含子文件夹）…", lambda: self.pick_folder(side))
        widget.setMenu(menu)
        return widget

    def pick_files(self, side):
        paths, _ = QFileDialog.getOpenFileNames(self, "选择旧版文件" if side == "old" else "选择新版文件", self.settings.value("last_folder", ""), "文本与代码 (*.txt *.i *.inp *.py *.c *.cpp *.h *.hpp *.java *.js *.ts *.tsx *.jsx *.cs *.go *.rs *.json *.xml *.yaml *.yml *.ini *.cfg *.conf *.md *.csv *.sql *.sh *.bat *.ps1 *.html *.css);;输入文件 (*.i *.inp);;所有文件 (*)")
        if paths:
            self.settings.setValue("last_folder", str(Path(paths[0]).parent))
            self.add_paths(side, paths)

    def pick_folder(self, side):
        path = QFileDialog.getExistingDirectory(self, "选择旧版文件夹" if side == "old" else "选择新版文件夹", self.settings.value("last_folder", ""))
        if path:
            self.settings.setValue("last_folder", path)
            self.add_paths(side, [path])

    def add_paths(self, side: str, paths: list[str]):
        if self.worker:
            return
        existing = {getattr(row, side).identity for row in self.model.rows if getattr(row, side)}
        entries, errors = [], []
        for value in paths:
            root = Path(value)
            if root.is_dir():
                files = []
                for folder, dirs, names in os.walk(root, onerror=lambda exc: errors.append(str(exc))):
                    dirs[:] = [d for d in dirs if d not in (".git", ".venv", "__pycache__", "node_modules")]
                    files.extend(Path(folder) / name for name in names)
            else:
                files = [root]
            for path in sorted(files, key=lambda p: str(p).casefold()):
                try:
                    entry = FileEntry.from_path(path, root if root.is_dir() else None)
                    if entry.identity not in existing:
                        entries.append(entry)
                        existing.add(entry.identity)
                except OSError as exc:
                    errors.append(f"{path.name}：{exc}")
        if entries:
            rows = [r.clone() for r in self.model.rows]
            for entry in entries:
                rows.append(PairItem(old=entry if side == "old" else None, new=entry if side == "new" else None))
            self.model.set_rows(rows)
            if self.auto_match_import and any(r.old for r in rows) and any(r.new for r in rows):
                self.auto_match(record=False)
            self.message.setText(f"已添加 {len(entries)} 个文件")
        elif not errors:
            self.message.setText("没有新文件，重复文件已跳过")
        if errors:
            message = QMessageBox(QMessageBox.Icon.Warning, "部分文件无法添加", f"有 {len(errors)} 项未能添加，其余文件已保留。", parent=self)
            message.setDetailedText("\n".join(errors))
            message.exec()

    def auto_match(self, checked=False, record=True):
        if self.worker or not self.model.rows:
            return
        locked = {i: r.clone() for i, r in enumerate(self.model.rows) if self.preserve_manual and r.manual}
        unlocked = [r for i, r in enumerate(self.model.rows) if i not in locked]
        if self.match_options.mode == "smart":
            evidence = infer_and_match([r.old for r in self.model.rows if r.old], [r.new for r in self.model.rows if r.new], self.threshold / 100)
            plan = infer_and_match([r.old for r in unlocked if r.old], [r.new for r in unlocked if r.new], self.threshold / 100, known_rules=evidence.rules) if locked else evidence
            self.rules = evidence.rules
        else:
            plan = match_by_name_rule([r.old for r in unlocked if r.old], [r.new for r in unlocked if r.new], self.match_options)
            self.rules = []
        pool = iter(plan.pairs)
        merged = []
        for index in range(len(self.model.rows)):
            if index in locked:
                merged.append(locked[index])
            elif (item := next(pool, None)) is not None:
                merged.append(item)
        merged.extend(pool)
        self.model.set_rows(merged, record=record)
        if self.match_options.mode != "smart":
            matched = sum(bool(p.old and p.new) for p in self.model.rows)
            conflicts = sum(p.source == "规则冲突" and p.old is not None for p in self.model.rows)
            key = next((p.match_key for p in self.model.rows if p.old and p.new and p.match_key), "")
            preview = f" · 字段示例：{key[:24]}" if key else ""
            kept = f" · 保留 {len(locked)} 项手动关系" if locked else ""
            self.rule_label.setText(describe_matching(self.match_options) + f" · 已配对 {matched} 组 · 待确认 {conflicts} 项" + preview + kept)
        elif self.rules:
            first = self.rules[0]
            self.rule_label.setText(f"检测到 {len(self.rules)} 条整批规则 · {first.explanation} · 支持 {first.support} 组")
        else:
            self.rule_label.setText("已匹配同名和明确版本标记；相似名称列为候选，可手动调整。")
        self.message.setText("自动匹配完成，手动关系已保留" if self.preserve_manual else "自动匹配完成")

    def sync_match_controls(self):
        blockers = [QSignalBlocker(w) for w in (self.match_mode, self.match_count, self.match_exclude_extension)]
        self.match_mode.setCurrentIndex(self.match_mode.findData(self.match_options.mode))
        self.match_count.setValue(self.match_options.character_count)
        self.match_exclude_extension.setChecked(self.match_options.exclude_extension)
        del blockers
        self.match_count.setEnabled(self.match_options.mode in ("prefix", "suffix"))
        self.match_exclude_extension.setEnabled(self.match_options.mode != "smart")

    def matching_changed(self, *args):
        if self.worker:
            return
        self.match_options = MatchOptions(self.match_mode.currentData(), self.match_count.value(), self.match_exclude_extension.isChecked(), self.match_options.same_extension)
        self.sync_match_controls()
        self.rule_label.setText(describe_matching(self.match_options) + " · 添加新旧文件后开始匹配。")
        self.auto_match()
        self.save_preferences()

    def edit_matching(self):
        self.edit_settings(page="matching")

    def edit_options(self):
        self.edit_settings(page="comparison")

    def current_settings(self):
        return SettingsSnapshot(self.match_options, self.options, self.appearance, self.preserve_manual, self.threshold, self.auto_match_import)

    def edit_settings(self, checked=False, page="matching"):
        if self.worker:
            return
        dialog = SettingsDialog(self.current_settings(), self.rules, [r.old for r in self.model.rows if r.old], [r.new for r in self.model.rows if r.new], self, page)
        dialog.applied.connect(self.apply_settings)
        dialog.exec()
        dialog.deleteLater()

    def apply_settings(self, snapshot: SettingsSnapshot):
        if self.worker:
            return
        rematch = (snapshot.matching, snapshot.preserve_manual, snapshot.threshold) != (self.match_options, self.preserve_manual, self.threshold)
        recompute = snapshot.comparison != self.options
        old_appearance = self.appearance
        self.match_options, self.options, self.appearance = snapshot.matching, snapshot.comparison, snapshot.appearance
        self.preserve_manual, self.threshold = snapshot.preserve_manual, snapshot.threshold
        self.auto_match_import = snapshot.auto_match_import
        if rematch:
            self.sync_match_controls()
            self.rule_label.setText(describe_matching(self.match_options) + " · 添加新旧文件后开始匹配。")
            self.auto_match()
        if recompute:
            rows = [r.clone() for r in self.model.rows]
            for row in rows:
                row.result, row.error = None, ""
            for history_snapshot in self.model.history:
                for row in history_snapshot:
                    row.result, row.error = None, ""
            self.model.set_rows(rows, record=False)
        theme_manager().apply(self.appearance)
        font_changed = self.appearance.font_size != old_appearance.font_size
        minimap_changed = self.appearance.minimap_visible != old_appearance.minimap_visible
        if font_changed or minimap_changed:
            for window in self.windows:
                window.apply_reading_options(self.appearance, font_changed, minimap_changed)
        self.save_preferences()
        self.message.setText("比较选项已更新，请重新比较" if recompute else "设置已保存")

    def save_preferences(self):
        for key, value in (("options", json.dumps(asdict(self.options))), ("match_options", json.dumps(asdict(self.match_options))), ("appearance", json.dumps(asdict(self.appearance))), ("threshold", self.threshold), ("preserve_manual", self.preserve_manual), ("auto_match_import", self.auto_match_import), ("minimap_visible", self.appearance.minimap_visible)):
            self.settings.setValue(key, value)
        self.settings.sync()

    def refresh_colors(self):
        if self.model.rows:
            self.model.dataChanged.emit(self.model.index(0, 0), self.model.index(len(self.model.rows) - 1, 5), [Qt.ItemDataRole.ForegroundRole, Qt.ItemDataRole.BackgroundRole])
        self.table.viewport().update()

    def update_minimap_preference(self, visible):
        self.appearance = replace(self.appearance, minimap_visible=visible)
        theme_manager().apply(self.appearance)
        for window in self.windows:
            window.apply_reading_options(self.appearance, font_changed=False)
        self.save_preferences()

    def table_click(self, index):
        index = self.proxy.mapToSource(index)
        if not index.isValid():
            return
        if index.column() in (1, 2):
            side = "old" if index.column() == 1 else "new"
            if getattr(self.model.rows[index.row()], side):
                self.model.choose(side, index.row())
        elif index.column() == 5:
            self.open_detail(index.row())
        elif index.column() == 4 and self.model.rows[index.row()].candidates:
            self.choose_candidate(index.row())

    def table_menu(self, point):
        index = self.proxy.mapToSource(self.table.indexAt(point))
        if not index.isValid():
            return
        row = index.row()
        menu = QMenu(self)
        menu.addAction("查看差异", lambda: self.open_detail(row))
        if self.model.rows[row].old:
            action = menu.addAction("选择对应的新版文件…", lambda: self.choose_candidate(row))
            action.setEnabled(not self.worker)
        menu.exec(self.table.viewport().mapToGlobal(point))

    def choose_candidate(self, index):
        if self.worker:
            return
        pair = self.model.rows[index]
        if not pair.old:
            return
        files = [r.new for r in self.model.rows if r.new]
        dialog = CandidateDialog(pair, files, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and (file := dialog.selected_file()):
            target = next(i for i, r in enumerate(self.model.rows) if r.new and r.new.identity == file.identity)
            self.model.pair(index, target)

    def pair_selected(self):
        a, b = self.model.selected["old"], self.model.selected["new"]
        if a is not None and b is not None:
            self.model.pair(a, b)

    def unpair_selected(self):
        if self.model.active:
            self.model.unpair(*self.model.active)

    def move_selected(self, direction):
        if self.model.active:
            side, index = self.model.active
            positions = [self.proxy.mapToSource(self.proxy.index(i, 1)).row() for i in range(self.proxy.rowCount())]
            if index not in positions:
                return
            target = positions.index(index) + direction
            if not 0 <= target < len(positions):
                return
            self.model.move_file(side, index, positions[target], positions)
            active = self.model.active
            if active:
                source = self.model.index(active[1], 1 if side == "old" else 2)
                self.table.scrollTo(self.proxy.mapFromSource(source))

    def clear_files(self):
        if not self.worker:
            self.model.set_rows([])
            self.rules = []
            self.rule_label.setText(describe_matching(self.match_options) + " · 添加新旧文件后开始匹配。")

    def filter_rows(self, *args):
        self.proxy.only_different = self.only_different.isChecked()
        self.proxy.search = self.search.text().strip().casefold()
        self.proxy.invalidateFilter()
        self.table.update_empty()
        self.update_actions()

    def update_actions(self):
        idle = self.worker is None
        active = self.model.active
        if active and not self.proxy.mapFromSource(self.model.index(active[1], 1)).isValid():
            active = None
        a, b = self.model.selected["old"], self.model.selected["new"]
        if a is not None and not self.proxy.mapFromSource(self.model.index(a, 1)).isValid():
            a = None
        if b is not None and not self.proxy.mapFromSource(self.model.index(b, 2)).isValid():
            b = None
        visible_index = self.proxy.mapFromSource(self.model.index(active[1], 1)).row() if active else -1
        self.pair_button.setEnabled(idle and a is not None and b is not None)
        self.unpair_button.setEnabled(bool(idle and active and self.model.rows[active[1]].old and self.model.rows[active[1]].new))
        self.up_button.setEnabled(bool(idle and active and visible_index > 0))
        self.down_button.setEnabled(bool(idle and active and visible_index < self.proxy.rowCount() - 1))
        self.remove_button.setEnabled(bool(idle and active))
        self.undo_button.setEnabled(idle and bool(self.model.history))
        self.clear_button.setEnabled(idle and bool(self.model.rows))
        for widget in (self.add_old, self.add_new, self.options_button, self.rule_button, self.settings_button):
            widget.setEnabled(idle)
        self.match_mode.setEnabled(idle)
        self.match_count.setEnabled(idle and self.match_options.mode in ("prefix", "suffix"))
        self.match_exclude_extension.setEnabled(idle and self.match_options.mode != "smart")
        self.auto_button.setEnabled(idle and bool(self.model.rows))
        self.compare_button.setEnabled(idle and bool(self.model.rows))
        self.export_button.setEnabled(idle and any(r.result is not None or r.error for r in self.model.rows))

    def model_changed(self):
        rows = self.model.rows
        old_count, new_count = sum(r.old is not None for r in rows), sum(r.new is not None for r in rows)
        paired = sum(bool(r.old and r.new) for r in rows)
        pending = sum(bool(r.candidates) for r in rows)
        self.count_label.setText(f"旧版 {old_count} 个 · 新版 {new_count} 个 · 已配对 {paired} 组" + (f" · 待确认 {pending} 组" if pending else ""))
        self.filter_rows()
        self.update_actions()

    def start_compare(self):
        if self.worker or not self.model.rows:
            return
        for row in self.model.rows:
            row.result, row.error = None, ""
        self.model.dataChanged.emit(self.model.index(0, 4), self.model.index(len(self.model.rows) - 1, 4))
        self.worker = CompareWorker(self.model.rows, self.options, parent=self)
        self.worker.result_ready.connect(self.on_result)
        self.worker.failure.connect(self.on_failure)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished.connect(self.comparison_finished)
        self.model.busy = True
        self.progress.setRange(0, len(self.model.rows))
        self.progress.setValue(0)
        self.progress.show()
        self.cancel_button.setEnabled(True)
        self.cancel_button.show()
        self.message.setText("正在比较…")
        self.update_actions()
        self.worker.start()

    def on_result(self, uid, result):
        self.model.update_result(uid, result)

    def on_failure(self, uid, error):
        self.model.update_result(uid, error=error)

    def on_progress(self, value, total):
        self.progress.setValue(value)
        self.message.setText(f"已完成 {value} / {total}")

    def cancel_task(self):
        if self.worker:
            self.worker.cancel()
            self.cancel_button.setEnabled(False)
            self.message.setText("正在取消…")

    def comparison_finished(self):
        worker = self.worker
        self.worker = None
        self.model.busy = False
        self.progress.hide()
        self.cancel_button.hide()
        errors = sum(bool(row.error) for row in self.model.rows)
        self.message.setText("已取消，已完成结果保留" if worker and worker.cancelled else f"比较完成 · {errors} 项读取失败" if errors else "比较完成")
        if worker:
            worker.deleteLater()
        self.model_changed()
        if self.closing:
            QTimer.singleShot(0, self.close)

    def open_detail(self, row):
        if not (0 <= row < len(self.model.rows)):
            return
        # Each window owns a snapshot, so further manual pairing cannot change its files.
        window = DifferenceWindow([r.clone() for r in self.model.rows], row, self.options, self)
        self.windows.append(window)
        window.destroyed.connect(lambda _, w=window: self.forget_window(w))
        window.show()

    def forget_window(self, window):
        if window in self.windows:
            self.windows.remove(window)

    def export(self):
        if self.worker:
            return
        filename, _ = QFileDialog.getSaveFileName(self, "导出 HTML 差异报告", str(Path(self.settings.value("last_folder", str(Path.home()))) / "文件比较报告.html"), "HTML 报告 (*.html)")
        if not filename:
            return
        target = Path(filename)
        if target.resolve().as_posix().casefold() in {f.path.as_posix().casefold() for r in self.model.rows for f in (r.old, r.new) if f}:
            QMessageBox.warning(self, "请选择其他路径", "报告不能覆盖参与比较的原文件。")
            return
        try:
            export_report(target, self.model.rows, self.options)
            self.message.setText(f"报告已保存：{target.name}")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def closeEvent(self, event: QCloseEvent):
        if self.worker:
            self.closing = True
            self.cancel_task()
            event.ignore()
            return
        for window in list(self.windows):
            window.close()
        self.settings.setValue("main_geometry", self.saveGeometry())
        self.save_preferences()
        super().closeEvent(event)


class DifferenceWindow(QMainWindow):
    def __init__(self, pairs: list[PairItem], index: int, options: CompareOptions, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(1200, 800)
        self.setMinimumSize(900, 560)
        self.pairs, self.pair_index, self.options = pairs, index, options
        self.result = None
        self.worker: CompareWorker | None = None
        self.closing = False
        self.change_index = 0
        self.visible_rows: list[DiffLine] = []
        self.syncing = False
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(14, 10, 14, 10)
        self.back_button = button("配对列表", self.focus_main)
        toolbar.addWidget(self.back_button)
        toolbar.addStretch()
        self.previous_change = button("↑ 上一处", lambda: self.jump(-1))
        self.next_change = button("↓ 下一处", lambda: self.jump(1))
        self.counter = QLabel("正在比较…")
        self.counter.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.counter.setMinimumWidth(95)
        toolbar.addWidget(self.previous_change)
        toolbar.addWidget(self.counter)
        toolbar.addWidget(self.next_change)
        self.only_changes = QCheckBox("只看差异")
        self.only_changes.toggled.connect(self.display_result)
        toolbar.addWidget(self.only_changes)
        self.minimap_toggle = QCheckBox("缩略图")
        self.minimap_toggle.setChecked(parent.appearance.minimap_visible if parent and hasattr(parent, "appearance") else True)
        toolbar.addWidget(self.minimap_toggle)
        self.options_button = button("比较选项", self.edit_options)
        toolbar.addWidget(self.options_button)
        layout.addLayout(toolbar)
        self.summary = QLabel("正在读取文件…")
        self.summary.setWordWrap(True)
        self.summary.setObjectName("diffSummary")
        self.summary.setContentsMargins(16, 8, 16, 8)
        layout.addWidget(self.summary)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.headers = {}
        self.editors = {}
        for side, label in (("old", "旧版"), ("new", "新版")):
            panel = QWidget()
            column = QVBoxLayout(panel)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(0)
            heading = QFrame()
            heading.setObjectName("fileHeading")
            head_layout = QVBoxLayout(heading)
            head_layout.setContentsMargins(14, 8, 14, 8)
            head_layout.setSpacing(2)
            head_layout.addWidget(muted(label))
            name = QLabel()
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setWordWrap(False)
            self.headers[side] = name
            head_layout.addWidget(name)
            column.addWidget(heading)
            editor = CodeEditor(side)
            if parent and hasattr(parent, "appearance"):
                editor.set_font_size(parent.appearance.font_size)
            editor.set_minimap_visible(self.minimap_toggle.isChecked())
            self.editors[side] = editor
            column.addWidget(editor, 1)
            self.splitter.addWidget(panel)
        self.splitter.setSizes([600, 600])
        self.minimap_toggle.toggled.connect(self.toggle_minimap)
        layout.addWidget(self.splitter, 1)
        self.encoding_label = muted("只读 · 同步滚动")
        self.statusBar().addWidget(self.encoding_label, 1)
        self.previous_file = button("← 上一个文件", lambda: self.switch_file(-1))
        self.next_file = button("下一个文件 →", lambda: self.switch_file(1))
        self.statusBar().addPermanentWidget(self.previous_file)
        self.statusBar().addPermanentWidget(self.next_file)
        for side, opposite in (("old", "new"), ("new", "old")):
            self.editors[side].verticalScrollBar().valueChanged.connect(lambda value, other=opposite: self.sync_scroll(other, value))
        QShortcut(QKeySequence("F7"), self, activated=lambda: self.jump(1))
        QShortcut(QKeySequence("Shift+F7"), self, activated=lambda: self.jump(-1))
        QShortcut(QKeySequence("Ctrl+="), self, activated=lambda: self.zoom(1))
        QShortcut(QKeySequence("Ctrl+-"), self, activated=lambda: self.zoom(-1))
        self.load_pair()

    def focus_main(self):
        parent = self.parentWidget()
        if parent:
            parent.showNormal()
            parent.raise_()
            parent.activateWindow()

    def toggle_minimap(self, visible):
        for editor in self.editors.values():
            editor.set_minimap_visible(visible)
        parent = self.parentWidget()
        if parent and hasattr(parent, "update_minimap_preference"):
            parent.update_minimap_preference(visible)

    def apply_reading_options(self, appearance, font_changed=True, minimap_changed=True):
        self.syncing = True
        if minimap_changed:
            blocker = QSignalBlocker(self.minimap_toggle)
            self.minimap_toggle.setChecked(appearance.minimap_visible)
            del blocker
        for editor in self.editors.values():
            if font_changed:
                editor.set_font_size(appearance.font_size)
            if minimap_changed:
                editor.set_minimap_visible(appearance.minimap_visible)
        self.syncing = False
        self.sync_scroll("new", self.editors["old"].verticalScrollBar().value())

    def load_pair(self, force=False):
        if self.worker:
            return
        pair = self.pairs[self.pair_index]
        self.setWindowTitle(f"文件差异 · {pair.old.name if pair.old else '无旧版'} ↔ {pair.new.name if pair.new else '无新版'}")
        for side, file in (("old", pair.old), ("new", pair.new)):
            self.headers[side].setText(file.relative if file else "无对应文件")
            self.headers[side].setToolTip(str(file.path) if file else "")
        self.result = None
        self.summary.setText("正在读取文件并计算差异…")
        self.counter.setText("正在比较…")
        self.previous_change.setEnabled(False)
        self.next_change.setEnabled(False)
        self.previous_file.setEnabled(False)
        self.next_file.setEnabled(False)
        self.options_button.setEnabled(False)
        self.syncing = True
        for editor in self.editors.values():
            editor.set_rows([])
        self.syncing = False
        task = pair.clone()
        if force:
            task.result = None
        self.worker = CompareWorker([task], self.options, detailed=True, parent=self)
        self.worker.result_ready.connect(self.got_result)
        self.worker.failure.connect(self.got_error)
        self.worker.finished.connect(self.finished_loading)
        self.worker.start()

    def got_result(self, uid, result):
        self.result = result
        self.pairs[self.pair_index].result = result
        self.change_index = 0
        self.display_result()

    def got_error(self, uid, error):
        self.summary.setText(f"读取失败：{error}；可在比较选项中指定编码后重试。")
        self.counter.setText("读取失败")

    def finished_loading(self):
        worker = self.worker
        self.worker = None
        if worker:
            worker.deleteLater()
        self.previous_file.setEnabled(self.pair_index > 0)
        self.next_file.setEnabled(self.pair_index < len(self.pairs) - 1)
        self.options_button.setEnabled(True)
        if self.closing:
            QTimer.singleShot(0, self.close)

    def display_result(self, *args):
        if self.result is None:
            return
        result = self.result
        summary = f"修改 {result.modified} 行　·　新增 {result.added} 行　·　删除 {result.deleted} 行　·　{result.hunks} 处差异"
        if result.format_changes:
            summary += "\n" + "；".join(result.format_changes)
        if not result.different:
            summary = "当前比较选项下，文件内容相同。"
        self.summary.setText(summary)
        rows = list(result.lines)
        if self.only_changes.isChecked():
            keep = set()
            for index, row in enumerate(rows):
                if row.hunk is not None:
                    keep.update(range(max(0, index - 2), min(len(rows), index + 3)))
            filtered, last = [], -1
            for i in sorted(keep):
                if i > last + 1:
                    text = f"⋯ 已折叠 {i - last - 1} 行 ⋯"
                    filtered.append(DiffLine(text, text, None, None, "context"))
                filtered.append(rows[i])
                last = i
            if last < len(rows) - 1 and keep:
                text = f"⋯ 已折叠 {len(rows) - last - 1} 行 ⋯"
                filtered.append(DiffLine(text, text, None, None, "context"))
            rows = filtered or [DiffLine("正文没有差异", "正文没有差异", None, None, "context")]
        self.visible_rows = rows
        self.syncing = True
        for editor in self.editors.values():
            editor.set_rows(rows, self.change_index)
        self.syncing = False
        old_info = f"{result.old.encoding} / {result.old.newline}" if result.old else "无旧版"
        new_info = f"{result.new.encoding} / {result.new.newline}" if result.new else "无新版"
        self.encoding_label.setText(f"旧：{old_info}　·　新：{new_info}　·　只读 / 同步滚动")
        self.update_counter()

    def update_counter(self):
        total = self.result.hunks if self.result else 0
        self.counter.setText(f"{self.change_index + 1} / {total} 处" if total else "无正文差异")
        self.previous_change.setEnabled(total > 0 and self.change_index > 0)
        self.next_change.setEnabled(total > 0 and self.change_index < total - 1)

    def jump(self, direction):
        if not self.result or not self.result.hunks:
            return
        self.change_index = max(0, min(self.change_index + direction, self.result.hunks - 1))
        self.syncing = True
        for editor in self.editors.values():
            editor.jump(self.change_index)
        self.syncing = False
        self.update_counter()

    def sync_scroll(self, side, value):
        if not self.syncing:
            self.syncing = True
            self.editors[side].verticalScrollBar().setValue(value)
            self.syncing = False

    def zoom(self, amount):
        for editor in self.editors.values():
            if amount > 0:
                editor.zoomIn()
            else:
                editor.zoomOut()
            editor.update_margin()

    def switch_file(self, direction):
        if self.worker:
            return
        self.pair_index = max(0, min(self.pair_index + direction, len(self.pairs) - 1))
        self.load_pair()

    def edit_options(self):
        if self.worker:
            return
        dialog = OptionsDialog(self.options, self)
        dialog.setWindowTitle("当前差异窗口的比较选项")
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.options = dialog.options()
            # Main-window cached comparisons use different options; invalidate this snapshot.
            for pair in self.pairs:
                pair.result = None
            self.load_pair(force=True)

    def closeEvent(self, event):
        if self.worker:
            self.closing = True
            self.worker.cancel()
            self.summary.setText("正在停止比较并关闭窗口…")
            event.ignore()
        else:
            super().closeEvent(event)
