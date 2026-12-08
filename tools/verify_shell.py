"""Exercise installed Explorer commands and the real Send To shortcut.

Run after adding the context menu. Uses temporary input files and closes only
the application process started here; never registers or removes any menu.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from filecompare.shell_integration import ExplorerIntegration, SHORTCUT, command_for
from tools.verify_executable import callback_type, descendants, kernel, user


class ShellExecuteInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def windows_for(pid):
    pids = descendants(pid)
    found = []
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value in pids:
            title = ctypes.create_unicode_buffer(1024)
            user.GetWindowTextW(hwnd, title, len(title))
            if title.value:
                found.append((hwnd, title.value))
                user.ShowWindow(hwnd, 0)
        return True
    callback = callback_type(visit)
    user.EnumWindows(callback, 0)
    return found


def wait_window(process, predicate):
    start = time.monotonic()
    observed = []
    while time.monotonic() - start < 20:
        observed = windows_for(process.pid)
        match = next((item for item in observed if predicate(item[1])), None)
        if match:
            return match
        assert process.poll() is None, "Verification process exited or forwarded to an already running instance"
        time.sleep(.05)
    raise AssertionError(f"Expected comparison window did not appear: {observed}")


def close_window(hwnd):
    response = ctypes.c_size_t()
    assert user.SendMessageTimeoutW(hwnd, 0x0010, 0, 0, 2, 5000, ctypes.byref(response))


def run():
    integration = ExplorerIntegration()
    status = integration.status()
    assert status.installed, "Add the context menu before running this verification"
    executable = Path(status.executable)
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    environment = dict(os.environ, QT_QPA_PLATFORM="windows")
    with tempfile.TemporaryDirectory(prefix="filecompare-shell-qa-") as directory:
        folder = Path(directory)
        old, new = folder / "旧版 空格 参数.i", folder / "新版 不同名字.inp"
        old.write_text("setting = 10\n", encoding="utf-8")
        new.write_text("setting = 20\n", encoding="utf-8")
        process = subprocess.Popen(command_for(executable, "old").replace("%1", str(old)), env=environment, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW)
        secondary = None
        try:
            main = wait_window(process, lambda title: title.startswith("文件比较"))
            # Allow the first per-file request to reach the main window.
            time.sleep(.8)
            secondary = subprocess.Popen(command_for(executable, "new").replace("%1", str(new)), env=environment, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW)
            assert secondary.wait(timeout=15) == 0
            detail = wait_window(process, lambda title: title.startswith("文件差异") and old.name in title and new.name in title)
            close_window(detail[0])
            before, after = folder / "发送到 旧版.txt", folder / "发送到 新版.txt"
            before.write_text("before\n", encoding="utf-8")
            after.write_text("after\n", encoding="utf-8")
            shell = ctypes.WinDLL("shell32", use_last_error=True)
            shell.ShellExecuteExW.argtypes = [ctypes.POINTER(ShellExecuteInfo)]
            shell.ShellExecuteExW.restype = wintypes.BOOL
            info = ShellExecuteInfo()
            info.cbSize = ctypes.sizeof(info)
            info.fMask = 0x40 | 0x100 | 0x400
            info.lpVerb = "open"
            info.lpFile = str(integration.sendto_dir / SHORTCUT)
            info.lpParameters = subprocess.list2cmdline([str(before), str(after)])
            info.nShow = 0
            result = ctypes.windll.ole32.CoInitializeEx(None, 2)
            try:
                assert shell.ShellExecuteExW(ctypes.byref(info)), ctypes.WinError(ctypes.get_last_error())
                wait_window(process, lambda title: title.startswith("文件差异") and before.name in title and after.name in title)
            finally:
                if info.hProcess:
                    kernel.CloseHandle(info.hProcess)
                if result in (0, 1):
                    ctypes.windll.ole32.CoUninitialize()
            close_window(main[0])
            assert process.wait(timeout=15) == 0
            result = {"installed_executable": str(executable), "registry_actions": "old/new -> same process -> difference window", "sendto_shortcut": "two Unicode paths -> difference window", "exit_code": 0}
            (ROOT / "artifacts/shell-check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False))
        finally:
            for item in (secondary, process):
                if item and item.poll() is None:
                    subprocess.run(["taskkill", "/PID", str(item.pid), "/T", "/F"], capture_output=True, check=False)


if __name__ == "__main__":
    run()
