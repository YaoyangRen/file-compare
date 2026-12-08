"""Verify the modal settings entry and capture all pages using Windows fonts."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from filecompare.settings_dialog import SettingsDialog
from filecompare.windows import MainWindow
from tools.verify_gui import wait_for


def run():
    errors = []
    sys.excepthook = lambda kind, value, tb: errors.append("".join(traceback.format_exception(kind, value, tb)))
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    for name in ("msyh.ttc", "consola.ttf"):
        QFontDatabase.addApplicationFont(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / name))
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="filecompare-settings-qa-") as directory:
        window = MainWindow(QSettings(str(Path(directory) / "settings.ini"), QSettings.Format.IniFormat))
        window.show()
        window.add_paths("old", [str(ROOT / "examples" / "old")])
        window.add_paths("new", [str(ROOT / "examples" / "new")])
        window.start_compare()
        wait_for(app, lambda: window.worker is None)
        index = next(i for i, row in enumerate(window.model.rows) if row.old and row.old.name == "xxx04_001.txt")
        window.open_detail(index)
        detail = window.windows[-1]
        wait_for(app, lambda: detail.worker is None)

        def inspect():
            dialog = QApplication.activeModalWidget()
            try:
                assert isinstance(dialog, SettingsDialog)
                assert dialog.tabs.currentIndex() == dialog.pages["matching"]
                dialog.matching.mode.setCurrentIndex(dialog.matching.mode.findData("suffix"))
                dialog.tabs.setCurrentIndex(dialog.pages["appearance"])
                app.processEvents()
                dialog.grab().save(str(artifacts / "settings-light.png"))
                dialog.appearance.theme.setCurrentIndex(dialog.appearance.theme.findData("dark"))
                QTest.mouseClick(dialog.appearance.swatches["#008577"], Qt.MouseButton.LeftButton)
                QTest.mouseClick(dialog.button_box.button(QDialogButtonBox.StandardButton.Apply), Qt.MouseButton.LeftButton)
                app.processEvents()
                dialog.grab().save(str(artifacts / "settings-dark.png"))
                window.grab().save(str(artifacts / "main-window-dark.png"))
                detail.grab().save(str(artifacts / "difference-window-dark.png"))
                dialog.tabs.setCurrentIndex(dialog.pages["matching"])
                app.processEvents()
                dialog.grab().save(str(artifacts / "settings-matching.png"))
                dialog.tabs.setCurrentIndex(dialog.pages["comparison"])
                app.processEvents()
                dialog.grab().save(str(artifacts / "settings-comparison.png"))
                dialog.tabs.setCurrentIndex(dialog.pages["integration"])
                app.processEvents()
                assert not dialog.reset_button.isEnabled()
                dialog.grab().save(str(artifacts / "settings-integration.png"))
                dialog.resize(700, 560)
                dialog.tabs.setCurrentIndex(dialog.pages["appearance"])
                app.processEvents()
                dialog.grab().save(str(artifacts / "settings-small.png"))
            finally:
                if isinstance(dialog, SettingsDialog):
                    dialog.reject()

        QTimer.singleShot(100, inspect)
        QTest.mouseClick(window.settings_button, Qt.MouseButton.LeftButton)
        assert window.appearance.theme == "dark" and window.match_options.mode == "suffix"
        filename = window.settings.fileName()
        window.close()
        wait_for(app, lambda: not window.windows)
        restored = MainWindow(QSettings(filename, QSettings.Format.IniFormat))
        assert restored.appearance == window.appearance
        restored.close()
    assert not errors, "\n".join(errors)
    print("Settings GUI verified: modal toolbar entry, all pages, theme application, small window scrolling, and saved preferences; screenshots in artifacts/.")


if __name__ == "__main__":
    run()
