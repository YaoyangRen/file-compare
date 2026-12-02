from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSettings, QStandardPaths
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from filecompare.windows import MainWindow
from filecompare.preferences import load_appearance
from filecompare.theme import theme_manager


def configure(app):
    theme_manager().apply(load_appearance(QSettings()))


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
