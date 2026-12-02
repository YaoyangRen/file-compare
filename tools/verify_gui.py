"""Exercise the real Qt windows without opening desktop windows."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QFontDatabase, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from filecompare.dialogs import MatchSettingsDialog
from filecompare.domain import FileEntry, PairItem
from filecompare.windows import MainWindow
from main import configure


def wait_for(app, condition, timeout=20):
    start = time.monotonic()
    while not condition():
        app.processEvents()
        QTest.qWait(15)
        if time.monotonic() - start > timeout:
            raise AssertionError("GUI task timed out")
    app.processEvents()


def run():
    errors = []
    sys.excepthook = lambda kind, value, tb: errors.append("".join(traceback.format_exception(kind, value, tb)))
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    # The offscreen Qt platform does not enumerate installed Windows fonts.
    for font in ("msyh.ttc", "consola.ttf"):
        QFontDatabase.addApplicationFont(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / font))
    configure(app)
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="filecompare-qa-") as folder:
        temp = Path(folder)
        window = MainWindow(QSettings(str(temp / "settings.ini"), QSettings.Format.IniFormat))
        window.show()
        app.processEvents()
        window.add_paths("old", [str(ROOT / "examples" / "old")])
        window.add_paths("new", [str(ROOT / "examples" / "new")])
        assert len(window.model.rows) == 5
        assert sum(bool(row.old and row.new) for row in window.model.rows) == 3
        old_order = [row.old for row in window.model.rows]
        new_order = [row.new for row in window.model.rows]
        paired_indices = [i for i,r in enumerate(window.model.rows) if r.old and r.new]
        first, second = paired_indices[:2]
        # Real button clicks and table-cell selection, including undo.
        left = window.proxy.mapFromSource(window.model.index(first, 1))
        right = window.proxy.mapFromSource(window.model.index(second, 2))
        QTest.mouseClick(window.table.viewport(), Qt.MouseButton.LeftButton, pos=window.table.visualRect(left).center())
        QTest.mouseClick(window.table.viewport(), Qt.MouseButton.LeftButton, pos=window.table.visualRect(right).center())
        assert window.pair_button.isEnabled()
        QTest.mouseClick(window.pair_button, Qt.MouseButton.LeftButton)
        assert window.model.rows[first].new is new_order[second]
        QTest.mouseClick(window.undo_button, Qt.MouseButton.LeftButton)
        assert [row.new for row in window.model.rows] == new_order
        window.model.move_file("new", first, second)
        window.auto_match()
        assert [row.old for row in window.model.rows] == old_order
        assert window.model.rows[second].new is new_order[first]
        window.model.undo()
        window.model.undo()
        # Explicit selection drives the actual main-window pairing immediately.
        window.match_mode.setCurrentIndex(window.match_mode.findData("prefix"))
        assert any(row.source == "规则冲突" for row in window.model.rows)
        window.match_mode.setCurrentIndex(window.match_mode.findData("suffix"))
        assert window.match_options.mode == "suffix" and window.match_options.character_count == 3
        assert sum(bool(row.old and row.new) for row in window.model.rows) == 3
        assert next(row for row in window.model.rows if row.old and row.old.name == "xxx04_001.txt").match_key == "001"
        preview = MatchSettingsDialog(window.rules, True, 85, window, matching=window.match_options, old_files=[r.old for r in window.model.rows if r.old], new_files=[r.new for r in window.model.rows if r.new])
        preview.show()
        app.processEvents()
        assert "→  001" in preview.browser.toPlainText()
        preview.character_count.setValue(4)
        assert "→  _001" in preview.browser.toPlainText()
        preview.grab().save(str(artifacts / "matching-settings.png"))
        preview.reject()
        preview.deleteLater()
        QTest.mouseClick(window.compare_button, Qt.MouseButton.LeftButton)
        wait_for(app, lambda: window.worker is None)
        assert all(row.result and not row.error for row in window.model.rows)
        window.grab().save(str(artifacts / "main-window.png"))
        example_index = next(i for i,r in enumerate(window.model.rows) if r.old and r.old.name == 'xxx04_001.txt')
        window.open_detail(example_index)
        detail = window.windows[-1]
        wait_for(app, lambda: detail.worker is None)
        assert detail.result and detail.result.detailed
        assert len(detail.editors["old"].rows) == len(detail.editors["new"].rows)
        detail.grab().save(str(artifacts / "difference-window.png"))
        if detail.result.hunks > 1:
            QTest.mouseClick(detail.next_change, Qt.MouseButton.LeftButton)
            assert detail.change_index == 1
        detail.only_changes.setChecked(True)
        assert detail.visible_rows
        window.open_detail(first)
        other = window.windows[-1]
        wait_for(app, lambda: other.worker is None)
        assert other is not detail
        detail.close()
        other.close()
        app.processEvents()
        # A corrupt file must not stop the remaining batch.
        binary = temp / "binary.txt"
        binary.write_bytes(b"\x00\x01\x02")
        window.model.set_rows([r.clone() for r in window.model.rows] + [PairItem(FileEntry.from_path(binary), None)])
        window.start_compare()
        wait_for(app, lambda: window.worker is None)
        assert sum(bool(row.error) for row in window.model.rows) == 1
        assert sum(row.result is not None for row in window.model.rows) == 5
        # Target workload: 20 pairs of roughly 100 KB, read and compared in the worker.
        rows = []
        for i in range(20):
            old_file, new_file = temp / f"old_{i}.txt", temp / f"new_{i}.txt"
            lines = [f"setting_{n:04d} = {n:08d}\n" for n in range(4300)]
            old_file.write_bytes("".join(lines).encode())
            lines[2100] = "setting_2100 = changed\n"
            if i == 0:
                lines.insert(1200, "new_feature = true\n")
                del lines[3400]
            new_file.write_bytes("".join(lines).encode())
            rows.append(PairItem(FileEntry.from_path(old_file), FileEntry.from_path(new_file)))
        window.model.set_rows(rows)
        start = time.monotonic()
        window.start_compare()
        wait_for(app, lambda: window.worker is None, timeout=30)
        elapsed = time.monotonic() - start
        assert all(r.result and r.result.modified == 1 for r in window.model.rows)
        window.open_detail(0)
        long_detail = window.windows[-1]
        wait_for(app, lambda: long_detail.worker is None)
        app.processEvents()
        editor, other_editor = long_detail.editors["old"], long_detail.editors["new"]
        miniature = editor.minimap
        assert miniature.isVisible() and miniature.width() == miniature.WIDTH
        scrollbar_x = editor.verticalScrollBar().mapTo(editor, QPoint(0, 0)).x()
        assert miniature.geometry().left() > editor.viewport().geometry().right()
        assert miniature.geometry().right() < scrollbar_x
        cursor_before = editor.textCursor().position()
        QTest.mouseClick(miniature, Qt.MouseButton.LeftButton, pos=QPoint(30, int(miniature.height() * .85)))
        app.processEvents()
        assert editor.verticalScrollBar().value() > editor.verticalScrollBar().maximum() * .7
        assert editor.verticalScrollBar().value() == other_editor.verticalScrollBar().value()
        assert editor.textCursor().position() == cursor_before
        current = miniature.viewport_rectangle().center().toPoint()
        value = editor.verticalScrollBar().value()
        QTest.mousePress(miniature, Qt.MouseButton.LeftButton, pos=current)
        QTest.mouseMove(miniature, QPoint(current.x(), max(1, current.y() - 150)))
        QTest.mouseRelease(miniature, Qt.MouseButton.LeftButton, pos=QPoint(current.x(), max(1, current.y() - 150)))
        app.processEvents()
        assert editor.verticalScrollBar().value() < value
        value = editor.verticalScrollBar().value()
        local = QPointF(30, 30)
        wheel = QWheelEvent(local, QPointF(miniature.mapToGlobal(QPoint(30, 30))), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(miniature, wheel)
        assert editor.verticalScrollBar().value() < value
        assert editor.verticalScrollBar().value() == other_editor.verticalScrollBar().value()
        width = editor.viewport().width()
        long_detail.minimap_toggle.setChecked(False)
        app.processEvents()
        assert not miniature.isVisible() and editor.viewport().width() > width
        long_detail.minimap_toggle.setChecked(True)
        long_detail.resize(1000, 640)
        app.processEvents()
        assert miniature.isVisible() and not miniature.viewport_rectangle().isEmpty()
        long_detail.grab().save(str(artifacts / "difference-minimap-long.png"))
        long_detail.close()
        app.processEvents()
        # Closing an active batch requests cancellation and waits for its thread.
        window.start_compare()
        window.close()
        wait_for(app, lambda: window.worker is None and not window.isVisible())
        restored = MainWindow(QSettings(str(temp / "settings.ini"), QSettings.Format.IniFormat))
        assert restored.match_options.mode == "suffix" and restored.match_options.character_count == 3
        restored.close()
        assert not errors, "\n".join(errors)
        print(f"GUI verified: selectable rules, live preview, persistence, manual preservation, minimap click/drag/wheel, synchronized scrolling, resize/toggle, batch and close cancellation; 20 x ~100KB pairs in {elapsed:.2f}s")
    app.processEvents()


if __name__ == "__main__":
    run()
