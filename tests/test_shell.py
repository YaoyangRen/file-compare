import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from filecompare.settings_dialog import IntegrationPanel
from filecompare.shell_integration import ExplorerIntegration, MENU_ACTIONS, SHORTCUT, command_for
from filecompare.shell_requests import InstanceBroker, LaunchRequest, ShellRequestController, parse_launch_request
from filecompare.windows import MainWindow


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    application.setQuitOnLastWindowClosed(False)
    yield application


def wait_for(app, condition, timeout=10):
    start = time.monotonic()
    while not condition():
        app.processEvents()
        QTest.qWait(10)
        assert time.monotonic() - start < timeout
    app.processEvents()


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda kind, value, tb: errors.append(str(value)))
    main = MainWindow(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    main.show()
    yield main
    main.close()
    wait_for(app, lambda: main.worker is None and all(detail.worker is None for detail in main.windows))
    main.close()
    main.deleteLater()
    app.processEvents()
    assert not errors


def files(tmp_path):
    old, new = tmp_path / "旧版 参数 001.i", tmp_path / "新版 完全不同.inp"
    old.write_text("value = 10\n", encoding="utf-8")
    new.write_text("value = 20\n", encoding="utf-8")
    return old, new


def test_cli_preserves_unicode_space_and_explicit_role(tmp_path):
    old, new = files(tmp_path)
    request = parse_launch_request(["--shell-new", str(new)])
    assert request == LaunchRequest("new", (str(new.resolve()),))
    request = parse_launch_request([str(old), str(new)])
    assert request.action == "open" and request.paths == (str(old), str(new))
    assert LaunchRequest.decode(request.encode()) == request
    assert parse_launch_request([]).action == "activate"


@pytest.mark.parametrize("payload", (b'{"action":"delete","paths":[]}', b'{"action":"old","paths":[123]}', b'{"action":"old","paths":"file.txt"}'))
def test_ipc_rejects_invalid_actions_and_paths(payload):
    with pytest.raises(ValueError):
        LaunchRequest.decode(payload)


def test_secondary_process_forwards_to_one_existing_instance(app, tmp_path):
    old, new = files(tmp_path)
    name = "LocalTools.FileCompare.Test." + uuid4().hex
    broker = InstanceBroker(name)
    received = []
    broker.requested.connect(received.append)
    assert broker.start_or_forward(LaunchRequest())
    program = """import json, sys
from PySide6.QtCore import QCoreApplication
from filecompare.shell_requests import InstanceBroker, LaunchRequest
app = QCoreApplication([])
request = LaunchRequest.decode(sys.argv[2].encode('utf-8'))
broker = InstanceBroker(sys.argv[1])
assert not broker.start_or_forward(request)
print('forwarded')
"""
    request = LaunchRequest("open", (str(old), str(new)))
    process = subprocess.Popen([sys.executable, "-c", program, name, request.encode().decode("utf-8")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=Path(__file__).resolve().parents[1])
    try:
        wait_for(app, lambda: process.poll() is not None and len(received) == 1)
        stdout, stderr = process.communicate(timeout=2)
        assert process.returncode == 0, stderr.decode(errors="replace")
        assert b"forwarded" in stdout and received == [request]
    finally:
        if process.poll() is None:
            process.kill()
        broker.close()
    replacement = InstanceBroker(name)
    assert replacement.start_or_forward(LaunchRequest())
    replacement.close()


def test_sendto_two_files_opens_explicit_pair_across_extensions(window, app, tmp_path):
    old, new = files(tmp_path)
    controller = ShellRequestController(window)
    controller.receive(LaunchRequest("open", (str(old), str(new))))
    wait_for(app, lambda: bool(window.windows) and window.windows[-1].worker is None)
    pair = next(row for row in window.model.rows if row.old and row.new)
    assert pair.old.path == old and pair.new.path == new and pair.manual
    assert window.windows[-1].result.different


def test_direct_menu_combines_two_per_file_invocations(window, app, tmp_path):
    old, new = files(tmp_path)
    controller = ShellRequestController(window)
    controller.receive(LaunchRequest("open", (str(old),)))
    controller.receive(LaunchRequest("open", (str(new),)))
    wait_for(app, lambda: bool(window.windows) and window.windows[-1].worker is None)
    assert len(window.windows) == 1
    pair = next(row for row in window.model.rows if row.old and row.new)
    assert pair.old.path == old and pair.new.path == new and pair.manual


def test_separate_context_menu_actions_reuse_pairing(window, app, tmp_path):
    old, new = files(tmp_path)
    controller = ShellRequestController(window)
    controller.receive(LaunchRequest("old", (str(old),)))
    wait_for(app, lambda: len(window.model.rows) == 1)
    assert window.model.rows[0].old.path == old
    controller.receive(LaunchRequest("new", (str(new),)))
    wait_for(app, lambda: bool(window.windows) and window.windows[-1].worker is None)
    assert window.windows[-1].result.modified == 1
    assert len(window.model.rows) == 1


def test_folder_context_actions_batch_and_compare(window, app, tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    for index in range(3):
        (old / f"parameter_{index}.inp").write_text("value = 1\n", encoding="utf-8")
        (new / f"parameter_{index}.inp").write_text("value = 2\n", encoding="utf-8")
    controller = ShellRequestController(window)
    # Explorer can deliver the new-side message before the old-side message.
    controller.receive(LaunchRequest("new", (str(new),)))
    controller.receive(LaunchRequest("old", (str(old),)))
    wait_for(app, lambda: len(window.model.rows) == 3 and all(row.result for row in window.model.rows))
    assert all(row.old and row.new and row.result.modified == 1 for row in window.model.rows)


def test_requests_received_during_batch_are_processed_afterward(window, app, tmp_path):
    old, new = files(tmp_path)
    controller = ShellRequestController(window)
    window.worker = object()
    controller.receive(LaunchRequest("old", (str(old),)))
    controller.flush()
    assert not window.model.rows and controller.pending
    window.worker = None
    controller.flush()
    assert len(window.model.rows) == 1


def test_twenty_per_file_shell_invocations_form_one_batch(window, app, tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    controller = ShellRequestController(window)
    for index in range(20):
        before, after = old / f"xxx04_{index:03d}.i", new / f"xxx11_{index:03d}.i"
        before.write_text("setting = 1\n", encoding="utf-8")
        after.write_text("setting = 2\n", encoding="utf-8")
        controller.receive(LaunchRequest("old", (str(before),)))
        controller.receive(LaunchRequest("new", (str(after),)))
    wait_for(app, lambda: len(window.model.rows) == 20 and all(row.result for row in window.model.rows))
    assert all(row.old and row.new and row.result.modified == 1 for row in window.model.rows)


@pytest.fixture
def integration(tmp_path, monkeypatch):
    if sys.platform != "win32":
        pytest.skip("Windows registry integration")
    import winreg
    root = r"Software\LocalTools\FileCompareTest_" + uuid4().hex
    helper = ExplorerIntegration(root, tmp_path / "installed app", tmp_path / "send to")
    monkeypatch.setattr(helper, "notify_shell", lambda: None)
    yield helper
    helper.uninstall()
    for suffix in (r"\*\shell", r"\*", r"\Directory\shell", r"\Directory", ""):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, root + suffix)
        except FileNotFoundError:
            pass


def test_registration_uses_fixed_copy_and_uninstall_only_removes_own_items(integration, tmp_path):
    import winreg
    source = tmp_path / "下载 程序.exe"
    source.write_bytes(b"test executable fixture")
    sentinel = integration.classes_root + r"\*\shell\OtherApplication"
    integration.write_key(sentinel, {"": "keep"})
    try:
        target = integration.install(source)
        assert target != source and target.read_bytes() == source.read_bytes()
        source.unlink()
        assert integration.status().installed
        for kind in ("*", "Directory"):
            for action, label in MENU_ACTIONS.items():
                path = integration.key_path(kind, action)
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                    assert winreg.QueryValueEx(key, "MUIVerb")[0] == label
                    assert winreg.QueryValueEx(key, "MultiSelectModel")[0] == "Player"
                    with pytest.raises(FileNotFoundError):
                        winreg.QueryValueEx(key, "SubCommands")
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path + r"\command") as key:
                    command = winreg.QueryValueEx(key, "")[0]
                    assert command == command_for(target, action) and command.endswith('"%1"')
        assert (integration.sendto_dir / SHORTCUT).is_file()
        integration.uninstall()
        integration.uninstall()
        assert not integration.status().present
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sentinel) as key:
            assert winreg.QueryValueEx(key, "")[0] == "keep"
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sentinel)


def test_upgrade_replaces_legacy_cascade_and_detects_partial_removal(integration, tmp_path):
    import winreg
    source = tmp_path / "app.exe"
    source.write_bytes(b"upgrade executable fixture")
    for kind in ("*", "Directory"):
        integration.write_key(integration.key_path(kind), {"MUIVerb": "文件比较", "SubCommands": "", "ApplicationPath": str(source)})
        integration.write_key(integration.key_path(kind) + r"\shell\old\command", {"": command_for(source, "old")})
    assert integration.status().present and not integration.status().installed
    target = integration.install(source)
    assert integration.status().installed
    for kind in ("*", "Directory"):
        with pytest.raises(FileNotFoundError):
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, integration.key_path(kind))
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, integration.key_path("*", "open") + r"\command")
    assert integration.status().present and not integration.status().installed
    assert integration.install(source) == target and integration.status().installed


def test_removal_rejects_similarly_named_unowned_verbs(integration):
    for name in ("OtherApplication", "LocalTools.FileCompareExtra", "LocalTools.FileCompare.oldExtra"):
        with pytest.raises(ValueError):
            integration.remove_own_key(integration.classes_root + "\\*\\shell\\" + name)


def test_system_integration_page_buttons_register_and_remove(app, integration, tmp_path, monkeypatch):
    source = tmp_path / "test.exe"
    source.write_bytes(b"another executable fixture")
    monkeypatch.setattr("filecompare.shell_integration.application_executable", lambda: source)
    panel = IntegrationPanel(integration=integration)
    panel.show()
    QTest.mouseClick(panel.install_button, Qt.MouseButton.LeftButton)
    assert integration.status().installed and panel.remove_button.isEnabled()
    QTest.mouseClick(panel.remove_button, Qt.MouseButton.LeftButton)
    assert not integration.status().present
    panel.close()
