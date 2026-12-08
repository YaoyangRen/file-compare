from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSettings, QStandardPaths, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from filecompare.windows import MainWindow
from filecompare.preferences import load_appearance
from filecompare.theme import theme_manager
from filecompare.shell_requests import InstanceBroker, ShellRequestController, parse_launch_request


def configure(app):
    theme_manager().apply(load_appearance(QSettings()))


def main():
    request = parse_launch_request(sys.argv[1:])
    QCoreApplication.setOrganizationName("LocalTools")
    QCoreApplication.setApplicationName("FileCompare")
    app = QApplication([sys.argv[0]])
    broker = InstanceBroker(parent=app)
    try:
        if not broker.start_or_forward(request):
            return 0
    except OSError as error:
        QMessageBox.warning(None, "文件未能打开", str(error))
        return 1
    app.aboutToQuit.connect(broker.close)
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
    shell = ShellRequestController(window)
    broker.requested.connect(shell.receive)
    window.show()
    QTimer.singleShot(0, lambda: shell.receive(request))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
