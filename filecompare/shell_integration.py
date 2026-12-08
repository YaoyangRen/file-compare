"""Current-user Explorer verbs and a Send To shortcut; no file associations."""
from __future__ import annotations

import base64
import ctypes
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys

from . import __version__

if sys.platform == "win32":
    import winreg

VERB = "LocalTools.FileCompare"
KINDS = ("*", "Directory")
MENU_ACTIONS = {
    "old": "文件比较：选为旧版",
    "new": "文件比较：作为新版比较",
    "open": "文件比较：比较选中文件",
}
OWN_VERBS = (VERB, *(VERB + "." + action for action in MENU_ACTIONS))
SHORTCUT = "LocalTools 文件比较.lnk"


@dataclass(frozen=True)
class IntegrationStatus:
    installed: bool
    executable: str = ""
    available: bool = True
    present: bool = False


def application_executable() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return Path(__file__).resolve().parents[1] / "dist" / f"FileCompare-{__version__}.exe"


def command_for(executable: Path, action: str) -> str:
    if action not in MENU_ACTIONS:
        raise ValueError("未知的右键菜单操作")
    return f'"{executable}" --shell-{action} "%1"'


class ExplorerIntegration:
    def __init__(self, classes_root=r"Software\Classes", install_dir: Path | None = None, sendto_dir: Path | None = None):
        self.classes_root = classes_root
        self.install_dir = install_dir or Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "LocalTools/FileCompare"
        self.sendto_dir = sendto_dir or Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "Microsoft/Windows/SendTo"

    def key_path(self, kind, action=None):
        if kind not in KINDS:
            raise ValueError("未知的文件类型")
        if action is not None and action not in MENU_ACTIONS:
            raise ValueError("未知的右键菜单操作")
        return self.classes_root + "\\" + kind + "\\shell\\" + VERB + ("." + action if action else "")

    def status(self) -> IntegrationStatus:
        if sys.platform != "win32":
            return IntegrationStatus(False, available=False)
        executable, complete = "", True
        present = (self.sendto_dir / SHORTCUT).is_file()
        for kind in KINDS:
            # Older releases used a cascading menu; offer an update for those.
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key_path(kind)) as key:
                    present = True
                    executable = winreg.QueryValueEx(key, "ApplicationPath")[0]
                complete = False
            except FileNotFoundError:
                pass
            for action, label in MENU_ACTIONS.items():
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key_path(kind, action)) as key:
                        present = True
                        target = winreg.QueryValueEx(key, "ApplicationPath")[0]
                        if winreg.QueryValueEx(key, "MUIVerb")[0] != label or winreg.QueryValueEx(key, "MultiSelectModel")[0] != "Player":
                            complete = False
                    if executable and target != executable:
                        complete = False
                    executable = target
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key_path(kind, action) + "\\command") as key:
                        if winreg.QueryValueEx(key, "")[0] != command_for(Path(target), action):
                            complete = False
                except FileNotFoundError:
                    complete = False
        installed = complete and bool(executable) and Path(executable).is_file() and (self.sendto_dir / SHORTCUT).is_file()
        return IntegrationStatus(installed, executable, present=present)

    def install(self, executable: Path | None = None) -> Path:
        if sys.platform != "win32":
            raise OSError("右键菜单仅支持 Windows")
        source = (executable or application_executable()).resolve()
        if not source.is_file() or source.suffix.casefold() != ".exe":
            raise OSError("未找到可运行的 Windows 程序，请使用下载或打包后的程序添加右键菜单。")
        digest = sha256(source.read_bytes()).hexdigest()[:10]
        self.install_dir.mkdir(parents=True, exist_ok=True)
        target = self.install_dir / f"FileCompare-{__version__}-{digest}.exe"
        if source != target.resolve():
            if not target.is_file() or sha256(target.read_bytes()).hexdigest()[:10] != digest:
                temporary = target.with_suffix(".pending")
                shutil.copyfile(source, temporary)
                temporary.replace(target)
        self.sendto_dir.mkdir(parents=True, exist_ok=True)
        self.create_shortcut(target)
        for kind in KINDS:
            self.remove_own_key(self.key_path(kind))
            for action, label in MENU_ACTIONS.items():
                path = self.key_path(kind, action)
                self.write_key(path, {"MUIVerb": label, "Icon": f'"{target}",0', "MultiSelectModel": "Player", "ApplicationPath": str(target)})
                self.write_key(path + "\\command", {"": command_for(target, action)})
        self.notify_shell()
        return target

    @staticmethod
    def write_key(path, values):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_WRITE) as key:
            for name, value in values.items():
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

    def create_shortcut(self, target: Path):
        # Use stock Windows COM support, with paths passed as data instead of code.
        script = """$ErrorActionPreference = 'Stop'
$shortcutShell = New-Object -ComObject WScript.Shell
$shortcutItem = $shortcutShell.CreateShortcut($env:FILECOMPARE_SHORTCUT)
$shortcutItem.TargetPath = $env:FILECOMPARE_TARGET
$shortcutItem.Arguments = '--shell-open'
$shortcutItem.WorkingDirectory = $env:FILECOMPARE_WORKING_DIR
$shortcutItem.IconLocation = $env:FILECOMPARE_TARGET + ',0'
$shortcutItem.Description = '选择两个文件直接比较；选择多个文件添加到旧版列表'
$shortcutItem.Save()
"""
        environment = dict(os.environ, FILECOMPARE_SHORTCUT=str(self.sendto_dir / SHORTCUT), FILECOMPARE_TARGET=str(target), FILECOMPARE_WORKING_DIR=str(self.install_dir))
        executable = Path(os.environ.get("WINDIR", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        try:
            result = subprocess.run([str(executable), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-EncodedCommand", base64.b64encode(script.encode("utf-16-le")).decode("ascii")], env=environment, capture_output=True, timeout=25, creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise OSError("创建“发送到”入口超时，请稍后重试。") from None
        if result.returncode != 0:
            raise OSError("未能创建“发送到”入口，请稍后重试。")

    def uninstall(self):
        if sys.platform != "win32":
            return
        for kind in KINDS:
            self.remove_own_key(self.key_path(kind))
            for action in MENU_ACTIONS:
                self.remove_own_key(self.key_path(kind, action))
        (self.sendto_dir / SHORTCUT).unlink(missing_ok=True)
        self.notify_shell()

    @classmethod
    def remove_own_key(cls, path):
        # Only this application's verb tree can be removed by this helper.
        if not {verb.casefold() for verb in OWN_VERBS}.intersection(part.casefold() for part in path.split("\\")):
            raise ValueError("拒绝移除其他程序的菜单")
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
                children = []
                for index in range(winreg.QueryInfoKey(key)[0]):
                    children.append(winreg.EnumKey(key, index))
            for child in children:
                cls.remove_own_key(path + "\\" + child)
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            pass

    @staticmethod
    def notify_shell():
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
