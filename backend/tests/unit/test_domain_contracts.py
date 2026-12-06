"""Unit-тесты Pydantic-контрактов, версионности и независимости статусов."""

from decimal import Decimal
from uuid import uuid4

from pydantic import ValidationError
import pytest

from app.agents.contracts import CatalogExtractionResult, ProductStructuringResult
from app.schemas.domain import (
    FieldEvidenceContract,
    OutboxEventContract,
    ProcessingJobContract,
    ProductCardReviewContract,
    ProductCardVersionContract,
    ProductContract,
    SourceDocumentContract,
    StatusIndependenceContract,
)
from app.schemas.enums import (
    ApprovalStatus,
    MatchCandidateStatus,
    ModerationStatus,
    OutboxStatus,
    PriceSubmissionStatus,
    ProcessingOutcome,
    ProductEntityRole,
    PublicationStatus,
    ScanStatus,
    WorkflowStatus,
)


def test_product_model_rejects_position_identifiers() -> None:
    """Роль MODEL не хранит GTIN/source_product_code на уровне Product."""
    with pytest.raises(ValidationError):
        ProductContract(
            processing_job_id=uuid4(),
            entity_role=ProductEntityRole.MODEL,
            manufacturer_model_code="H67",
            gtin="1234567890123",
        )


def test_product_standalone_allows_gtin() -> None:
    """Продаваемая позиция может нести GTIN на Product."""
    product = ProductContract(
        processing_job_id=uuid4(),
        entity_role=ProductEntityRole.STANDALONE_SELLABLE,
        source_product_code="SKU-1",
        gtin="1234567890123",
    )
    assert product.gtin == "1234567890123"


def test_card_version_edit_resets_approval_to_pending() -> None:
    """Принятая правка создаёт новую версию со статусом PENDING."""
    card = ProductCardVersionContract(
        card_id=uuid4(),
        version=2,
        fingerprint="fp-v2-aaaa",
        approval_status=ApprovalStatus.APPROVED,
    )
    updated = card.with_user_edit(new_fingerprint="fp-v3-bbbb")
    assert updated.version == 3
    assert updated.fingerprint == "fp-v3-bbbb"
    assert updated.approval_status == ApprovalStatus.PENDING


def test_stale_review_is_rejected() -> None:
    """Устаревшее согласование блокируется при расхождении fingerprint."""
    card_id = uuid4()
    card = ProductCardVersionContract(card_id=card_id, version=2, fingerprint="fp-current")
    review = ProductCardReviewContract(
        card_id=card_id,
        version=2,
        fingerprint="fp-old",
        approval_status=ApprovalStatus.APPROVED,
    )
    with pytest.raises(ValueError, match="Устаревшее согласование"):
        review.assert_matches_card(card)


def test_status_axes_are_independent() -> None:
    """Статусы обработки, согласования и маркетплейса задаются раздельно."""
    ok = StatusIndependenceContract(
        processing_outcome=ProcessingOutcome.COMPLETED,
        approval_status=ApprovalStatus.PENDING,
        publication_status=PublicationStatus.NOT_REQUESTED,
        price_submission_status=PriceSubmissionStatus.NOT_REQUESTED,
        moderation_status=ModerationStatus.NOT_APPLICABLE,
    )
    assert ok.approval_status == ApprovalStatus.PENDING
    assert ok.publication_status == PublicationStatus.NOT_REQUESTED

    with pytest.raises(ValidationError):
        StatusIndependenceContract(
            processing_outcome=ProcessingOutcome.FAILED,
            approval_status=ApprovalStatus.APPROVED,
            publication_status=PublicationStatus.CREATED,
            price_submission_status=PriceSubmissionStatus.CONFIRMED,
            moderation_status=ModerationStatus.APPROVED,
        )


def test_verified_version_requires_clean_scan() -> None:
    """Verified VersionId нельзя выставлять до CLEAN."""
    with pytest.raises(ValidationError):
        SourceDocumentContract(
            processing_job_id=uuid4(),
            original_filename="a.pdf",
            content_sha256="a" * 64,
            storage_key="quarantine/a.pdf",
            scan_status=ScanStatus.PENDING,
            verified_object_version_id="v1",
        )


def test_outbox_and_job_idempotency_fields() -> None:
    """Ключи идемпотентности outbox и telegram update_id присутствуют в контрактах."""
    job = ProcessingJobContract(
        workflow_status=WorkflowStatus.AWAITING_UPLOAD,
        telegram_update_id=42,
        max_ai_budget=Decimal("1.5"),
    )
    assert job.telegram_update_id == 42
    event = OutboxEventContract(
        event_type="document.scan_requested",
        idempotency_key="scan:doc:1",
        queue_name="catalog_processing",
        status=OutboxStatus.PENDING,
    )
    assert event.idempotency_key == "scan:doc:1"


def test_agent_contracts_compose_domain_models() -> None:
    """Контракты агентов принимают доменные сущности без лишних полей."""
    evidence = FieldEvidenceContract(processing_job_id=uuid4(), target_field="brand_name")
    extraction = CatalogExtractionResult(processing_job_id=evidence.processing_job_id, evidence=[evidence])
    structuring = ProductStructuringResult(
        products=[
            ProductContract(
                processing_job_id=evidence.processing_job_id,
                entity_role=ProductEntityRole.MODEL,
                manufacturer_model_code="H67",
            )
        ]
    )
    assert len(extraction.evidence) == 1
    assert structuring.products[0].entity_role == ProductEntityRole.MODEL
    assert MatchCandidateStatus.OPEN.value == "OPEN"
