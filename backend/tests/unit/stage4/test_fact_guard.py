"""HARD: внешние и AI-значения никогда не перезаписывают факты без подтверждения."""

import itertools
from typing import Any
from uuid import uuid4

import pytest

from app.domain.fact_guard import FactOverwriteBlocked, apply_confirmed_fact, apply_evidence, can_overwrite
from app.schemas.domain import FieldEvidenceContract
from app.schemas.enums import AssociationStatus, EvidenceSourceType, FactConfirmationSource

UNTRUSTED = (EvidenceSourceType.EXTERNAL_WEB, EvidenceSourceType.AI_GENERATED)
TRUSTED = (EvidenceSourceType.SOURCE_DOCUMENT, EvidenceSourceType.USER_INPUT)
NOT_CONFIRMED = (AssociationStatus.UNLINKED, AssociationStatus.CANDIDATE, AssociationStatus.REJECTED)


@pytest.mark.parametrize(
    ("source", "status", "confirmation"),
    list(
        itertools.product(
            UNTRUSTED,
            list(AssociationStatus),
            [FactConfirmationSource.NONE, FactConfirmationSource.SOURCE_DOCUMENT_RULE],
        )
    ),
)
def test_untrusted_never_overwrites_without_user_confirmation(
    source: EvidenceSourceType, status: AssociationStatus, confirmation: FactConfirmationSource
) -> None:
    assert not can_overwrite(source_type=source, association_status=status, confirmation_source=confirmation)
    facts = {"title": "Оригинал"}
    with pytest.raises(FactOverwriteBlocked):
        apply_confirmed_fact(
            facts,
            "title",
            "Подмена",
            source_type=source,
            association_status=status,
            confirmation_source=confirmation,
        )
    assert facts == {"title": "Оригинал"}


@pytest.mark.parametrize("source", UNTRUSTED)
@pytest.mark.parametrize("status", [s for s in AssociationStatus if s != AssociationStatus.CONFIRMED])
def test_untrusted_not_confirmed_blocked_even_with_user_flag(
    source: EvidenceSourceType, status: AssociationStatus
) -> None:
    assert not can_overwrite(
        source_type=source, association_status=status, confirmation_source=FactConfirmationSource.USER_CONFIRMED
    )


@pytest.mark.parametrize("source", TRUSTED)
@pytest.mark.parametrize("status", NOT_CONFIRMED)
def test_trusted_requires_confirmed_status(source: EvidenceSourceType, status: AssociationStatus) -> None:
    assert not can_overwrite(source_type=source, association_status=status)


@pytest.mark.parametrize("source", TRUSTED)
def test_trusted_confirmed_may_write(source: EvidenceSourceType) -> None:
    facts = {"a": 1}
    updated = apply_confirmed_fact(
        facts, "title", "Новое", source_type=source, association_status=AssociationStatus.CONFIRMED
    )
    assert updated == {"a": 1, "title": "Новое"} and facts == {"a": 1}


@pytest.mark.parametrize("source", UNTRUSTED)
def test_untrusted_confirmed_by_user_may_write(source: EvidenceSourceType) -> None:
    assert can_overwrite(
        source_type=source,
        association_status=AssociationStatus.CONFIRMED,
        confirmation_source=FactConfirmationSource.USER_CONFIRMED,
    )


def _evidence(source: EvidenceSourceType, status: AssociationStatus, **kw: Any) -> FieldEvidenceContract:
    return FieldEvidenceContract(
        processing_job_id=uuid4(), target_field="color", source_type=source, association_status=status, **kw
    )


def test_apply_evidence_paths() -> None:
    ok = _evidence(EvidenceSourceType.SOURCE_DOCUMENT, AssociationStatus.CONFIRMED, normalized_candidate="red")
    assert apply_evidence({}, ok) == {"color": "red"}
    raw_only = _evidence(EvidenceSourceType.USER_INPUT, AssociationStatus.CONFIRMED, raw_value="Red")
    assert apply_evidence({}, raw_only) == {"color": "Red"}
    web = _evidence(EvidenceSourceType.EXTERNAL_WEB, AssociationStatus.CONFIRMED, normalized_candidate="x")
    with pytest.raises(FactOverwriteBlocked):
        apply_evidence({"color": "red"}, web)
    assert apply_evidence({}, web, confirmation_source=FactConfirmationSource.USER_CONFIRMED) == {"color": "x"}
