"""Клиент ClamAV INSTREAM с fail-closed семантикой."""

from __future__ import annotations

from dataclasses import dataclass
import socket
import struct
import time

from app.config import Settings
from app.schemas.enums import ScanStatus


@dataclass(frozen=True, slots=True)
class ScanResult:
    """Результат сканирования: статус и, для превышения лимита, конкретная причина."""

    status: ScanStatus
    limit_reason: str | None = None


# Сообщения по причине превышения лимита clamd (суффикс Heuristics.Limits.Exceeded.<Причина>).
LIMIT_EXCEEDED_REASONS: dict[str, str] = {
    "MaxFiles": "слишком много вложенных объектов и изображений — разбейте документ на части.",
    "MaxFileSize": "превышен максимальный размер файла.",
    "MaxScanSize": "превышен максимальный объём данных, который просматривает антивирус.",
    "MaxRecursion": "слишком глубокая вложенность объектов в документе.",
    "MaxScanTime": "антивирусная проверка заняла слишком много времени.",
    "MaxPartitions": "слишком много разделов/частей внутри файла.",
    "MaxIconsPE": "слишком много вложенных ресурсов.",
    "MaxEmbeddedPE": "слишком большой вложенный исполняемый объект.",
    "MaxHTMLNormalize": "слишком большой HTML-объект внутри файла.",
    "MaxHTMLNoTags": "слишком большой HTML-объект внутри файла.",
    "MaxScriptNormalize": "слишком большой скрипт внутри файла.",
}

_LIMIT_REASON_PREFIX = "Heuristics.Limits.Exceeded."
_DEFAULT_LIMIT_MESSAGE = "превышен лимит размера или сложности антивирусной проверки."

# Сообщения для 422 при отказе допуска файла в pipeline (код = ScanStatus).
SCAN_REJECTION_MESSAGES: dict[ScanStatus, str] = {
    ScanStatus.INFECTED: "Файл отклонён: антивирус обнаружил угрозу.",
    ScanStatus.SCAN_LIMIT_EXCEEDED: f"Файл отклонён: {_DEFAULT_LIMIT_MESSAGE}",
    ScanStatus.SCAN_ERROR: "Антивирус временно недоступен: проверка не завершена. Повторите загрузку через минуту.",
}

_DEFAULT_REJECTION_MESSAGE = "Файл не допущен в pipeline после антивирусной проверки."

# Крупнее 2 KiB: меньше round-trip при стриминге файлов до сотен MiB.
_INSTREAM_CHUNK_SIZE = 64 * 1024


def limit_exceeded_message(reason: str | None) -> str:
    """Пользовательское сообщение для SCAN_LIMIT_EXCEEDED с учётом причины clamd."""
    detail = LIMIT_EXCEEDED_REASONS.get(reason or "") or _DEFAULT_LIMIT_MESSAGE
    return f"Файл отклонён: {detail}"


def rejection_message_for_scan(status: ScanStatus, limit_reason: str | None = None) -> str:
    """Возвращает пользовательское сообщение для non-CLEAN статуса сканирования."""
    if status == ScanStatus.SCAN_LIMIT_EXCEEDED:
        return limit_exceeded_message(limit_reason)
    return SCAN_REJECTION_MESSAGES.get(status, _DEFAULT_REJECTION_MESSAGE)


# Повторы при обрыве связи с clamd (перезапуск контейнера, короткий таймаут сокета):
# один и тот же валидный файл не должен отклоняться только потому, что clamd был недоступен.
_DEFAULT_SCAN_RETRY_ATTEMPTS = 2
_DEFAULT_SCAN_RETRY_DELAY_SECONDS = 2.0


def _parse_limit_reason(upper_text: str) -> str | None:
    """Извлекает причину из `Heuristics.Limits.Exceeded.<Причина>` (если есть)."""
    idx = upper_text.find(_LIMIT_REASON_PREFIX.upper())
    if idx >= 0:
        tail = upper_text[idx + len(_LIMIT_REASON_PREFIX) :]
        token = ""
        for ch in tail:
            if not (ch.isalnum() or ch == "_"):
                break
            token += ch
        for known in LIMIT_EXCEEDED_REASONS:
            if token == known.upper():
                return known
    if "INSTREAM SIZE LIMIT EXCEEDED" in upper_text or "SIZE LIMIT" in upper_text:
        return "MaxFileSize"
    return None


class ClamAVScanner:
    """Сканирование потока через clamd INSTREAM."""

    def __init__(
        self,
        settings: Settings,
        *,
        retry_attempts: int = _DEFAULT_SCAN_RETRY_ATTEMPTS,
        retry_delay_seconds: float = _DEFAULT_SCAN_RETRY_DELAY_SECONDS,
    ) -> None:
        self._settings = settings
        self._retry_attempts = max(0, int(retry_attempts))
        self._retry_delay_seconds = max(0.0, float(retry_delay_seconds))

    def scan_bytes(self, payload: bytes) -> ScanStatus:
        """Возвращает статус сканирования; при ошибках — fail-closed."""
        return self.scan_bytes_detailed(payload).status

    def scan_bytes_detailed(self, payload: bytes) -> ScanResult:
        """Сканирует поток и возвращает статус вместе с причиной превышения лимита.

        При обрыве связи с clamd (перезапуск/недоступность) скан повторяется
        до `retry_attempts` раз: fail-closed `SCAN_ERROR` — только после всех попыток.
        """
        if not self._settings.clamav_enabled:
            return ScanResult(ScanStatus.CLEAN)

        max_stream = self._settings.max_file_size_mib * 1024 * 1024
        if len(payload) > max_stream:
            return ScanResult(ScanStatus.SCAN_LIMIT_EXCEEDED, "MaxFileSize")

        result = ScanResult(ScanStatus.SCAN_ERROR)
        for attempt in range(self._retry_attempts + 1):
            result, transport_failed = self._scan_once(payload)
            if not transport_failed or attempt >= self._retry_attempts:
                break
            time.sleep(self._retry_delay_seconds * (attempt + 1))
        return result

    def _scan_once(self, payload: bytes) -> tuple[ScanResult, bool]:
        """Одна попытка INSTREAM; возвращает результат и признак обрыва связи."""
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
            return ScanResult(ScanStatus.SCAN_ERROR), True

        result = self._parse_response_detailed(response)
        # Пустой ответ/нечитаемый ответ clamd — тоже транспортный сбой (clamd умирает/перезапущен).
        return result, result.status == ScanStatus.SCAN_ERROR

    @classmethod
    def _parse_response(cls, response: bytes) -> ScanStatus:
        """Разбирает ответ clamd; Heuristics.Limits.Exceeded → SCAN_LIMIT_EXCEEDED."""
        return cls._parse_response_detailed(response).status

    @staticmethod
    def _parse_response_detailed(response: bytes) -> ScanResult:
        """Разбирает ответ clamd и причину превышения лимита."""
        text = response.decode("utf-8", errors="replace").strip().strip("\0")
        upper = text.upper()
        if "HEURISTICS.LIMITS.EXCEEDED" in upper or "INSTREAM SIZE LIMIT EXCEEDED" in upper or "SIZE LIMIT" in upper:
            return ScanResult(ScanStatus.SCAN_LIMIT_EXCEEDED, _parse_limit_reason(upper))
        if "FOUND" in upper and "OK" not in upper.split("FOUND", 1)[0]:
            return ScanResult(ScanStatus.INFECTED)
        if "OK" in upper:
            return ScanResult(ScanStatus.CLEAN)
        return ScanResult(ScanStatus.SCAN_ERROR)
