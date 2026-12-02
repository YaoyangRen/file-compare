from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QSpinBox, QTextBrowser, QVBoxLayout, QWidget

from .domain import CompareOptions, MatchOptions
from .matching import MATCH_MODES, describe_matching, selected_name_key

ENCODINGS = (("自动识别", "auto"), ("UTF-8", "utf-8"), ("UTF-8 BOM", "utf-8-sig"), ("GB18030 / GBK", "gb18030"), ("UTF-16（含 BOM）", "utf-16"), ("UTF-16 LE", "utf-16-le"), ("UTF-16 BE", "utf-16-be"), ("Windows-1252", "cp1252"))


def buttons(dialog):
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
    box.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


class CompareOptionsPanel(QWidget):
    def __init__(self, options: CompareOptions, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("选项影响差异判断，正文始终显示原文。"))
        form = QFormLayout()
        self.checks = {}
        for key, name in (("ignore_case", "忽略大小写"), ("ignore_trailing_space", "忽略行尾空白"), ("ignore_whitespace", "忽略全部空格与制表符"), ("ignore_blank_lines", "忽略空行")):
            check = QCheckBox(name)
            check.setChecked(getattr(options, key))
            self.checks[key] = check
            form.addRow(check)
        self.encodings = {}
        for key, name in (("old_encoding", "旧版编码"), ("new_encoding", "新版编码")):
            combo = QComboBox()
            for label, value in ENCODINGS:
                combo.addItem(label, value)
            combo.setCurrentIndex(max(0, combo.findData(getattr(options, key))))
            self.encodings[key] = combo
            form.addRow(name, combo)
        layout.addLayout(form)
        note = QLabel("编码、换行格式和文件末尾换行的变化会单独提示。")
        note.setWordWrap(True)
        note.setProperty("role", "muted")
        layout.addWidget(note)
        layout.addStretch()

    def options(self):
        return CompareOptions(**{k: v.isChecked() for k, v in self.checks.items()}, **{k: v.currentData() for k, v in self.encodings.items()})

    def set_options(self, options: CompareOptions):
        for key, check in self.checks.items():
            check.setChecked(getattr(options, key))
        for key, combo in self.encodings.items():
            combo.setCurrentIndex(max(0, combo.findData(getattr(options, key))))


class OptionsDialog(QDialog):
    def __init__(self, options: CompareOptions, parent=None):
        super().__init__(parent)
        self.setWindowTitle("比较选项")
        self.resize(450, 360)
        layout = QVBoxLayout(self)
        self.panel = CompareOptionsPanel(options, self)
        layout.addWidget(self.panel)
        layout.addWidget(buttons(self))

    def options(self):
        return self.panel.options()


class MatchSettingsPanel(QWidget):
    def __init__(self, rules, preserve: bool, threshold: int, parent=None, matching: MatchOptions = MatchOptions(), old_files=(), new_files=()):
        super().__init__(parent)
        self.rules, self.old_files, self.new_files = rules, old_files, new_files
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.mode = QComboBox()
        for label, value in MATCH_MODES:
            self.mode.addItem(label, value)
        self.mode.setCurrentIndex(self.mode.findData(matching.mode))
        form.addRow("匹配方式", self.mode)
        self.character_count = QSpinBox()
        self.character_count.setRange(1, 255)
        self.character_count.setSuffix(" 个字符")
        self.character_count.setKeyboardTracking(False)
        self.character_count.setValue(matching.character_count)
        form.addRow("提取字符数", self.character_count)
        self.exclude_extension = QCheckBox("提取名称时不包含扩展名，例如 .txt、.py")
        self.exclude_extension.setChecked(matching.exclude_extension)
        form.addRow(self.exclude_extension)
        self.same_extension = QCheckBox("仅匹配扩展名相同的文件")
        self.same_extension.setChecked(matching.same_extension)
        form.addRow(self.same_extension)
        layout.addLayout(form)
        self.browser = QTextBrowser()
        self.browser.setMinimumHeight(160)
        layout.addWidget(self.browser, 1)
        self.preserve = QCheckBox("保留手动配对与手动解除；所选规则仅处理其余文件")
        self.preserve.setChecked(preserve)
        layout.addWidget(self.preserve)
        threshold_form = QFormLayout()
        self.threshold = QSpinBox()
        self.threshold.setRange(50, 99)
        self.threshold.setSuffix(" %")
        self.threshold.setValue(threshold)
        threshold_form.addRow("智能识别的候选最低相似度", self.threshold)
        layout.addLayout(threshold_form)
        note = QLabel("同一匹配字段出现多份文件时，列为候选供手动配对。名称不足 N 个字符时保留未匹配。")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.mode.currentIndexChanged.connect(self.update_preview)
        self.character_count.valueChanged.connect(self.update_preview)
        self.exclude_extension.toggled.connect(self.update_preview)
        self.same_extension.toggled.connect(self.update_preview)
        self.update_preview()

    def set_options(self, matching: MatchOptions, preserve: bool, threshold: int):
        self.mode.setCurrentIndex(self.mode.findData(matching.mode))
        self.character_count.setValue(matching.character_count)
        self.exclude_extension.setChecked(matching.exclude_extension)
        self.same_extension.setChecked(matching.same_extension)
        self.preserve.setChecked(preserve)
        self.threshold.setValue(threshold)
        self.update_preview()

    def matching_options(self):
        return MatchOptions(self.mode.currentData(), self.character_count.value(), self.exclude_extension.isChecked(), self.same_extension.isChecked())

    def update_preview(self, *args):
        options = self.matching_options()
        smart = options.mode == "smart"
        self.character_count.setEnabled(options.mode in ("prefix", "suffix"))
        self.exclude_extension.setEnabled(not smart)
        self.same_extension.setEnabled(not smart)
        self.threshold.setEnabled(smart)
        text = [describe_matching(options), ""]
        if smart:
            text.append("匹配顺序：相同相对路径 → 同名 → 版本标记 → 整批数字规则。")
            if not self.rules:
                text.append("尚未检测到有多组文件共同支持的数字规则。")
            for i, rule in enumerate(self.rules, 1):
                text.append(f"\n{i}. {rule.explanation} · 支持 {rule.support} 组")
                text.extend(f"    {a}  ↔  {b}" for a, b in rule.examples)
        else:
            text += ["按下面提取的字段配对，字段唯一时自动配对。", ""]
            for label, files in (("旧版", self.old_files), ("新版", self.new_files)):
                text.append(f"{label}字段预览：")
                for file in list(files)[:5]:
                    key = selected_name_key(file, options)
                    text.append(f"  {file.name}  →  {key if key is not None else '名称不足，保留未匹配'}")
                if not files:
                    text.append("  添加文件后显示预览")
                text.append("")
        self.browser.setPlainText("\n".join(text))


class MatchSettingsDialog(QDialog):
    def __init__(self, rules, preserve: bool, threshold: int, parent=None, matching: MatchOptions = MatchOptions(), old_files=(), new_files=()):
        super().__init__(parent)
        self.setWindowTitle("命名规则与匹配设置")
        self.resize(700, 580)
        layout = QVBoxLayout(self)
        self.panel = MatchSettingsPanel(rules, preserve, threshold, self, matching, old_files, new_files)
        layout.addWidget(self.panel)
        layout.addWidget(buttons(self))
        for name in ("mode", "character_count", "exclude_extension", "same_extension", "browser", "preserve", "threshold"):
            setattr(self, name, getattr(self.panel, name))

    def matching_options(self):
        return self.panel.matching_options()


class CandidateDialog(QDialog):
    def __init__(self, pair, available, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择对应的新版文件")
        self.resize(700, 440)
        layout = QVBoxLayout(self)
        label = QLabel(f"旧版：{pair.old.relative}")
        label.setWordWrap(True)
        layout.addWidget(label)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索新版文件名")
        layout.addWidget(self.search)
        self.list = QListWidget()
        scores = {c.file.identity: c for c in pair.candidates}
        available = sorted(available, key=lambda f: (-scores[f.identity].score if f.identity in scores else 1, f.relative.casefold()))
        for file in available:
            candidate = scores.get(file.identity)
            text = f"{file.relative}    · {candidate.score:.0%} · {candidate.reason}" if candidate else file.relative
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, file)
            item.setToolTip(str(file.path))
            self.list.addItem(item)
        layout.addWidget(self.list)
        self.button_box = buttons(self)
        self.button_box.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(available))
        layout.addWidget(self.button_box)
        if available:
            self.list.setCurrentRow(0)
        self.search.textChanged.connect(self.filter)
        self.list.itemDoubleClicked.connect(lambda _: self.accept())

    def filter(self, text):
        first = None
        for i in range(self.list.count()):
            item = self.list.item(i)
            visible = text.casefold() in item.text().casefold()
            item.setHidden(not visible)
            if visible and first is None:
                first = item
        if first:
            self.list.setCurrentItem(first)
        self.button_box.button(QDialogButtonBox.StandardButton.Ok).setEnabled(first is not None)

    def selected_file(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item and not item.isHidden() else None
