"""Условный этап `web_enrichment` (после `product_matching` и до `card_content`).

Запускается точечно ТОЛЬКО для товаров, у которых одновременно:
1. Есть пригодный внешний ключ (`gtin` или `brand_name + manufacturer_model_code`).
2. По шаблону товара есть незаполненные non-price поля (`blocking`/`advisory`) или `category` не определена.

Цены и остатки никогда не берутся из сети. Все найденные значения сохраняются строго
как кандидаты (`FieldEvidence` + `ambiguities` → `FieldReviewItem`) под `fact_guard`,
чтобы без подтверждения оператора они не попадали в публикацию.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.enrichment.safe_enrichment import SafeEnrichmentService
from app.enrichment.url_policy import UrlPolicy
from app.logging_config import get_logger
from app.models import FieldEvidence, ProcessingJob, Product
from app.providers.page_fetcher import PolicyPageFetcher
from app.providers.web_search import build_search_provider
from app.schemas.enums import (
    AssociationStatus,
    EnrichmentMode,
    EvidenceSourceType,
    ExtractionRoute,
    StageRunStatus,
    WorkflowStatus,
)
from app.services.job_pipeline.field_governance import (
    NON_ENRICHABLE_FIELDS,
    SEVERITY_ADVISORY,
    _append_ambiguity,
    missing_template_fields,
)
from app.services.job_pipeline.stages import commit_if_enabled, finish_stage, start_stage

logger = get_logger(__name__)


@dataclass(slots=True)
class WebEnrichmentSummary:
    """Итоги условного этапа веб-обогащения."""

    eligible: int = 0
    enriched: int = 0
    candidates: int = 0
    skipped_reason: str | None = None


def has_external_lookup_key(product: Product) -> bool:
    """Есть ли у товара пригодный внешний ключ: GTIN или пара `brand + model_code`."""
    if product.gtin and product.gtin.strip():
        return True
    return bool(
        product.brand_name
        and product.brand_name.strip()
        and product.manufacturer_model_code
        and product.manufacturer_model_code.strip()
    )


def enrichable_missing_fields(product: Product) -> list[str]:
    """Возвращает список незаполненных полей шаблона, допустимых для поиска в сети (без цен и остатков)."""
    missing_blocking, missing_advisory = missing_template_fields(product, category_code=product.category_code)
    fields: list[str] = []
    for field in (*missing_blocking, *missing_advisory):
        if field.lower() in NON_ENRICHABLE_FIELDS:
            continue
        if field not in fields:
            fields.append(field)
    if (not product.category_code or product.category_code.upper() == "UNCATEGORIZED") and "category" not in fields:
        fields.append("category")
    return fields


def _query_terms_for_product(product: Product) -> list[str]:
    terms: list[str] = []
    if product.gtin and product.gtin.strip():
        terms.append(product.gtin.strip())
    if product.brand_name and product.brand_name.strip():
        terms.append(product.brand_name.strip())
    if product.manufacturer_model_code and product.manufacturer_model_code.strip():
        terms.append(product.manufacturer_model_code.strip())
    return terms


def _build_web_enrichment_service(settings: Settings) -> SafeEnrichmentService | None:
    if not settings.external_search_enabled or (
        not settings.enrichment_search_api_key.strip() and not settings.enrichment_searxng_url.strip()
    ):
        return None
    policy = UrlPolicy()
    return SafeEnrichmentService(
        search=build_search_provider(settings),
        fetcher=PolicyPageFetcher(policy),
        policy=policy,
        external_search_enabled=settings.external_search_enabled,
    )


def run_web_enrichment_for_job(
    session: Session,
    settings: Settings,
    *,
    job: ProcessingJob,
    document_id: UUID,
    input_fp: str,
    commit_progress: bool = False,
) -> WebEnrichmentSummary:
    """Условный этап `web_enrichment` с записью в `processing_stage_runs` и собственным статусом."""
    summary = WebEnrichmentSummary()
    snapshot = job.enrichment_settings_snapshot if isinstance(job.enrichment_settings_snapshot, dict) else {}
    search_enabled = bool(snapshot.get("external_search_enabled", settings.external_search_enabled))

    stage_run = start_stage(
        session, job_id=job.id, document_id=document_id, stage_name="web_enrichment", input_fp=input_fp
    )
    if not search_enabled:
        summary.skipped_reason = "external_search_disabled"
        finish_stage(stage_run, status=StageRunStatus.SKIPPED, checkpoint={"reason": summary.skipped_reason})
        commit_if_enabled(session, commit_progress)
        return summary

    service = _build_web_enrichment_service(settings)
    if service is None:
        summary.skipped_reason = "search_provider_unconfigured"
        finish_stage(stage_run, status=StageRunStatus.SKIPPED, checkpoint={"reason": summary.skipped_reason})
        commit_if_enabled(session, commit_progress)
        return summary

    products = list(session.execute(select(Product).where(Product.processing_job_id == job.id)).scalars())
    eligible_targets: list[tuple[Product, list[str]]] = []
    for prod in products:
        if not has_external_lookup_key(prod):
            continue
        target_fields = enrichable_missing_fields(prod)
        if not target_fields:
            continue
        eligible_targets.append((prod, target_fields))

    summary.eligible = len(eligible_targets)
    if not eligible_targets:
        summary.skipped_reason = "no_eligible_products"
        finish_stage(
            stage_run,
            status=StageRunStatus.SKIPPED,
            checkpoint={"reason": summary.skipped_reason, "eligible": 0},
        )
        commit_if_enabled(session, commit_progress)
        return summary

    job.workflow_status = WorkflowStatus.WEB_ENRICHMENT.value
    commit_if_enabled(session, commit_progress)

    for idx, (prod, target_fields) in enumerate(eligible_targets, start=1):
        query_terms = _query_terms_for_product(prod)
        try:
            enrichment_result = service.enrich(
                processing_job_id=job.id,
                product_id=prod.id,
                query_terms=query_terms,
                target_fields=target_fields,
                known_facts={},
                mode=EnrichmentMode.SAFE_ENRICHMENT,
            )
        except (httpx.HTTPError, ValueError, RuntimeError) as exc:
            logger.warning("web_enrichment_product_failed", product_id=str(prod.id), error=str(exc))
            continue

        product_candidates = 0
        for item in enrichment_result.candidates:
            field_name = str(item.get("target_field") or "").strip()
            if not field_name or field_name.lower() in NON_ENRICHABLE_FIELDS:
                continue
            val = str(item.get("normalized_candidate") or item.get("raw_value") or "").strip()
            if not val:
                continue
            session.add(
                FieldEvidence(
                    processing_job_id=job.id,
                    source_document_id=document_id,
                    processing_stage_run_id=stage_run.id,
                    target_field=field_name,
                    association_status=AssociationStatus.CANDIDATE.value,
                    source_type=EvidenceSourceType.EXTERNAL_WEB.value,
                    raw_value=str(item.get("raw_value") or val),
                    normalized_candidate=val,
                    source_locator=str(item.get("source_url") or "external_web"),
                    extraction_route=ExtractionRoute.DETERMINISTIC.value,
                )
            )
            _append_ambiguity(
                prod,
                {
                    "category": "term_ambiguity",
                    "field": field_name,
                    "question": f"Найдено в сети значение для '{field_name}': {val}. Подтвердить?",
                    "severity": SEVERITY_ADVISORY,
                    "options": [val],
                    "default_choice": val,
                },
            )
            product_candidates += 1
            summary.candidates += 1

        if product_candidates:
            summary.enriched += 1
        stage_run.checkpoint = {
            "items_done": idx,
            "items_total": summary.eligible,
            "enriched": summary.enriched,
            "candidates": summary.candidates,
        }
        commit_if_enabled(session, commit_progress)

    finish_stage(
        stage_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint={
            "eligible": summary.eligible,
            "enriched": summary.enriched,
            "candidates": summary.candidates,
        },
    )
    commit_if_enabled(session, commit_progress)
    return summary
