"""Клиент ClamAV INSTREAM с fail-closed семантикой."""

from __future__ import annotations

import socket
import struct

from app.config import Settings
from app.schemas.enums import ScanStatus

# Сообщения для 422 при отказе допуска файла в pipeline (код = ScanStatus).
SCAN_REJECTION_MESSAGES: dict[ScanStatus, str] = {
    ScanStatus.INFECTED: "Файл отклонён: антивирус обнаружил угрозу.",
    ScanStatus.SCAN_LIMIT_EXCEEDED: ("Файл отклонён: превышен лимит размера или сложности антивирусной проверки."),
    ScanStatus.SCAN_ERROR: ("Не удалось завершить антивирусную проверку. Попробуйте отправить файл ещё раз."),
}

_DEFAULT_REJECTION_MESSAGE = "Файл не допущен в pipeline после антивирусной проверки."

# Крупнее 2 KiB: меньше round-trip при стриминге файлов до сотен MiB.
_INSTREAM_CHUNK_SIZE = 64 * 1024


def rejection_message_for_scan(status: ScanStatus) -> str:
    """Возвращает пользовательское сообщение для non-CLEAN статуса сканирования."""
    return SCAN_REJECTION_MESSAGES.get(status, _DEFAULT_REJECTION_MESSAGE)


class ClamAVScanner:
    """Сканирование потока через clamd INSTREAM."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def scan_bytes(self, payload: bytes) -> ScanStatus:
        """Возвращает статус сканирования; при ошибках — fail-closed."""
        if not self._settings.clamav_enabled:
            return ScanStatus.CLEAN

        max_stream = self._settings.max_file_size_mib * 1024 * 1024
        if len(payload) > max_stream:
            return ScanStatus.SCAN_LIMIT_EXCEEDED

        try:
            with socket.create_connection(
                (self._settings.clamav_host, self._settings.clamav_port),
                timeout=self._settings.clamav_timeout_seconds,
            ) as sock:
                sock.sendall(b"zINSTREAM\0")
                offset = 0
                while offset < len(payload):
                    chunk = payload[offset : offset + _INSTREAM_CHUNK_SIZE]
                    sock.sendall(struct.pack("!I", len(chunk)) + chunk)
                    offset += len(chunk)
                sock.sendall(struct.pack("!I", 0))
                response = b""
                while True:
                    part = sock.recv(4096)
                    if not part:
                        break
                    response += part
                    if b"\0" in response or response.endswith(b"\n"):
                        break
        except OSError:
            return ScanStatus.SCAN_ERROR

        return self._parse_response(response)

    @staticmethod
    def _parse_response(response: bytes) -> ScanStatus:
        """Разбирает ответ clamd; Heuristics.Limits.Exceeded → SCAN_LIMIT_EXCEEDED."""
        text = response.decode("utf-8", errors="replace").strip().strip("\0")
        upper = text.upper()
        if "HEURISTICS.LIMITS.EXCEEDED" in upper or "INSTREAM SIZE LIMIT EXCEEDED" in upper or "SIZE LIMIT" in upper:
            return ScanStatus.SCAN_LIMIT_EXCEEDED
        if "FOUND" in upper and "OK" not in upper.split("FOUND", 1)[0]:
            return ScanStatus.INFECTED
        if "OK" in upper:
            return ScanStatus.CLEAN
        return ScanStatus.SCAN_ERROR
