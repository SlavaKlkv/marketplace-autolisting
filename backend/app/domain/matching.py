"""Оценка пар товаров, предложение кандидатов дедупликации и переходы статусов."""

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from itertools import combinations
from typing import Any

from app.domain.normalization import normalize_gtin, normalize_model_code, normalize_title
from app.schemas.enums import MatchCandidateStatus, MatchEntityType

# Значения по умолчанию совпадают с `Settings.match_auto_threshold` / `match_review_threshold`
DEFAULT_AUTO_THRESHOLD = 0.92
DEFAULT_REVIEW_THRESHOLD = 0.75

_ALLOWED_TRANSITIONS: dict[MatchCandidateStatus, frozenset[MatchCandidateStatus]] = {
    MatchCandidateStatus.OPEN: frozenset(
        {
            MatchCandidateStatus.CONFIRMED_SAME,
            MatchCandidateStatus.CONFIRMED_DISTINCT,
            MatchCandidateStatus.DEFERRED,
        }
    ),
}


class InvalidMatchTransition(ValueError):
    """Недопустимый переход статуса кандидата дедупликации."""


@dataclass(frozen=True, slots=True)
class MatchScore:
    """Оценка схожести пары: итог, причины и признак жёсткого различия."""

    score: float
    reasons: tuple[str, ...] = ()
    hard_distinct: bool = False


@dataclass(slots=True)
class MatchProposal:
    """Предложение кандидата; статус всегда OPEN — слияние только после подтверждения человека."""

    left_id: str
    right_id: str
    score: float
    reasons: list[str] = field(default_factory=list)
    auto_suggested: bool = False
    entity_type: MatchEntityType = MatchEntityType.PRODUCT
    status: MatchCandidateStatus = MatchCandidateStatus.OPEN


def _title_similarity(left: str | None, right: str | None) -> float:
    """Схожесть названий 0..1 по отсортированным токенам, устойчивая к перестановке слов."""
    a, b = normalize_title(left), normalize_title(right)
    if not a or not b:
        return 0.0
    a_sorted, b_sorted = " ".join(sorted(a.split())), " ".join(sorted(b.split()))
    return SequenceMatcher(None, a_sorted, b_sorted).ratio()


def score_pair(left: dict[str, Any], right: dict[str, Any]) -> MatchScore:
    """Считает схожесть: GTIN решает, иначе взвешиваются код модели, бренд и название."""
    gtin_l, gtin_r = normalize_gtin(left.get("gtin")), normalize_gtin(right.get("gtin"))
    if gtin_l and gtin_r:
        if gtin_l == gtin_r:
            return MatchScore(1.0, ("gtin_equal",))
        return MatchScore(0.0, ("gtin_mismatch",), hard_distinct=True)
    reasons: list[str] = []
    score = 0.0
    codes_l = {c for c in (normalize_model_code(left.get("model_code")), left.get("source_product_code")) if c}
    codes_r = {c for c in (normalize_model_code(right.get("model_code")), right.get("source_product_code")) if c}
    if codes_l & codes_r:
        score += 0.55
        reasons.append("code_equal")
    brand_l, brand_r = normalize_title(left.get("brand")), normalize_title(right.get("brand"))
    if brand_l and brand_l == brand_r:
        score += 0.15
        reasons.append("brand_equal")
    similarity = _title_similarity(left.get("title"), right.get("title"))
    if similarity > 0:
        score += 0.30 * similarity
        reasons.append(f"title_similarity={similarity:.2f}")
    return MatchScore(round(min(score, 1.0), 4), tuple(reasons))


def propose_candidates(
    products: list[dict[str, Any]],
    *,
    auto_threshold: float = DEFAULT_AUTO_THRESHOLD,
    review_threshold: float = DEFAULT_REVIEW_THRESHOLD,
    existing_pairs: set[frozenset[str]] | None = None,
    entity_type: MatchEntityType = MatchEntityType.PRODUCT,
) -> list[MatchProposal]:
    """Предлагает уникальные неупорядоченные пары выше порога review, пропуская уже известные."""
    if review_threshold > auto_threshold:
        raise ValueError("review_threshold не может превышать auto_threshold")
    known = set(existing_pairs or ())
    proposals: list[MatchProposal] = []
    for left, right in combinations(products, 2):
        left_id, right_id = str(left["id"]), str(right["id"])
        pair = frozenset((left_id, right_id))
        if left_id == right_id or pair in known:
            continue
        result = score_pair(left, right)
        if result.hard_distinct or result.score < review_threshold:
            continue
        known.add(pair)
        proposals.append(
            MatchProposal(
                left_id=left_id,
                right_id=right_id,
                score=result.score,
                reasons=list(result.reasons),
                auto_suggested=result.score >= auto_threshold,
                entity_type=entity_type,
            )
        )
    proposals.sort(key=lambda p: (-p.score, p.left_id, p.right_id))
    return proposals


def transition_status(current: MatchCandidateStatus, target: MatchCandidateStatus) -> MatchCandidateStatus:
    """Допускает только OPEN → CONFIRMED_SAME | CONFIRMED_DISTINCT | DEFERRED."""
    if target not in _ALLOWED_TRANSITIONS.get(current, frozenset()):
        raise InvalidMatchTransition(f"Переход {current.value} → {target.value} запрещён")
    return target
