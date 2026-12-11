from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from app.agents.card_content.constants import NUMBER_RE, THOUSANDS_RE, UNVERIFIABLE_CLAIMS
from app.agents.card_content.schemas import GeneratedCardFields, PostCheckResult, PostCheckViolation
from app.services.content_profile import ContentLimits


def normalize_number(token: str) -> str:
    """Каноническая форма числа: `5,0` и `5.00` совпадают с `5`."""
    value = Decimal(token.replace(",", "."))
    return format(value.normalize(), "f")


def extract_numbers(text: str) -> set[str]:
    """Нормализованные числа из текста (пробелы-разделители тысяч схлопываются)."""
    collapsed = THOUSANDS_RE.sub("", text)
    return {normalize_number(token) for token in NUMBER_RE.findall(collapsed)}


def _facts_corpus(facts: Mapping[str, Any]) -> str:
    return " ".join(str(value) for value in facts.values())


def _check_text(text: str, facts: Mapping[str, Any], corpus: str, numbers: set[str], limit: int) -> str | None:
    """Код нарушения для одного текста либо None."""
    if len(text) > limit:
        return "LENGTH_EXCEEDED"
    unknown = extract_numbers(text) - numbers
    if unknown:
        return "UNCONFIRMED_NUMBER:" + ",".join(sorted(unknown))
    lowered, corpus_lowered = text.lower(), corpus.lower()
    for marker, required in UNVERIFIABLE_CLAIMS.items():
        if marker in lowered and marker not in corpus_lowered and (required is None or required not in facts):
            return f"UNVERIFIABLE_CLAIM:{marker}"
    return None


def semantic_postcheck(
    candidate: GeneratedCardFields,
    requested: Sequence[str],
    facts: Mapping[str, Any],
    limits: ContentLimits,
) -> PostCheckResult:
    """Принимает только значения, подтверждённые фактами; остальное отклоняет с причиной."""
    result = PostCheckResult()
    corpus = _facts_corpus(facts)
    numbers = extract_numbers(corpus)
    unknown_refs = [key for key in candidate.used_facts if key not in facts]
    if unknown_refs:
        result.violations.append(
            PostCheckViolation(field="*", code="UNKNOWN_FACT_REFERENCE", detail=",".join(sorted(unknown_refs)))
        )
    result.dropped_attributes = sorted(
        key for key, value in candidate.attributes.items() if key not in facts or str(facts[key]) != value
    )
    for key in result.dropped_attributes:
        result.violations.append(PostCheckViolation(field=f"attributes.{key}", code="UNCONFIRMED_ATTRIBUTE"))

    max_lengths = {
        "title": limits.title_max_length,
        "short_description": limits.short_description_max_length,
        "description": limits.description_max_length,
    }
    for name in requested:
        if name == "bullets":
            accepted_bullets: list[str] = []
            for bullet in candidate.bullets[: limits.bullets_max]:
                problem = _check_text(bullet, facts, corpus, numbers, limits.bullet_max_length)
                if problem:
                    code, _, detail = problem.partition(":")
                    result.violations.append(PostCheckViolation(field=name, code=code, detail=detail))
                else:
                    accepted_bullets.append(bullet)
            if accepted_bullets:
                result.fields[name] = accepted_bullets
            else:
                result.rejected_fields.append(name)
            continue
        text = getattr(candidate, name, None)
        if not text:
            result.rejected_fields.append(name)
            continue
        problem = _check_text(text, facts, corpus, numbers, max_lengths[name])
        if problem:
            code, _, detail = problem.partition(":")
            result.violations.append(PostCheckViolation(field=name, code=code, detail=detail))
            result.rejected_fields.append(name)
        else:
            result.fields[name] = text
    return result
