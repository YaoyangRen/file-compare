"""Launch the frozen Windows app hidden, then close its own main window normally."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
import sys
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from filecompare import __version__
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
user = ctypes.WinDLL("user32", use_last_error=True)


class ProcessEntry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]


kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
kernel.CloseHandle.argtypes = [wintypes.HANDLE]
user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
user.EnumChildWindows.argtypes = [wintypes.HWND, callback_type, wintypes.LPARAM]


def descendants(pid):
    handle = kernel.CreateToolhelp32Snapshot(2, 0)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    entry = ProcessEntry()
    entry.dwSize = ctypes.sizeof(entry)
    relations = []
    try:
        more = kernel.Process32FirstW(handle, ctypes.byref(entry))
        while more:
            relations.append((entry.pid, entry.parent))
            more = kernel.Process32NextW(handle, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(handle)
    found = {pid}
    while True:
        expanded = found | {child for child, parent in relations if parent in found}
        if expanded == found:
            return found
        found = expanded


def run():
    executable = ROOT / "dist" / f"FileCompare-{__version__}.exe"
    assert executable.is_file()
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    environment = dict(os.environ)
    environment["QT_QPA_PLATFORM"] = "windows"
    process = subprocess.Popen([str(executable)], cwd=ROOT, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW, env=environment)
    start = time.monotonic()
    found = []
    observed = set()
    fatal = []
    try:
        while time.monotonic() - start < 30:
            pids = descendants(process.pid)
            def visit(hwnd, _):
                pid = wintypes.DWORD()
                user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value in pids:
                    title = ctypes.create_unicode_buffer(512)
                    user.GetWindowTextW(hwnd, title, len(title))
                    if title.value:
                        observed.add((pid.value, title.value))
                    if title.value.startswith("Unhandled exception"):
                        texts = []
                        def child(control, unused):
                            buffer = ctypes.create_unicode_buffer(32768)
                            user.GetWindowTextW(control, buffer, len(buffer))
                            if buffer.value:
                                texts.append(buffer.value)
                            return True
                        child_callback = callback_type(child)
                        user.EnumChildWindows(hwnd, child_callback, 0)
                        fatal.extend(texts)
                    if title.value.startswith("文件比较"):
                        user.ShowWindow(hwnd, 0)
                        found.append((hwnd, title.value))
                return True
            callback = callback_type(visit)
            user.EnumWindows(callback, 0)
            if fatal:
                raise AssertionError("Packaged startup error: " + "\n".join(fatal))
            if found:
                break
            if process.poll() is not None:
                raise AssertionError(f"Executable exited before creating its main window: {process.returncode}")
            time.sleep(.1)
        assert found, f"Packaged main window did not appear; process windows: {observed}; pids: {pids}"
        response = ctypes.c_size_t()
        assert user.SendMessageTimeoutW(found[0][0], 0x0010, 0, 0, 2, 5000, ctypes.byref(response)), "Main window did not respond to close"
        code = process.wait(timeout=15)
        assert code == 0, f"Packaged application exited with {code}"
        result = {"title": found[0][1], "exit_code": code, "startup_seconds": round(time.monotonic() - start, 2), "size_mb": round(executable.stat().st_size / 1024**2, 1)}
        (ROOT / "artifacts" / "executable-check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False))
    finally:
        if process.poll() is None:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)


if __name__ == "__main__":
    run()
