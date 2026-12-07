"""Контрольные суммы артефактов экспорта (SHA-256) для аудита и проверки целостности."""

import hashlib
import hmac


def sha256_hex(data: bytes) -> str:
    """Возвращает SHA-256 байтов артефакта в hex-представлении (64 символа)."""
    return hashlib.sha256(data).hexdigest()


def verify_sha256(data: bytes, expected: str) -> bool:
    """Сравнивает контрольную сумму байтов с ожидаемой в постоянное время."""
    return hmac.compare_digest(sha256_hex(data), expected.strip().lower())
