from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QStandardPaths
from PySide6.QtGui import QColor, QFont, QIcon, QPalette
from PySide6.QtWidgets import QApplication, QMessageBox

from filecompare.windows import MainWindow

STYLE = """
QMainWindow { background:#f4f6f9; }
QLabel { color:#263247; }
QLabel[role="muted"] { color:#6d7a8e; }
QPushButton, QToolButton { background:#ffffff; color:#263247; border:1px solid #dce3ed; border-radius:5px; padding:6px 10px; min-height:19px; }
QPushButton:hover, QToolButton:hover { border-color:#8caeea; background:#f8faff; }
QPushButton:disabled, QToolButton:disabled { color:#a0a9b7; background:#f4f6f9; border-color:#e3e7ed; }
QPushButton#primary { background:#245edb; color:white; border-color:#245edb; }
QPushButton#primary:hover { background:#194dbb; }
QPushButton#primary:disabled { background:#b6c8ed; border-color:#b6c8ed; color:#f3f6fc; }
QFrame#ruleBanner { background:#eaf1ff; border-radius:6px; }
QFrame#ruleBanner QLabel { color:#315a9d; }
QFrame#fileHeading { background:#ffffff; border-bottom:1px solid #e1e6ed; }
QLabel#diffSummary { background:#f4f6f9; border-top:1px solid #e1e6ed; border-bottom:1px solid #e1e6ed; }
QTableView { background:#ffffff; color:#263247; border:1px solid #dce3ed; border-radius:5px; outline:0; }
QTableView::item { padding:5px 8px; border-bottom:1px solid #edf0f5; }
QTableView::item:hover { background:#f7f9fd; }
QHeaderView::section { background:#f1f4f8; color:#657187; border:0; border-bottom:1px solid #dce3ed; padding:10px 8px; }
QLineEdit, QComboBox, QSpinBox { background:#ffffff; color:#263247; border:1px solid #dce3ed; border-radius:4px; padding:5px 7px; }
QCheckBox { spacing:6px; color:#526179; }
QStatusBar { background:#ffffff; border-top:1px solid #e1e6ed; }
QStatusBar::item { border:0; }
QSplitter::handle { background:#e2e7ef; width:2px; }
QProgressBar { border:0; background:#e6ebf3; border-radius:3px; text-align:center; min-height:16px; }
QProgressBar::chunk { background:#7fa4eb; border-radius:3px; }
QMenu { background:#ffffff; color:#263247; border:1px solid #dce3ed; }
QMenu::item { padding:7px 20px; }
QMenu::item:selected { background:#eaf1ff; }
QToolTip { background:#ffffff; color:#263247; border:1px solid #dce3ed; }
"""


def configure(app):
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    palette = QPalette()
    for role, value in ((QPalette.ColorRole.Window, "#f4f6f9"), (QPalette.ColorRole.Base, "#ffffff"), (QPalette.ColorRole.AlternateBase, "#f5f7fa"), (QPalette.ColorRole.Text, "#263247"), (QPalette.ColorRole.WindowText, "#263247"), (QPalette.ColorRole.Button, "#ffffff"), (QPalette.ColorRole.ButtonText, "#263247"), (QPalette.ColorRole.Highlight, "#d2e1ff"), (QPalette.ColorRole.HighlightedText, "#1e3f75")):
        palette.setColor(role, QColor(value))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)


def main():
    QCoreApplication.setOrganizationName("LocalTools")
    QCoreApplication.setApplicationName("FileCompare")
    app = QApplication(sys.argv)
    configure(app)
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "assets" / "app.ico")))
    def exception_hook(kind, value, tb):
        text = "".join(traceback.format_exception(kind, value, tb))
        try:
            folder = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "error.log").write_text(text, encoding="utf-8")
        except OSError:
            pass
        message = QMessageBox(QMessageBox.Icon.Critical, "操作未能完成", str(value))
        message.setDetailedText(text)
        message.exec()
    sys.excepthook = exception_hook
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
