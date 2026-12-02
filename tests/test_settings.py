import json
import os
import sys
import time
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from filecompare.domain import FileEntry, MatchOptions, PairItem
from filecompare.preferences import AppearanceOptions, load_appearance
from filecompare.settings_dialog import SettingsDialog
from filecompare.theme import luminance, theme_colors, theme_manager
from filecompare.windows import MainWindow


def wait_for(app, condition):
    start = time.monotonic()
    while not condition():
        app.processEvents()
        QTest.qWait(10)
        assert time.monotonic() - start < 10, "Qt operation timed out"
    app.processEvents()


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    yield app


@pytest.fixture
def window(qt_app, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda kind, value, tb: errors.append(str(value)))
    main = MainWindow(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    main.show()
    qt_app.processEvents()
    yield main
    main.close()
    wait_for(qt_app, lambda: main.worker is None and all(w.worker is None for w in main.windows))
    main.close()
    main.deleteLater()
    qt_app.processEvents()
    assert not errors


def make_pair(tmp_path, window):
    old, new = tmp_path / "before.inp", tmp_path / "after.inp"
    text = "".join(f"setting_{i} = {i}\n" for i in range(200))
    old.write_text(text, encoding="utf-8")
    new.write_text(text.replace("setting_100 = 100", "setting_100 = 200"), encoding="utf-8")
    window.model.set_rows([PairItem(FileEntry.from_path(old), FileEntry.from_path(new), "手动", manual=True)])
    window.start_compare()
    wait_for(QApplication.instance(), lambda: window.worker is None)


def dialog_for(window, page="matching"):
    dialog = SettingsDialog(window.current_settings(), window.rules, [r.old for r in window.model.rows if r.old], [r.new for r in window.model.rows if r.new], window, page)
    dialog.applied.connect(window.apply_settings)
    dialog.show()
    QApplication.processEvents()
    return dialog


def test_legacy_minimap_setting_migrates_and_invalid_settings_fall_back(tmp_path):
    settings = QSettings(str(tmp_path / "legacy.ini"), QSettings.Format.IniFormat)
    settings.setValue("minimap_visible", False)
    assert not load_appearance(settings).minimap_visible
    settings.setValue("appearance", json.dumps({"theme": "dark", "accent": "#008577", "font_size": 13, "minimap_visible": True}))
    assert load_appearance(settings) == AppearanceOptions("dark", "#008577", 13, True)
    for value in ("invalid json", "null", '{"font_size":999}', '{"accent":"invalid"}'):
        settings.setValue("appearance", value)
        assert load_appearance(settings) == AppearanceOptions()


@pytest.mark.parametrize("mode", ("light", "dark"))
@pytest.mark.parametrize("accent", ("#000000", "#ffffff", "#245edb", "#008577", "#ffff00"))
def test_custom_colors_keep_button_and_link_text_readable(mode, accent):
    c = theme_colors(AppearanceOptions(mode, accent), system_dark=False)
    for foreground, background in (("accent_ink", "surface"), ("accent_ink", "accent_soft"), ("accent_text", "accent"), ("accent_text", "accent_hover")):
        dark, light = sorted((luminance(QColor(c[foreground])), luminance(QColor(c[background]))))
        assert (light + .05) / (dark + .05) >= 4.5


def test_system_theme_tracks_both_system_color_schemes():
    options = AppearanceOptions(theme="system")
    assert theme_colors(options, system_dark=False)["surface"] == theme_colors(AppearanceOptions(theme="light"))["surface"]
    assert theme_colors(options, system_dark=True)["surface"] == theme_colors(AppearanceOptions(theme="dark"))["surface"]


def test_cancel_discards_pending_settings(window):
    before = window.current_settings()
    dialog = dialog_for(window, "appearance")
    dialog.appearance.theme.setCurrentIndex(dialog.appearance.theme.findData("dark"))
    dialog.appearance.choose_accent("#008577")
    dialog.matching.mode.setCurrentIndex(dialog.matching.mode.findData("suffix"))
    dialog.reject()
    assert window.current_settings() == before
    assert theme_manager().options == before.appearance


def test_apply_updates_open_windows_without_losing_results_or_cursor(window, qt_app, tmp_path):
    make_pair(tmp_path, window)
    window.open_detail(0)
    first = window.windows[-1]
    window.open_detail(0)
    second = window.windows[-1]
    wait_for(qt_app, lambda: not first.worker and not second.worker)
    result = window.model.rows[0].result
    uid = window.model.rows[0].uid
    editor = first.editors["old"]
    cursor = editor.textCursor()
    cursor.setPosition(20)
    cursor.setPosition(32, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)
    before_selection = editor.textCursor().selectedText()
    editor.verticalScrollBar().setValue(40)
    before_scroll = editor.verticalScrollBar().value()
    before_text = editor.toPlainText()
    dialog = dialog_for(window, "appearance")
    dialog.appearance.theme.setCurrentIndex(dialog.appearance.theme.findData("dark"))
    QTest.mouseClick(dialog.appearance.swatches["#008577"], Qt.MouseButton.LeftButton)
    QTest.mouseClick(dialog.button_box.button(QDialogButtonBox.StandardButton.Apply), Qt.MouseButton.LeftButton)
    assert dialog.isVisible()
    assert theme_manager().colors["surface"] == "#222833"
    assert editor.verticalScrollBar().value() == before_scroll
    assert editor.toPlainText() == before_text
    assert editor.textCursor().selectedText() == before_selection
    assert window.model.rows[0].result is result and window.model.rows[0].uid == uid
    for detail in (first, second):
        assert detail.editors["old"].extraSelections()[0].format.background().color().name() == theme_manager().colors["modified"]
    dialog.appearance.font_size.setValue(14)
    dialog.appearance.minimap.setChecked(False)
    QTest.mouseClick(dialog.button_box.button(QDialogButtonBox.StandardButton.Save), Qt.MouseButton.LeftButton)
    for detail in (first, second):
        assert not detail.minimap_toggle.isChecked()
        assert detail.editors["old"].font().pointSize() == 14
        assert not detail.editors["old"].minimap.isVisible()
    restored = MainWindow(QSettings(window.settings.fileName(), QSettings.Format.IniFormat))
    assert restored.appearance == AppearanceOptions("dark", "#008577", 14, False)
    restored.close()


def test_apply_then_cancel_retains_last_applied_settings(window):
    dialog = dialog_for(window, "appearance")
    dialog.appearance.choose_accent("#8054c7")
    dialog.apply()
    dialog.appearance.choose_accent("#c56820")
    dialog.reject()
    assert window.appearance.accent == "#8054c7"
    assert load_appearance(window.settings).accent == "#8054c7"


def test_matching_page_controls_import_pairing_and_preserves_manual_pairs(window, qt_app, tmp_path):
    dialog = dialog_for(window)
    dialog.matching.mode.setCurrentIndex(dialog.matching.mode.findData("suffix"))
    dialog.matching.character_count.setValue(3)
    dialog.auto_match_import.setChecked(False)
    dialog.accept()
    old, new = tmp_path / "old001.i", tmp_path / "new001.i"
    old.write_text("value = 1\n", encoding="utf-8")
    new.write_text("value = 2\n", encoding="utf-8")
    window.add_paths("old", [str(old)])
    window.add_paths("new", [str(new)])
    assert len(window.model.rows) == 2
    QTest.mouseClick(window.auto_button, Qt.MouseButton.LeftButton)
    assert len(window.model.rows) == 1
    assert window.model.rows[0].match_key == "001"
    window.model.rows[0].manual = True
    uid = window.model.rows[0].uid
    dialog = dialog_for(window)
    dialog.matching.mode.setCurrentIndex(dialog.matching.mode.findData("exact"))
    dialog.accept()
    assert window.model.rows[0].uid == uid and window.model.rows[0].manual
    settings = QSettings(window.settings.fileName(), QSettings.Format.IniFormat)
    restored = MainWindow(settings)
    assert restored.match_options.mode == "exact" and not restored.auto_match_import
    restored.close()


def test_comparison_changes_invalidate_results_and_history(window, qt_app, tmp_path):
    make_pair(tmp_path, window)
    window.model._save()
    window.open_detail(0)
    detail = window.windows[-1]
    wait_for(qt_app, lambda: detail.worker is None)
    result = detail.result
    dialog = dialog_for(window, "comparison")
    dialog.comparison.checks["ignore_case"].setChecked(True)
    dialog.accept()
    assert window.options.ignore_case
    assert window.model.rows[0].result is None
    assert all(row.result is None for snapshot in window.model.history for row in snapshot)
    assert detail.result is result and not detail.options.ignore_case


def test_reset_only_affects_current_page_and_waits_for_apply(window):
    window.apply_settings(replace(window.current_settings(), matching=MatchOptions(mode="suffix"), appearance=AppearanceOptions(theme="dark")))
    dialog = dialog_for(window, "appearance")
    QTest.mouseClick(dialog.reset_button, Qt.MouseButton.LeftButton)
    assert dialog.appearance.options() == AppearanceOptions()
    assert dialog.matching.matching_options().mode == "suffix"
    assert window.appearance.theme == "dark"
    dialog.accept()
    assert window.appearance == AppearanceOptions()
    assert window.match_options.mode == "suffix"
