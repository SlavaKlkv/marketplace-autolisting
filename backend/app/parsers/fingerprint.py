"""Page-level content fingerprinting независимо от имени файла."""

from __future__ import annotations

import hashlib


def content_fingerprint(*parts: str | bytes) -> str:
    """Считает SHA-256 отпечаток канонического содержимого страницы/блока."""
    digest = hashlib.sha256()
    for part in parts:
        if isinstance(part, bytes):
            digest.update(part)
        else:
            digest.update(part.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def page_content_fingerprint(*, text: str, rendered_sha256: str | None = None) -> str:
    """Комбинированный fingerprint страницы (текст + опциональный рендер)."""
    if rendered_sha256:
        return content_fingerprint("page", text, rendered_sha256)
    return content_fingerprint("page-text", text)
