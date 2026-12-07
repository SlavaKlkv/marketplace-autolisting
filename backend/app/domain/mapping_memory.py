"""Memory соответствий «заголовок → поле»: кандидаты применимы только в своём scope."""

from dataclasses import dataclass
import hashlib
import json
from typing import Any

from app.domain.normalization import normalize_title


def scope_fingerprint(
    *,
    catalog_profile_fingerprint: str,
    source_name: str,
    document_kind: str,
    header_signature: list[str],
) -> str:
    """Стабильный отпечаток scope: профиль, источник, тип документа и сигнатура заголовков."""
    payload = {
        "profile": catalog_profile_fingerprint,
        "source": normalize_title(source_name),
        "kind": normalize_title(document_kind),
        "headers": sorted(normalize_title(h) for h in header_signature),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class MappingMemoryCandidate:
    """Кандидат соответствия заголовка полю; без подтверждения только подсказка."""

    scope_fingerprint: str
    source_header: str
    target_field: str
    confidence: float = 0.5
    confirmed: bool = False

    def confirm(self) -> MappingMemoryCandidate:
        """Возвращает подтверждённую копию кандидата."""
        return MappingMemoryCandidate(
            self.scope_fingerprint, self.source_header, self.target_field, self.confidence, True
        )


def build_candidates(
    header_mapping: dict[str, str], scope_fp: str, *, confidence: float = 0.5
) -> list[MappingMemoryCandidate]:
    """Создаёт неподтверждённых кандидатов из сопоставления заголовков."""
    return [
        MappingMemoryCandidate(scope_fp, normalize_title(header), target, confidence)
        for header, target in sorted(header_mapping.items())
        if normalize_title(header) and target
    ]


def is_applicable(
    candidate: MappingMemoryCandidate,
    *,
    current_scope_fingerprint: str,
    header: str | None = None,
    require_confirmed: bool = True,
) -> bool:
    """Применимость: scope совпадает, кандидат подтверждён (если требуется) и заголовок тот же."""
    if candidate.scope_fingerprint != current_scope_fingerprint:
        return False
    if require_confirmed and not candidate.confirmed:
        return False
    return header is None or normalize_title(header) == candidate.source_header


def apply_candidates(
    candidates: list[MappingMemoryCandidate], *, current_scope_fingerprint: str, headers: list[str]
) -> dict[str, str]:
    """Возвращает mapping заголовок→поле только из применимых подтверждённых кандидатов."""
    result: dict[str, str] = {}
    for header in headers:
        for candidate in candidates:
            if is_applicable(candidate, current_scope_fingerprint=current_scope_fingerprint, header=header):
                result[header] = candidate.target_field
                break
    return result


def candidate_to_dict(candidate: MappingMemoryCandidate) -> dict[str, Any]:
    """Сериализует кандидата для хранения."""
    return {
        "scope_fingerprint": candidate.scope_fingerprint,
        "source_header": candidate.source_header,
        "target_field": candidate.target_field,
        "confidence": candidate.confidence,
        "confirmed": candidate.confirmed,
    }
