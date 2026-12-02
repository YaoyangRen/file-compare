from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from .preferences import AppearanceOptions


def luminance(color: QColor) -> float:
    channels = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4 for value in (color.redF(), color.greenF(), color.blueF())]
    return sum(value * weight for value, weight in zip(channels, (.2126, .7152, .0722)))


def blend(a: str, b: str, amount: float) -> str:
    aa, bb = QColor(a), QColor(b)
    return QColor(*(round(x * (1 - amount) + y * amount) for x, y in zip(aa.getRgb()[:3], bb.getRgb()[:3]))).name()


def theme_colors(options: AppearanceOptions, system_dark: bool | None = None) -> dict[str, str]:
    if system_dark is None:
        app = QApplication.instance()
        system_dark = bool(app and app.styleHints().colorScheme() == Qt.ColorScheme.Dark)
    dark = options.theme == "dark" or (options.theme == "system" and system_dark)
    if dark:
        values = dict(background="#181c24", surface="#222833", alternate="#292f3c", border="#3a4454", text="#e3e9f2", muted="#a3afc2", disabled="#737f92", hover="#2e3747", gutter="#1c222c", line_number="#93a1b5", added="#193e30", deleted="#472832", modified="#493d24", empty="#2b313c", context="#2b313c", added_ink="#88dcb0", deleted_ink="#ff9baa", modified_ink="#f3ce80", inline="#856020", inline_ink="#fff2cc", miniature="#1e242e", miniature_text="#91a0b7")
    else:
        values = dict(background="#f4f6f9", surface="#ffffff", alternate="#f1f4f8", border="#dce3ed", text="#263247", muted="#657187", disabled="#a0a9b7", hover="#f7f9fd", gutter="#f8f9fc", line_number="#8290a5", added="#ebf7ef", deleted="#fff0f1", modified="#fff6df", empty="#f3f5f8", context="#f3f5f8", added_ink="#216a46", deleted_ink="#a13043", modified_ink="#8b620e", inline="#ffcf69", inline_ink="#473100", miniature="#f8f9fc", miniature_text="#8795aa")
    accent = options.accent.lower()
    accent_soft = blend(values["surface"], accent, .22 if dark else .11)
    # Keep links readable even when the chosen accent is very pale or very dark.
    ink = accent
    background_luminances = [luminance(QColor(value)) for value in (values["surface"], accent_soft)]
    for _ in range(24):
        current = luminance(QColor(ink))
        if all((max(current, base) + .05) / (min(current, base) + .05) >= 4.5 for base in background_luminances):
            break
        ink = blend(ink, "#ffffff" if dark else "#000000", .16)
    accent_luminance = luminance(QColor(accent))
    white_contrast = 1.05 / (accent_luminance + .05)
    black_contrast = (accent_luminance + .05) / .05
    accent_text = "#ffffff" if white_contrast >= black_contrast else "#000000"
    values.update(accent=accent, accent_ink=ink, accent_text=accent_text, accent_hover=blend(accent, "#000000" if accent_text == "#ffffff" else "#ffffff", .12), accent_soft=accent_soft)
    return values


def stylesheet(c: dict[str, str]) -> str:
    return "\n".join((
        f"QWidget {{ color:{c['text']}; }}",
        f"QMainWindow, QDialog {{ background:{c['background']}; }}",
        f"QLabel[role=muted] {{ color:{c['muted']}; background:transparent; }}",
        f"QPushButton, QToolButton {{ background:{c['surface']}; color:{c['text']}; border:1px solid {c['border']}; border-radius:5px; padding:6px 10px; min-height:19px; }}",
        f"QPushButton:hover, QToolButton:hover {{ border-color:{c['accent_ink']}; background:{c['hover']}; }}",
        f"QPushButton:disabled, QToolButton:disabled {{ color:{c['disabled']}; background:{c['background']}; border-color:{c['border']}; }}",
        f"QPushButton#primary {{ background:{c['accent']}; color:{c['accent_text']}; border-color:{c['accent']}; }}",
        f"QPushButton#primary:hover {{ background:{c['accent_hover']}; }}",
        f"QPushButton#primary:disabled {{ background:{c['accent_soft']}; color:{c['disabled']}; border-color:{c['border']}; }}",
        f"QPushButton:checked {{ border:2px solid {c['accent_ink']}; background:{c['accent_soft']}; }}",
        f"QFrame#ruleBanner {{ background:{c['accent_soft']}; border-radius:6px; }}",
        f"QFrame#ruleBanner QLabel {{ color:{c['accent_ink']}; }}",
        f"QFrame#fileHeading {{ background:{c['surface']}; border-bottom:1px solid {c['border']}; }}",
        f"QLabel#diffSummary {{ background:{c['background']}; border-top:1px solid {c['border']}; border-bottom:1px solid {c['border']}; }}",
        f"QTableView, QTextBrowser {{ background:{c['surface']}; color:{c['text']}; border:1px solid {c['border']}; border-radius:5px; outline:0; selection-background-color:{c['accent_soft']}; selection-color:{c['text']}; }}",
        f"QPlainTextEdit {{ background:{c['surface']}; color:{c['text']}; selection-background-color:{c['accent_soft']}; selection-color:{c['text']}; }}",
        f"QTableView::item {{ padding:5px 8px; border-bottom:1px solid {c['background']}; }}",
        f"QTableView::item:hover {{ background:{c['hover']}; }}",
        f"QHeaderView::section {{ background:{c['alternate']}; color:{c['muted']}; border:0; border-bottom:1px solid {c['border']}; padding:10px 8px; }}",
        f"QLineEdit, QComboBox, QSpinBox {{ background:{c['surface']}; color:{c['text']}; border:1px solid {c['border']}; border-radius:4px; padding:5px 7px; }}",
        f"QComboBox QAbstractItemView {{ background:{c['surface']}; color:{c['text']}; selection-background-color:{c['accent_soft']}; selection-color:{c['text']}; }}",
        f"QCheckBox {{ spacing:6px; color:{c['text']}; }}",
        f"QCheckBox:disabled, QLabel:disabled, QSpinBox:disabled, QComboBox:disabled {{ color:{c['disabled']}; }}",
        f"QStatusBar {{ background:{c['surface']}; border-top:1px solid {c['border']}; }}",
        "QStatusBar::item { border:0; }",
        f"QSplitter::handle {{ background:{c['border']}; width:2px; }}",
        f"QProgressBar {{ border:0; background:{c['alternate']}; border-radius:3px; text-align:center; min-height:16px; }}",
        f"QProgressBar::chunk {{ background:{c['accent']}; border-radius:3px; }}",
        f"QMenu, QToolTip {{ background:{c['surface']}; color:{c['text']}; border:1px solid {c['border']}; }}",
        "QMenu::item { padding:7px 20px; }",
        f"QMenu::item:selected {{ background:{c['accent_soft']}; }}",
        f"QTabWidget::pane {{ background:{c['surface']}; border:1px solid {c['border']}; border-radius:5px; }}",
        f"QTabBar::tab {{ background:{c['alternate']}; color:{c['muted']}; padding:10px 18px; border:1px solid {c['border']}; }}",
        f"QTabBar::tab:selected {{ background:{c['surface']}; color:{c['accent_ink']}; border-bottom:2px solid {c['accent_ink']}; }}",
        "QScrollArea { background:transparent; border:0; }",
    ))


class ThemeManager(QObject):
    changed = Signal()

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.options = AppearanceOptions()
        self.colors = theme_colors(self.options)
        app.setStyle("Fusion")
        app.setFont(QFont("Microsoft YaHei UI", 10))
        app.styleHints().colorSchemeChanged.connect(self.system_theme_changed)

    def system_theme_changed(self, _scheme):
        if self.options.theme == "system":
            self.apply(self.options, force=True)

    def apply(self, options: AppearanceOptions, force=False):
        previous = self.options
        self.options = options
        if (options.theme, options.accent) == (previous.theme, previous.accent) and self.app.styleSheet() and not force:
            return
        self.colors = c = theme_colors(options)
        palette = QPalette()
        for role, key in ((QPalette.ColorRole.Window, "background"), (QPalette.ColorRole.Base, "surface"), (QPalette.ColorRole.AlternateBase, "alternate"), (QPalette.ColorRole.Text, "text"), (QPalette.ColorRole.WindowText, "text"), (QPalette.ColorRole.Button, "surface"), (QPalette.ColorRole.ButtonText, "text"), (QPalette.ColorRole.Highlight, "accent_soft"), (QPalette.ColorRole.HighlightedText, "text"), (QPalette.ColorRole.ToolTipBase, "surface"), (QPalette.ColorRole.ToolTipText, "text"), (QPalette.ColorRole.Link, "accent_ink"), (QPalette.ColorRole.PlaceholderText, "muted")):
            palette.setColor(role, QColor(c[key]))
        for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
            palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(c["disabled"]))
        self.app.setPalette(palette)
        self.app.setStyleSheet(stylesheet(c))
        self.changed.emit()


def theme_manager() -> ThemeManager:
    app = QApplication.instance()
    if app is None:
        raise RuntimeError("请先创建应用")
    if not hasattr(app, "_filecompare_theme"):
        app._filecompare_theme = ThemeManager(app)
    return app._filecompare_theme


def colors() -> dict[str, str]:
    app = QApplication.instance()
    manager = getattr(app, "_filecompare_theme", None)
    return manager.colors if manager else theme_colors(AppearanceOptions(), system_dark=False)
