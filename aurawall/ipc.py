"""Single-instance QLocalServer / QLocalSocket IPC so AuraWall persists in background."""

from __future__ import annotations

import json
import sys
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

IPC_SERVER_NAME = "aurawall-ipc-v1"


def send_ipc_command(payload: dict[str, Any], server_name: str = IPC_SERVER_NAME, timeout_ms: int = 500) -> bool:
    """Send a JSON command to an already-running AuraWall background instance."""
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if not sock.waitForConnected(timeout_ms):
        return False
    try:
        data = (json.dumps(payload) + "\n").encode("utf-8")
        sock.write(data)
        sock.flush()
        sock.waitForBytesWritten(timeout_ms)
        sock.waitForReadyRead(timeout_ms)
        return True
    finally:
        sock.disconnectFromServer()


class SingleInstanceServer(QObject):
    """Listens for CLI/re-launch commands while AuraWall runs continuously in background."""

    command_received = Signal(dict)

    def __init__(self, server_name: str = IPC_SERVER_NAME, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server_name = server_name
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)

    def start(self) -> bool:
        if self._server.listen(self._server_name):
            return True
        # Recover from stale UNIX domain socket after crash
        if not sys.platform.startswith("win32"):
            QLocalServer.removeServer(self._server_name)
            return self._server.listen(self._server_name)
        return False

    def _on_new_connection(self) -> None:
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            if sock is None:
                continue
            sock.readyRead.connect(lambda s=sock: self._read_from_socket(s))
            sock.disconnected.connect(sock.deleteLater)

    def _read_from_socket(self, sock: QLocalSocket) -> None:
        raw = bytes(sock.readAll()).decode("utf-8", errors="ignore").strip()
        for line in raw.splitlines():
            if not line:
                continue
            try:
                cmd = json.loads(line)
                if isinstance(cmd, dict):
                    self.command_received.emit(cmd)
            except json.JSONDecodeError:
                pass
        sock.write(b"OK\n")
        sock.flush()
        sock.disconnectFromServer()

    def stop(self) -> None:
        self._server.close()
