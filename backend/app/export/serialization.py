"""Сериализация артефактов экспорта JSON/CSV (без персистентности)."""

from __future__ import annotations

from collections.abc import Sequence
import csv
from decimal import Decimal
import io
import json
from typing import Any

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
CSV_BASE_COLUMNS = (
    "group",
    "external_category_id",
    "card_id",
    "card_version",
    "card_fingerprint",
    "approval_status",
    "ready",
    "issues",
)


def csv_safe(value: object) -> str:
    """Приводит значение к строке ячейки CSV, безопасной от formula injection."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float | Decimal):
        return str(value)
    text = str(value)
    if text.lstrip(" ").startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def json_bytes(data: Any) -> bytes:
    """Детерминированная сериализация JSON с переводом строки в конце."""
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def csv_bytes(payload: dict[str, Any], targets: Sequence[str]) -> bytes:
    """CSV (UTF-8 с BOM для Excel), все ячейки проходят csv_safe."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow([csv_safe(c) for c in (*CSV_BASE_COLUMNS, *targets)])
    for item in payload["items"]:
        issues = "; ".join(f"{i['code']}:{i['field']}" for i in item["issues"])
        row = [
            item["group"],
            item["external_category_id"],
            item["card_id"],
            item["card_version"],
            item["card_fingerprint"],
            item["approval_status"],
            item["ready"],
            issues,
            *(item["listing"].get(t) for t in targets),
        ]
        writer.writerow([csv_safe(cell) for cell in row])
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")
