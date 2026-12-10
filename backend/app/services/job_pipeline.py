"""После `source_parse`: extract → structure → card_content до READY_FOR_REVIEW.

Публикация на маркетплейс и автосогласование сюда не входят — это шаг оператора.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
import time
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.card_content import CardContentAgent, ProviderCardGenerator
from app.agents.catalog_extraction import CatalogExtractionAgent
from app.agents.contracts import CardContentInput
from app.agents.product_structuring import ProductStructuringAgent
from app.config import Settings
from app.errors import AppError
from app.models import (
    DocumentBlock,
    FieldEvidence,
    ProcessingIssue,
    ProcessingJob,
    ProcessingStageRun,
    Product,
    ProductCard,
    ProductComponent,
    ProductVariant,
    SourceDocument,
)
from app.parsers.fingerprint import content_fingerprint
from app.providers.openrouter import OpenRouterChatProvider
from app.providers.vlm import OpenRouterVisionProvider, iter_pdf_pages_jpeg
from app.schemas.enums import ProcessingOutcome, ProductEntityRole, StageRunStatus, WorkflowStatus
from app.services.ai_budget import AIBudgetService
from app.services.card_versioning import create_card, refresh_job_review_status
from app.services.content_profile import ContentProfileContract, resolve_content_profile
from app.services.localization import build_locales
from app.services.s3 import S3StorageService

_DEFAULT_MAX_CARDS = 50


def _content_profile(settings: Settings) -> ContentProfileContract:
    for directory in (
        Path(settings.content_profiles_dir),
        Path(__file__).resolve().parents[3] / "configs" / "content_profiles",
    ):
        if directory.is_dir():
            return resolve_content_profile(directory, settings.content_profile_code)
    return resolve_content_profile(Path("/nonexistent"), settings.content_profile_code)


@dataclass(slots=True)
class PipelineResult:
    """Сводка подготовки карточек для ответа Celery-задачи."""

    evidence: int = 0
    products: int = 0
    variants: int = 0
    cards: int = 0


def _commit_if_enabled(session: Session, commit_progress: bool) -> None:
    """Фиксирует промежуточный прогресс в БД, если включён режим живого обновления."""
    session.flush()
    if commit_progress:
        session.commit()


def _start_stage(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID | None,
    stage_name: str,
    input_fp: str | None = None,
) -> ProcessingStageRun:
    run = ProcessingStageRun(
        processing_job_id=job_id,
        source_document_id=document_id,
        stage_name=stage_name,
        status=StageRunStatus.RUNNING.value,
        attempt=1,
        input_fingerprint=input_fp,
        checkpoint={},
        started_at=datetime.now(UTC),
    )
    session.add(run)
    session.flush()
    return run


def _finish_stage(
    run: ProcessingStageRun,
    *,
    status: StageRunStatus,
    checkpoint: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    run.status = status.value
    run.finished_at = datetime.now(UTC)
    if checkpoint is not None:
        run.checkpoint = checkpoint
    if error:
        run.error_code = "PIPELINE_STAGE_FAILED"
        run.error_message = error[:1000]


def _blocks_as_dicts(blocks: list[DocumentBlock]) -> list[dict[str, Any]]:
    return [
        {
            "block_family": block.block_family,
            "block_type": block.block_type,
            "source_locator": block.source_locator,
            "raw_content": block.raw_content or "",
            "metadata": dict(block.metadata_json or {}),
        }
        for block in blocks
    ]


def _catalog_hint_from_filename(filename: str | None) -> tuple[str, str]:
    """Бренд и тематический заголовок из имени файла каталога (без расширения)."""
    stem = Path(filename or "Catalog").stem.strip() or "Catalog"
    # Убираем типичные префиксы вроде «QIXIN-2026 First Quarter …»
    cleaned = " ".join(stem.replace("_", " ").replace("-", " ").split())
    brand = cleaned.split()[0] if cleaned else "Catalog"
    return brand[:80], cleaned[:200]


def _synthetic_rows_from_pages(
    blocks: list[dict[str, Any]],
    *,
    limit: int,
    filename: str | None = None,
) -> list[dict[str, Any]]:
    """Если таблиц нет — по одной строке на страницу (в т.ч. скан без текста)."""
    brand, catalog_title = _catalog_hint_from_filename(filename)
    rows: list[dict[str, Any]] = []
    for index, block in enumerate(blocks):
        if block.get("block_type") not in {"pdf_page", "paragraph", "document"} and block.get("block_family") not in {
            "page",
            "text",
        }:
            continue
        text = str(block.get("raw_content") or "").strip()
        meta = block.get("metadata") or {}
        page_no = meta.get("page_number") or (index + 1)
        locator = str(block.get("source_locator") or f"page={page_no}")
        title = next((line.strip() for line in text.splitlines() if line.strip()), "")
        if not title:
            title = f"{catalog_title} — page {page_no}"
        description = (
            text[:2000]
            if text
            else (
                f"Source page {page_no} from {filename or 'catalog'} ({locator}). "
                "Scanned page without text layer — review and enrich before eBay publish."
            )
        )
        rows.append(
            {
                "title": title[:240],
                "source_product_code": f"P{int(page_no):04d}",
                "brand": brand,
                "description": description,
                "category": catalog_title,
            }
        )
        if len(rows) >= limit:
            break
    return rows


def _persist_evidence(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID,
    agent_result: Any,
) -> int:
    count = 0
    for item in agent_result.evidence:
        session.add(
            FieldEvidence(
                id=item.id,
                processing_job_id=job_id,
                source_document_id=document_id,
                processing_stage_run_id=stage_run_id,
                target_field=item.target_field,
                association_status=item.association_status.value
                if hasattr(item.association_status, "value")
                else str(item.association_status),
                source_type=item.source_type.value if hasattr(item.source_type, "value") else str(item.source_type),
                raw_value=item.raw_value,
                normalized_candidate=item.normalized_candidate,
                source_locator=agent_result.evidence_locators.get(str(item.id)),
                extraction_route=item.extraction_route.value
                if hasattr(item.extraction_route, "value")
                else str(item.extraction_route),
            )
        )
        count += 1
    for issue in agent_result.issues:
        session.add(
            ProcessingIssue(
                processing_job_id=job_id,
                source_document_id=document_id,
                stage_run_id=stage_run_id,
                scope_type="document",
                severity="WARNING",
                code=str(issue.get("type") or "EXTRACT_ISSUE"),
                message=str(issue)[:1000],
                retryable=True,
                details=dict(issue),
            )
        )
    session.flush()
    return count


def _persist_catalog(session: Session, *, structured: Any) -> tuple[int, int]:
    products = 0
    variants = 0
    for contract in structured.products:
        session.add(
            Product(
                id=contract.id,
                processing_job_id=contract.processing_job_id,
                entity_role=contract.entity_role.value
                if hasattr(contract.entity_role, "value")
                else str(contract.entity_role),
                manufacturer_model_code=contract.manufacturer_model_code,
                brand_name=contract.brand_name,
                manufacturer_name=contract.manufacturer_name,
                title_raw=contract.title_raw,
                title_normalized=contract.title_normalized,
                source_product_code=contract.source_product_code,
                gtin=contract.gtin,
                source_price_amount=contract.source_price_amount,
                source_price_currency=contract.source_price_currency,
                attributes=dict(contract.attributes or {}),
                source_metadata_raw=dict(contract.source_metadata_raw or {}),
            )
        )
        products += 1
    for contract in structured.variants:
        session.add(
            ProductVariant(
                id=contract.id,
                product_id=contract.product_id,
                source_product_code=contract.source_product_code,
                gtin=contract.gtin,
                title_raw=contract.title_raw,
                source_price_amount=contract.source_price_amount,
                source_price_currency=contract.source_price_currency,
                price_qualifier=contract.price_qualifier,
                price_basis=contract.price_basis,
                attributes=dict(contract.attributes or {}),
                source_metadata_raw={},
            )
        )
        variants += 1
    for contract in structured.components:
        session.add(
            ProductComponent(
                id=contract.id,
                parent_product_id=contract.parent_product_id,
                component_product_id=contract.component_product_id,
                component_variant_id=contract.component_variant_id,
                relation_type=contract.relation_type,
                quantity=contract.quantity,
            )
        )
    session.flush()
    return products, variants


def _facts_for_product(product: Product, variant: ProductVariant | None) -> dict[str, Any]:
    facts: dict[str, Any] = {}
    title = (variant.title_raw if variant and variant.title_raw else None) or product.title_raw
    title = title or product.title_normalized
    if title:
        facts["title"] = title
    brand = product.brand_name
    if brand:
        facts["brand"] = brand
    code = (variant.source_product_code if variant else None) or product.source_product_code
    if code:
        facts["sku"] = code
        facts["source_product_code"] = code
    gtin = (variant.gtin if variant else None) or product.gtin
    if gtin:
        facts["gtin"] = gtin
    amount = (variant.source_price_amount if variant and variant.source_price_amount is not None else None) or (
        product.source_price_amount
    )
    currency = (variant.source_price_currency if variant and variant.source_price_currency else None) or (
        product.source_price_currency
    )
    if amount is not None:
        facts["price"] = format(amount, "f")
    if currency:
        facts["currency"] = currency
    if product.manufacturer_model_code:
        facts["model_code"] = product.manufacturer_model_code
    # description/category и прочие колонки строки лежат в attributes варианта —
    # без них генератор подставляет title в description и UI показывает дубль.
    for attr_source in (product.attributes, variant.attributes if variant else None):
        if not isinstance(attr_source, dict):
            continue
        for key, value in attr_source.items():
            if key in facts or value is None:
                continue
            if isinstance(value, str):
                cleaned = value.strip()
                if cleaned:
                    facts[key] = cleaned
            elif isinstance(value, (int, float, bool)):
                facts[key] = value
    return facts


def _record_pipeline_issue(
    session: Session,
    *,
    job_id: UUID,
    document_id: UUID,
    stage_run_id: UUID,
    scope_type: str,
    code: str,
    message: str,
    severity: str = "WARNING",
    retryable: bool = True,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        ProcessingIssue(
            processing_job_id=job_id,
            source_document_id=document_id,
            stage_run_id=stage_run_id,
            scope_type=scope_type,
            severity=severity,
            code=code,
            message=message[:1000],
            retryable=retryable,
            details=details or {},
        )
    )


def _vlm_call_cost(model: str) -> Decimal:
    return Decimal("0") if ":free" in model else Decimal("0.01")


def _build_card_agent(settings: Settings, profile: ContentProfileContract) -> CardContentAgent:
    api_key = settings.openrouter_api_key.strip()
    model = settings.openrouter_text_model.strip()
    if api_key and model:
        provider = OpenRouterChatProvider(
            api_key=api_key,
            model=model,
            url=settings.openrouter_chat_completions_url,
        )
        return CardContentAgent(profile=profile, generator=ProviderCardGenerator(provider))
    return CardContentAgent(profile=profile)


def _extract_rows_via_vlm(
    session: Session,
    settings: Settings,
    *,
    job_id: UUID,
    document: SourceDocument,
    blocks: list[dict[str, Any]],
    extract_run: ProcessingStageRun,
    content: bytes | None,
    commit_progress: bool = False,
) -> list[dict[str, Any]]:
    """Извлекает товары через OpenRouter VLM для сканов PDF (без текстового слоя) и изображений."""
    stage_run_id = extract_run.id
    api_key = settings.openrouter_api_key.strip()
    if not api_key:
        return []

    text_threshold = getattr(settings, "ocr_native_char_threshold", 200)
    pdf_pages: list[tuple[int, str]] = []
    image_blocks: list[dict[str, Any]] = []
    for index, block in enumerate(blocks):
        btype = block.get("block_type")
        if btype == "pdf_page":
            raw_text = str(block.get("raw_content") or "").strip()
            if len(raw_text) < text_threshold:
                meta = block.get("metadata") or {}
                page_no = int(meta.get("page_number") or (index + 1))
                pdf_pages.append((page_no, str(block.get("source_locator") or f"page={page_no}")))
        elif btype == "image":
            image_blocks.append(block)

    if not pdf_pages and not image_blocks:
        return []

    raw_bytes = content
    if raw_bytes is None:
        try:
            raw_bytes = S3StorageService(settings).get_object_bytes(
                bucket=settings.s3_quarantine_bucket,
                key=document.storage_key,
                version_id=document.verified_object_version_id,
            )
        except Exception as exc:  # noqa: BLE001
            _record_pipeline_issue(
                session,
                job_id=job_id,
                document_id=document.id,
                stage_run_id=stage_run_id,
                scope_type="document",
                code="VLM_SOURCE_UNAVAILABLE",
                message=f"Не удалось получить исходный файл для VLM: {exc}",
            )
            return []

    budget = AIBudgetService(session)
    call_cost = _vlm_call_cost(settings.vlm_primary_model)
    target_iter: Iterator[tuple[int | None, bytes, str, str]]
    total_targets = 0

    if pdf_pages:
        total_targets = len(pdf_pages)
        locator_by_page = dict(pdf_pages)
        pdf_bytes = raw_bytes

        def _iter_pdf_targets() -> Iterator[tuple[int | None, bytes, str, str]]:
            try:
                for page_no, img_bytes in iter_pdf_pages_jpeg(
                    pdf_bytes,
                    page_numbers=[page_no for page_no, _ in pdf_pages],
                ):
                    if img_bytes:
                        yield page_no, img_bytes, "image/jpeg", locator_by_page.get(page_no, f"page={page_no}")
            except Exception as exc:  # noqa: BLE001
                _record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="document",
                    code="VLM_PDF_RENDER_FAILED",
                    message=f"Не удалось отрендерить страницы PDF для VLM: {exc}",
                )

        target_iter = _iter_pdf_targets()
    else:
        mime = document.detected_mime_type or document.declared_mime_type or "image/jpeg"
        locator = str(image_blocks[0].get("source_locator") or f"{document.original_filename}:image:0")
        total_targets = 1
        target_iter = iter([(None, raw_bytes, mime, locator)])

    vlm = OpenRouterVisionProvider(
        api_key=api_key,
        primary_model=settings.vlm_primary_model,
        fallback_model=settings.vlm_fallback_model,
        url=settings.openrouter_chat_completions_url,
        timeout_seconds=settings.vlm_request_timeout_seconds,
    )

    extracted_rows: list[dict[str, Any]] = []
    if total_targets > 0:
        extract_run.checkpoint = {
            **dict(extract_run.checkpoint or {}),
            "items_done": 0,
            "items_total": total_targets,
            "vlm_rows": 0,
        }
        _commit_if_enabled(session, commit_progress)

    started_at = time.monotonic()
    consecutive_failures = 0
    processed_pages = 0

    try:
        for idx, (target_page_no, img_bytes, mime, locator) in enumerate(target_iter, start=1):
            elapsed = time.monotonic() - started_at
            if elapsed >= settings.vlm_stage_max_seconds:
                _record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="document",
                    code="VLM_TIME_BUDGET_EXCEEDED",
                    message=(
                        f"Превышен лимит времени VLM ({settings.vlm_stage_max_seconds} с); "
                        f"обработано {processed_pages} из {total_targets}."
                    ),
                    retryable=True,
                    details={
                        "processed_pages": processed_pages,
                        "total_pages": total_targets,
                        "elapsed_seconds": round(elapsed, 2),
                    },
                )
                extract_run.checkpoint = {
                    **dict(extract_run.checkpoint or {}),
                    "items_done": processed_pages,
                    "items_total": total_targets,
                    "vlm_rows": len(extracted_rows),
                }
                _commit_if_enabled(session, commit_progress)
                break

            try:
                budget.reserve(
                    processing_job_id=job_id,
                    provider=vlm.provider_name,
                    model_id=settings.vlm_primary_model,
                    operation="vlm_catalog_extract",
                    amount=call_cost,
                    currency_code=settings.ai_budget_currency,
                    request_fingerprint=content_fingerprint("vlm", str(document.id), locator),
                )
            except AppError as exc:
                _record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="document",
                    code=exc.code,
                    message=exc.message,
                    retryable=exc.retryable,
                )
                extract_run.checkpoint = {
                    **dict(extract_run.checkpoint or {}),
                    "items_done": idx,
                    "items_total": total_targets,
                    "vlm_rows": len(extracted_rows),
                }
                _commit_if_enabled(session, commit_progress)
                break

            try:
                products = vlm.extract_products_from_image(
                    img_bytes,
                    mime_type=mime,
                    filename=document.original_filename,
                    page_number=target_page_no,
                )
                extracted_rows.extend(products)
                consecutive_failures = 0
            except Exception as exc:  # noqa: BLE001
                consecutive_failures += 1
                _record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="page",
                    code="VLM_PAGE_EXTRACT_FAILED",
                    message=f"Ошибка VLM на {locator}: {exc}",
                    details={"locator": locator, "page_number": target_page_no},
                )

            processed_pages = idx
            extract_run.checkpoint = {
                **dict(extract_run.checkpoint or {}),
                "items_done": idx,
                "items_total": total_targets,
                "vlm_rows": len(extracted_rows),
            }
            _commit_if_enabled(session, commit_progress)

            if consecutive_failures >= settings.vlm_max_consecutive_failures:
                _record_pipeline_issue(
                    session,
                    job_id=job_id,
                    document_id=document.id,
                    stage_run_id=stage_run_id,
                    scope_type="document",
                    code="VLM_CIRCUIT_BREAKER_OPEN",
                    message=(
                        f"VLM остановлена после {consecutive_failures} последовательных ошибок; "
                        f"обработано {processed_pages} из {total_targets}."
                    ),
                    retryable=True,
                    details={
                        "consecutive_failures": consecutive_failures,
                        "processed_pages": processed_pages,
                        "total_pages": total_targets,
                    },
                )
                break
    finally:
        close_fn = getattr(vlm, "close", None)
        if callable(close_fn):
            close_fn()
    return extracted_rows


def continue_after_parse(
    session: Session,
    settings: Settings,
    *,
    job_id: UUID,
    document_id: UUID,
    content: bytes | None = None,
    commit_progress: bool = False,
) -> PipelineResult:
    """Готовит карточки после parse и оставляет job на ручной review."""
    result = PipelineResult()
    job = session.get(ProcessingJob, job_id)
    document = session.get(SourceDocument, document_id)
    if job is None or document is None:
        return result

    max_cards = getattr(settings, "pipeline_max_cards", _DEFAULT_MAX_CARDS) or _DEFAULT_MAX_CARDS
    blocks = list(
        session.execute(
            select(DocumentBlock)
            .where(DocumentBlock.source_document_id == document_id)
            .order_by(DocumentBlock.reading_order, DocumentBlock.created_at)
        ).scalars()
    )
    block_dicts = _blocks_as_dicts(blocks)
    input_fp = content_fingerprint("pipeline", str(document_id), str(len(block_dicts)))

    extract_run = _start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="catalog_extract", input_fp=input_fp
    )
    _commit_if_enabled(session, commit_progress)
    extract_agent = CatalogExtractionAgent()
    extraction = extract_agent.run(job_id, block_dicts)
    table_extraction, _ = extract_agent.extract_rows(block_dicts)
    result.evidence = _persist_evidence(
        session, job_id=job_id, document_id=document_id, stage_run_id=extract_run.id, agent_result=extraction
    )

    rows = list(table_extraction.rows)
    vlm_rows: list[dict[str, Any]] = []
    if not rows:
        vlm_rows = _extract_rows_via_vlm(
            session,
            settings,
            job_id=job_id,
            document=document,
            blocks=block_dicts,
            extract_run=extract_run,
            content=content,
            commit_progress=commit_progress,
        )
        rows = list(vlm_rows)
    if not rows:
        rows = _synthetic_rows_from_pages(
            block_dicts,
            limit=max_cards,
            filename=document.original_filename,
        )
    rows = rows[:max_cards]
    extract_checkpoint: dict[str, Any] = {
        **dict(extract_run.checkpoint or {}),
        "evidence": result.evidence,
        "issues": len(extraction.issues),
        "rows": len(table_extraction.rows),
    }
    if vlm_rows:
        extract_checkpoint["vlm_rows"] = len(vlm_rows)
    _finish_stage(
        extract_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint=extract_checkpoint,
    )
    _commit_if_enabled(session, commit_progress)

    struct_run = _start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="product_structuring", input_fp=input_fp
    )
    _commit_if_enabled(session, commit_progress)
    structured = ProductStructuringAgent().run(job_id, rows)
    result.products, result.variants = _persist_catalog(session, structured=structured)
    _finish_stage(
        struct_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint={
            "products": result.products,
            "variants": result.variants,
            "conflicts": len(structured.unresolved_conflicts),
        },
    )
    _commit_if_enabled(session, commit_progress)

    card_run = _start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="card_content", input_fp=input_fp
    )
    profile = _content_profile(settings)
    agent = _build_card_agent(settings, profile)
    job_row = session.get(ProcessingJob, job_id)
    job_instructions = job_row.task_instructions if job_row is not None else None
    product_stmt = select(Product).where(Product.processing_job_id == job_id).order_by(Product.created_at)
    products = list(session.execute(product_stmt).scalars())
    card_targets: list[tuple[Product, ProductVariant | None, dict[str, Any]]] = []
    for product in products:
        variants = list(
            session.execute(
                select(ProductVariant)
                .where(ProductVariant.product_id == product.id)
                .order_by(ProductVariant.created_at)
            ).scalars()
        )
        # description/category лежат в attributes варианта — без него facts теряют
        # текст и генератор дублирует title в description.
        if product.entity_role == ProductEntityRole.MODEL.value:
            targets: list[tuple[Product, ProductVariant | None]] = [(product, variant) for variant in variants]
        else:
            targets = [(product, variants[0] if variants else None)]
        for product_row, variant in targets:
            facts = _facts_for_product(product_row, variant)
            if not facts.get("title"):
                continue
            card_targets.append((product_row, variant, facts))
            if len(card_targets) >= max_cards:
                break
        if len(card_targets) >= max_cards:
            break

    total_cards = len(card_targets)
    card_run.checkpoint = {"items_done": 0, "items_total": total_cards, "cards": 0}
    _commit_if_enabled(session, commit_progress)

    created_cards: list[ProductCard] = []
    for idx, (product_row, variant, facts) in enumerate(card_targets, start=1):
        generated_card = agent.run(
            CardContentInput(
                processing_job_id=job_id,
                product_id=product_row.id,
                variant_id=variant.id if variant else None,
                confirmed_facts=facts,
                fact_origins={key: "SOURCE_DOCUMENT" for key in facts},
                task_instructions=job_instructions,
            )
        )
        locales = build_locales(generated_card.card.payload, profile=profile)
        card = create_card(
            session,
            processing_job_id=job_id,
            contract=generated_card.card,
            locales=locales,
            product_id=product_row.id,
            variant_id=variant.id if variant else None,
        )
        created_cards.append(card)
        card_run.checkpoint = {"items_done": idx, "items_total": total_cards, "cards": idx}
        _commit_if_enabled(session, commit_progress)

    result.cards = len(created_cards)
    refresh_job_review_status(session, job_id)
    _finish_stage(
        card_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint={"items_done": total_cards, "items_total": total_cards, "cards": result.cards},
    )

    if result.cards > 0:
        job.workflow_status = WorkflowStatus.READY_FOR_REVIEW.value
        job.processing_outcome = ProcessingOutcome.COMPLETED.value
    _commit_if_enabled(session, commit_progress)
    return result
