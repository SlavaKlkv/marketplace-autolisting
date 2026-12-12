"""Контрольные суммы артефактов экспорта (SHA-256) для аудита и проверки целостности."""

import hashlib


def sha256_hex(data: bytes) -> str:
    """Возвращает SHA-256 байтов артефакта в hex-представлении (64 символа)."""
    return hashlib.sha256(data).hexdigest()
