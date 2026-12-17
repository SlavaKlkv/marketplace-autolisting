"""Финализация задачи: сопоставление товаров и генерация карточек."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import select

from app.config import get_settings
from app.logging_config import get_logger
from app.models import ProcessingJob, Product, SourceDocument
from app.providers.text_router import ProviderCycleExhausted
from app.schemas.enums import ProcessingOutcome, WorkflowStatus
from app.services.cancellation import OperationCancelledError, OperationPausedError, OperationStoppedError
from app.services.job_pipeline.card_source_linking import link_evidence_to_products
from app.services.job_pipeline.cards import build_text_provider, generate_cards_for_job
from app.services.job_pipeline.field_governance import analyze_job_anomalies
from app.services.job_pipeline.matching import (
    collapse_exact_identity_duplicates,
    match_and_merge_job_products,
    match_and_merge_within_document,
    product_document_id,
)
from app.services.job_pipeline.media_reconcile import reconcile_sku_named_media
from app.workers.stages.helpers import (
    _finalize_interrupted_job,
    _pause_for_ai_decision,
    _pause_job_for_user,
)
from app.workers.worker_db import get_worker_sync_session_factory

logger = get_logger(__name__)


def _merge_within_documents(session: Any, *, job_id: str, job_uuid: UUID) -> int:
    """Сопоставление товаров внутри каждого документа — всегда, без флага.

    Дубли одного файла (одинаковый SKU/GTIN/название) сливаются в одну карточку,
    разные товары документа остаются раздельными.
    """
    products = list(
        session.execute(
            select(Product).where(Product.processing_job_id == job_uuid).order_by(Product.created_at)
        ).scalars()
    )
    by_document: dict[str, list[UUID]] = {}
    for product in products:
        doc_key = product_document_id(product)
        if doc_key:
            by_document.setdefault(doc_key, []).append(product.id)
    merged = 0
    for doc_key, ids in by_document.items():
        if len(ids) < 2:
            continue
        try:
            document_uuid = UUID(doc_key)
        except ValueError:
            continue
        summary = match_and_merge_within_document(
            session, job_id=job_uuid, document_id=document_uuid, new_product_ids=ids
        )
        merged += summary.auto_merged
    if merged:
        logger.info("finalize_within_document_merged", job_id=job_id, merged=merged)
        session.commit()
    return merged


def _merge_job_products(
    session: Any,
    settings: Any,
    *,
    job_id: str,
    job_uuid: UUID,
) -> None:
    """Сопоставление товаров: сначала внутри документа (всегда), потом кросс-документное (флаг)."""
    _merge_within_documents(session, job_id=job_id, job_uuid=job_uuid)
    identity_collapsed = 0
    if settings.cross_document_match_enabled:
        # 1) Жёсткая идентичность (SKU/GTIN) — независимо от порядка файлов и шума model_code.
        identity_collapsed = collapse_exact_identity_duplicates(session, job_id=job_uuid)
        if identity_collapsed:
            logger.info("finalize_identity_collapse", job_id=job_id, merged=identity_collapsed)
            session.commit()
    else:
        logger.info("finalize_product_match_skipped", job_id=job_id)
    product_ids = list(
        session.execute(
            select(Product.id).where(Product.processing_job_id == job_uuid).order_by(Product.created_at)
        ).scalars()
    )
    if settings.cross_document_match_enabled:
        # 2) Fuzzy / filename / LLM — для оставшихся пар без точного SKU.
        if len(product_ids) > 1:
            match_summary = match_and_merge_job_products(
                session,
                job_id=job_uuid,
                new_product_ids=product_ids[1:],
                provider=build_text_provider(settings),
            )
            match_summary.identity_collapsed = identity_collapsed
            session.commit()
        # 3) Фото с SKU в имени → media каталожного товара, ложные photo-карточки suppress.
        reconcile = reconcile_sku_named_media(session, job_id=job_uuid)
        if reconcile.media_relinked or reconcile.products_suppressed:
            logger.info(
                "finalize_media_reconcile",
                job_id=job_id,
                media_relinked=reconcile.media_relinked,
                products_suppressed=reconcile.products_suppressed,
            )
            session.commit()


def _generate_cards_with_controls(
    session: Any,
    settings: Any,
    *,
    job: Any,
    job_id: str,
    job_uuid: UUID,
    document_id: UUID,
) -> tuple[int | None, dict[str, str] | None]:
    """Генерирует карточки, переводя управляющие исключения в статус-ответ.

    Возвращает `(cards, None)` либо `(None, control_response)`.
    """
    try:
        cards = generate_cards_for_job(
            session,
            settings,
            job=job,
            document_id=document_id,
            input_fp="job_finalized",
            max_cards=settings.pipeline_max_cards,
            commit_progress=True,
        )
        return cards, None
    except ProviderCycleExhausted:
        _pause_for_ai_decision(session, job_id=job_uuid, document_id=document_id)
        return None, {"status": "awaiting_ai", "job_id": job_id}
    except OperationPausedError:
        return None, _pause_job_for_user(session, job=job, document_id=document_id)
    except OperationStoppedError:
        return None, _finalize_interrupted_job(
            session,
            job=job,
            reason_code="STOPPED_BY_USER",
            reason_message="Обработка остановлена пользователем; готовые карточки сохранены.",
            cancel_if_empty=True,
        )
    except OperationCancelledError:
        job.workflow_status = WorkflowStatus.CANCELLED.value
        job.processing_outcome = ProcessingOutcome.CANCELLED.value
        session.commit()
        return None, {"status": "cancelled", "job_id": job_id}
    except SoftTimeLimitExceeded:
        logger.warning("finalize_job_products_soft_time_limit", job_id=job_id)
        return None, _finalize_interrupted_job(
            session,
            job=job,
            reason_code="SOFT_TIME_LIMIT_EXCEEDED",
            reason_message="Превышен лимит времени воркера; уже созданные карточки доступны для проверки.",
        )


def run_finalize_job_products(job_id: str) -> dict[str, str]:
    """После всех файлов сопоставляет товары и только затем создаёт карточки."""
    settings = get_settings()
    _, session_factory = get_worker_sync_session_factory()
    with session_factory() as session:
        job_uuid = UUID(job_id)
        session.info["processing_job_id"] = job_uuid
        job = session.get(ProcessingJob, job_uuid)
        if job is None or job.workflow_status == WorkflowStatus.CANCELLED.value:
            return {"status": "cancelled", "job_id": job_id}
        if job.workflow_status != WorkflowStatus.MATCHING.value:
            return {"status": "superseded", "job_id": job_id}
        _merge_job_products(session, settings, job_id=job_id, job_uuid=job_uuid)
        product_ids = list(
            session.execute(
                select(Product.id).where(Product.processing_job_id == job_uuid).order_by(Product.created_at)
            ).scalars()
        )
        document_id = session.execute(
            select(SourceDocument.id).where(SourceDocument.processing_job_id == job_uuid).limit(1)
        ).scalar_one_or_none()
        # Привязываем evidence всех документов к товарам до генерации карточек,
        # чтобы `sources_for_card` отдавал источники конкретной карточки.
        link_evidence_to_products(session, job_id=job_uuid)
        session.commit()
        if document_id is not None:
            analyze_job_anomalies(session, job_id=job_uuid, document_id=document_id, stage_run_id=None, conflicts=[])
            session.commit()
        job.workflow_status = WorkflowStatus.GENERATING_CARDS.value
        session.commit()
        if not product_ids:
            job.workflow_status = WorkflowStatus.DONE.value
            job.processing_outcome = ProcessingOutcome.COMPLETED_WITH_ERRORS.value
            session.commit()
            return {"status": "empty", "job_id": job_id}
        if document_id is None:
            document_id = session.execute(
                select(SourceDocument.id).where(SourceDocument.processing_job_id == job_uuid).limit(1)
            ).scalar_one()
        cards, control_result = _generate_cards_with_controls(
            session, settings, job=job, job_id=job_id, job_uuid=job_uuid, document_id=document_id
        )
        if control_result is not None:
            return control_result
        job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
        job.processing_outcome = (
            ProcessingOutcome.COMPLETED_WITH_ERRORS.value
            if (job.settings_snapshot or {}).get("failed_documents")
            or (job.settings_snapshot or {}).get("missing_uploads")
            else ProcessingOutcome.COMPLETED.value
        )
        session.commit()
        return {"status": "completed", "job_id": job_id, "cards": str(cards)}
