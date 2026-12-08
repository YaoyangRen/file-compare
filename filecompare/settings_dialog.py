from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QSpinBox, QTabWidget, QTextBrowser, QVBoxLayout, QWidget

from .dialogs import CompareOptionsPanel, MatchSettingsPanel
from .preferences import AppearanceOptions, SettingsSnapshot
from .theme import theme_colors
from .shell_integration import ExplorerIntegration


class IntegrationPanel(QWidget):
    def __init__(self, parent=None, integration=None):
        super().__init__(parent)
        self.integration = integration or ExplorerIntegration()
        layout = QVBoxLayout(self)
        title = QLabel("Windows 右键菜单")
        title.setStyleSheet("font-size:15px; font-weight:600;")
        layout.addWidget(title)
        note = QLabel("鼠标右键点击旧版文件或文件夹，选择“文件比较：选为旧版”；再右键对应的新版，选择“文件比较：作为新版比较”。")
        note.setWordWrap(True)
        layout.addWidget(note)
        sendto = QLabel("一次选中两个文件：鼠标右键 → 文件比较：比较选中文件，直接打开差异窗口。选择更多文件时加入旧版列表。也支持“发送到 → LocalTools 文件比较”。")
        sendto.setWordWrap(True)
        layout.addWidget(sendto)
        windows11 = QLabel("Windows 11 可在“显示更多选项”中找到这些入口。")
        windows11.setWordWrap(True)
        windows11.setProperty("role", "muted")
        layout.addWidget(windows11)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setContentsMargins(0, 18, 0, 0)
        layout.addWidget(self.status_label)
        self.location_label = QLabel()
        self.location_label.setWordWrap(True)
        self.location_label.setProperty("role", "muted")
        layout.addWidget(self.location_label)
        actions = QHBoxLayout()
        self.install_button = QPushButton("添加 / 更新右键菜单")
        self.install_button.setObjectName("primary")
        self.install_button.clicked.connect(self.install)
        self.remove_button = QPushButton("移除右键菜单")
        self.remove_button.clicked.connect(self.uninstall)
        actions.addWidget(self.install_button)
        actions.addWidget(self.remove_button)
        actions.addStretch()
        layout.addLayout(actions)
        hint = QLabel("仅对当前 Windows 用户生效，不需要管理员权限。程序会保存在本机固定位置，移动下载文件后右键入口仍可使用。此页的添加和移除操作立即生效。")
        hint.setWordWrap(True)
        hint.setProperty("role", "muted")
        layout.addWidget(hint)
        layout.addStretch()
        self.refresh()

    def refresh(self):
        try:
            status = self.integration.status()
        except OSError as error:
            self.status_label.setText(f"暂时无法读取菜单状态：{error}")
            return
        self.status_label.setText("状态：已添加" if status.installed else "状态：需要更新，请点击下方按钮" if status.present else "状态：尚未添加" if status.available else "当前系统不支持 Windows 右键菜单")
        self.location_label.setText("程序位置：" + status.executable if status.executable else "")
        self.install_button.setEnabled(status.available)
        self.remove_button.setEnabled(status.available and status.present)

    def install(self):
        self.install_button.setEnabled(False)
        try:
            self.integration.install()
        except (OSError, TimeoutError) as error:
            QMessageBox.warning(self, "未能添加右键菜单", str(error))
        self.refresh()

    def uninstall(self):
        try:
            self.integration.uninstall()
        except OSError as error:
            QMessageBox.warning(self, "未能移除右键菜单", str(error))
        self.refresh()


class AppearancePanel(QWidget):
    def __init__(self, options: AppearanceOptions, parent=None):
        super().__init__(parent)
        self.accent = options.accent
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(14)
        self.theme = QComboBox()
        for label, value in (("浅色", "light"), ("深色", "dark"), ("跟随系统", "system")):
            self.theme.addItem(label, value)
        form.addRow("界面主题", self.theme)
        row = QHBoxLayout()
        self.color_group = QButtonGroup(self)
        self.color_group.setExclusive(True)
        self.swatches = {}
        for label, color in (("蓝色", "#245edb"), ("青色", "#008577"), ("紫色", "#8054c7"), ("橙色", "#c56820"), ("玫红", "#b83e70")):
            swatch = QPushButton(label)
            swatch.setCheckable(True)
            swatch.setAccessibleName(label + "强调色")
            swatch.setStyleSheet(f"QPushButton {{ border-bottom:4px solid {color}; padding:5px 8px; }}")
            swatch.clicked.connect(lambda _checked=False, value=color: self.choose_accent(value))
            self.color_group.addButton(swatch)
            self.swatches[color] = swatch
            row.addWidget(swatch)
        custom = QPushButton("自选颜色…")
        custom.clicked.connect(self.pick_accent)
        row.addWidget(custom)
        form.addRow("强调色", row)
        self.color_value = QLabel()
        self.color_value.setProperty("role", "muted")
        form.addRow("当前颜色", self.color_value)
        self.font_size = QSpinBox()
        self.font_size.setRange(8, 24)
        self.font_size.setSuffix(" 磅")
        form.addRow("比较正文字号", self.font_size)
        self.minimap = QCheckBox("在两侧滚动条旁显示代码缩略图")
        form.addRow(self.minimap)
        layout.addLayout(form)
        title = QLabel("效果预览")
        title.setContentsMargins(0, 14, 0, 0)
        layout.addWidget(title)
        self.preview = QTextBrowser()
        self.preview.setMinimumHeight(220)
        self.preview.setMaximumHeight(280)
        layout.addWidget(self.preview)
        note = QLabel("点击“应用”或“保存”后，主题和阅读设置会更新到主界面与已打开的差异窗口。")
        note.setProperty("role", "muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()
        self.theme.currentIndexChanged.connect(self.update_preview)
        self.font_size.valueChanged.connect(self.update_preview)
        QApplication.instance().styleHints().colorSchemeChanged.connect(self.update_preview)
        self.set_options(options)

    def options(self) -> AppearanceOptions:
        return AppearanceOptions(self.theme.currentData(), self.accent, self.font_size.value(), self.minimap.isChecked())

    def set_options(self, options: AppearanceOptions):
        self.theme.setCurrentIndex(self.theme.findData(options.theme))
        self.font_size.setValue(options.font_size)
        self.minimap.setChecked(options.minimap_visible)
        self.choose_accent(options.accent)

    def choose_accent(self, color: str):
        self.accent = color.lower()
        self.color_group.setExclusive(False)
        for value, button in self.swatches.items():
            button.setChecked(value == self.accent)
        self.color_group.setExclusive(True)
        self.color_value.setText(self.accent.upper())
        self.update_preview()

    def pick_accent(self):
        color = QColorDialog.getColor(QColor(self.accent), self, "选择强调色")
        if color.isValid():
            self.choose_accent(color.name())

    def update_preview(self, *args):
        c = theme_colors(self.options())
        size = self.font_size.value()
        self.preview.setStyleSheet(f"QTextBrowser {{ background:{c['surface']}; color:{c['text']}; border:1px solid {c['border']}; padding:12px; }}")
        self.preview.setHtml(f"""<div style="color:{c['text']}; font-family:'Microsoft YaHei UI';">
<p style="color:{c['accent_ink']}; font-size:12pt;"><b>文件比较 · 主题预览</b></p>
<p style="color:{c['muted']};">黄色为修改，绿色为新增，红色为删除</p>
<table width="100%" cellspacing="0" cellpadding="6" style="font-family:Consolas; font-size:{size}pt;">
<tr><td> 1　[parameters]</td></tr>
<tr bgcolor="{c['modified']}"><td> 2　timeout = <span style="background:{c['inline']};color:{c['inline_ink']};">30</span></td></tr>
<tr bgcolor="{c['added']}"><td> 3　new_feature = true</td></tr>
<tr bgcolor="{c['deleted']}"><td> 4　legacy_mode = true</td></tr>
</table></div>""")


class SettingsDialog(QDialog):
    applied = Signal(object)

    def __init__(self, snapshot: SettingsSnapshot, rules=(), old_files=(), new_files=(), parent=None, page="matching"):
        super().__init__(parent)
        self.setWindowTitle("软件设置")
        self.resize(820, 740)
        self.setMinimumSize(700, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        title = QLabel("软件设置")
        title.setStyleSheet("font-size:18px; font-weight:600;")
        layout.addWidget(title)
        note = QLabel("设置会保存在本机，下次启动时继续使用。")
        note.setProperty("role", "muted")
        layout.addWidget(note)
        self.tabs = QTabWidget()
        self.matching = MatchSettingsPanel(rules, snapshot.preserve_manual, snapshot.threshold, matching=snapshot.matching, old_files=old_files, new_files=new_files)
        self.auto_match_import = QCheckBox("添加文件后自动匹配")
        self.auto_match_import.setChecked(snapshot.auto_match_import)
        self.matching.layout().insertWidget(0, self.auto_match_import)
        self.comparison = CompareOptionsPanel(snapshot.comparison)
        comparison_note = QLabel("修改这些选项会清除配对列表中的旧比较结果，请重新比较。已打开的差异窗口保留各自的比较选项。")
        comparison_note.setWordWrap(True)
        comparison_note.setProperty("role", "muted")
        self.comparison.layout().insertWidget(0, comparison_note)
        self.appearance = AppearancePanel(snapshot.appearance)
        self.integration = IntegrationPanel()
        self.pages = {}
        for key, label, widget in (("matching", "文件匹配", self.matching), ("comparison", "比较选项", self.comparison), ("appearance", "外观与阅读", self.appearance), ("integration", "系统集成", self.integration)):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QScrollArea.Shape.NoFrame)
            area.setWidget(widget)
            self.pages[key] = self.tabs.addTab(area, label)
        self.tabs.setCurrentIndex(self.pages.get(page, 0))
        self.tabs.currentChanged.connect(lambda index: self.reset_button.setEnabled(index != self.pages["integration"]))
        layout.addWidget(self.tabs, 1)
        footer = QHBoxLayout()
        self.reset_button = QPushButton("恢复本页默认")
        self.reset_button.setEnabled(self.tabs.currentIndex() != self.pages["integration"])
        self.reset_button.clicked.connect(self.reset_page)
        footer.addWidget(self.reset_button)
        footer.addStretch()
        self.button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        self.button_box.button(QDialogButtonBox.StandardButton.Save).setText("保存")
        self.button_box.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        self.button_box.button(QDialogButtonBox.StandardButton.Apply).setText("应用")
        self.button_box.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        self.button_box.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.apply)
        footer.addWidget(self.button_box)
        layout.addLayout(footer)

    def snapshot(self) -> SettingsSnapshot:
        return SettingsSnapshot(self.matching.matching_options(), self.comparison.options(), self.appearance.options(), self.matching.preserve.isChecked(), self.matching.threshold.value(), self.auto_match_import.isChecked())

    def reset_page(self):
        defaults = SettingsSnapshot()
        current = self.tabs.currentIndex()
        if current == self.pages["matching"]:
            self.matching.set_options(defaults.matching, defaults.preserve_manual, defaults.threshold)
            self.auto_match_import.setChecked(defaults.auto_match_import)
        elif current == self.pages["comparison"]:
            self.comparison.set_options(defaults.comparison)
        elif current == self.pages["appearance"]:
            self.appearance.set_options(defaults.appearance)

    def apply(self):
        self.applied.emit(self.snapshot())

    def accept(self):
        self.apply()
        super().accept()
