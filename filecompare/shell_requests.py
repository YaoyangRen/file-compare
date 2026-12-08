from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


@dataclass(frozen=True)
class LaunchRequest:
    action: str = "activate"
    paths: tuple[str, ...] = ()

    def __post_init__(self):
        if self.action not in ("activate", "open", "old", "new"):
            raise ValueError("未知的文件打开方式")
        if len(self.paths) > 1024 or any(not isinstance(path, str) or not path or "\0" in path for path in self.paths):
            raise ValueError("文件路径无效")

    def encode(self):
        return (json.dumps({"action": self.action, "paths": self.paths}, ensure_ascii=False) + "\n").encode("utf-8")

    @classmethod
    def decode(cls, payload: bytes):
        data = json.loads(payload)
        if not isinstance(data, dict) or not isinstance(data.get("paths"), list):
            raise ValueError("文件请求无效")
        return cls(data["action"], tuple(data["paths"]))


def parse_launch_request(argv) -> LaunchRequest:
    parser = argparse.ArgumentParser(description="文件比较：传入两个文件直接比较，或从右键菜单添加新旧文件。")
    group = parser.add_mutually_exclusive_group()
    for action in ("old", "new", "open"):
        group.add_argument("--shell-" + action, dest="action", action="store_const", const=action)
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args(argv)
    paths = tuple(str(Path(path).expanduser().resolve()) for path in args.paths)
    return LaunchRequest(args.action or ("open" if paths else "activate"), paths)


class InstanceBroker(QObject):
    requested = Signal(object)
    MAX_MESSAGE = 1024 * 1024

    def __init__(self, name=None, parent=None):
        super().__init__(parent)
        identity = sha256(str(Path.home()).casefold().encode("utf-8")).hexdigest()[:16]
        self.name = name or "LocalTools.FileCompare." + identity
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self.accept_connections)
        self.clients = {}

    def start_or_forward(self, request: LaunchRequest) -> bool:
        """Return True for the receiving instance, False when forwarded."""
        if self.forward(request):
            return False
        if self.server.listen(self.name):
            return True
        if self.forward(request, timeout=2000):
            return False
        raise OSError("现有比较窗口暂时无法响应，请稍后重试。")

    def forward(self, request, timeout=350):
        socket = QLocalSocket()
        socket.connectToServer(self.name)
        if not socket.waitForConnected(timeout):
            socket.abort()
            return False
        payload = request.encode()
        if socket.write(payload) != len(payload) or (socket.bytesToWrite() and not socket.waitForBytesWritten(2000)):
            socket.abort()
            raise OSError("文件未能发送到比较窗口，请重试。")
        socket.disconnectFromServer()
        return True

    def accept_connections(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            self.clients[socket] = bytearray()
            socket.readyRead.connect(lambda item=socket: self.read_request(item))
            socket.disconnected.connect(lambda item=socket: self.release_client(item))
            if socket.bytesAvailable():
                self.read_request(socket)

    def read_request(self, socket):
        buffer = self.clients.get(socket)
        if buffer is None:
            return
        buffer.extend(bytes(socket.readAll()))
        if len(buffer) > self.MAX_MESSAGE:
            socket.abort()
            return
        if b"\n" not in buffer:
            return
        payload = bytes(buffer).split(b"\n", 1)[0]
        try:
            request = LaunchRequest.decode(payload)
        except (ValueError, TypeError, KeyError, UnicodeError):
            socket.abort()
            return
        self.clients[socket] = bytearray()
        self.requested.emit(request)

    def release_client(self, socket):
        # A client may finish before the readyRead notification is delivered.
        if socket in self.clients and socket.bytesAvailable():
            self.read_request(socket)
        self.clients.pop(socket, None)
        socket.deleteLater()

    def close(self):
        self.server.close()
        for socket in list(self.clients):
            socket.abort()


class ShellRequestController(QObject):
    """Collect Explorer's per-file invocations and apply them to one window."""
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.pending = []
        self.old_paths = []
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self.flush)

    def receive(self, request: LaunchRequest):
        if self.window.isMinimized():
            self.window.showNormal()
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        if request.paths:
            self.pending.append(request)
            self.timer.start()

    def flush(self):
        if self.window.worker:
            self.timer.start()
            return
        requests, self.pending = self.pending, []
        for action in ("old", "open", "new"):
            paths = list(dict.fromkeys(path for request in requests if request.action == action for path in request.paths))
            if not paths:
                continue
            if action == "old":
                self.old_paths = list(dict.fromkeys(self.old_paths + paths))
                self.window.add_paths("old", paths)
                self.window.message.setText("已选旧版；鼠标右键点击新版文件，选择“文件比较：作为新版比较”。")
            elif action == "open" and len(paths) == 2 and all(Path(path).is_file() for path in paths):
                self.open_pair(*paths)
            elif action == "open":
                self.old_paths = list(dict.fromkeys(self.old_paths + paths))
                self.window.add_paths("old", paths)
                self.window.message.setText("已添加到旧版列表，请添加对应的新版文件。")
            elif len(self.old_paths) == len(paths) == 1 and all(Path(path).is_file() for path in self.old_paths + paths):
                self.open_pair(self.old_paths[0], paths[0])
                self.old_paths = []
            else:
                self.window.add_paths("new", paths)
                self.window.auto_match()
                self.window.start_compare()
                self.old_paths = []

    def open_pair(self, old_path, new_path):
        self.window.add_paths("old", [old_path])
        self.window.add_paths("new", [new_path])
        old_id, new_id = str(Path(old_path).resolve()).casefold(), str(Path(new_path).resolve()).casefold()
        old = next((i for i, row in enumerate(self.window.model.rows) if row.old and row.old.identity == old_id), None)
        new = next((i for i, row in enumerate(self.window.model.rows) if row.new and row.new.identity == new_id), None)
        if old is None or new is None:
            return
        self.window.model.pair(old, new)
        index = next(i for i, row in enumerate(self.window.model.rows) if row.old and row.new and row.old.identity == old_id and row.new.identity == new_id)
        self.window.open_detail(index)
        self.window.message.setText("已按右键选择配对，差异窗口已打开。")
