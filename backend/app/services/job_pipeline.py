"""Продолжение обработки job после `source_parse`: extract → structure → cards → export → publish."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.agents.card_content import CardContentAgent
from app.agents.catalog_extraction import CatalogExtractionAgent
from app.agents.contracts import CardContentInput
from app.agents.product_structuring import ProductStructuringAgent
from app.config import Settings
from app.export.mapping_resolver import load_mapping_or_error
from app.export.service import ExportContext, ExportService, S3ExportStorage, export_card_from_orm
from app.marketplace.base import ListingDraft, ListingPolicies, compute_fingerprint
from app.marketplace.ebay.adapter import build_ebay_adapter
from app.models import (
    DocumentBlock,
    FieldEvidence,
    MarketplacePublication,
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
from app.schemas.enums import (
    ApprovalStatus,
    ProcessingOutcome,
    ProductEntityRole,
    PublicationStatus,
    StageRunStatus,
    WorkflowStatus,
)
from app.services.card_versioning import create_card, decide_card, refresh_job_review_status
from app.services.content_profile import ContentProfileContract, resolve_content_profile
from app.services.localization import build_locales
from app.services.s3 import S3StorageService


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
    """Сводка продолжения пайплайна для ответа Celery-задачи."""

    evidence: int = 0
    products: int = 0
    variants: int = 0
    cards: int = 0
    exports: int = 0
    publications: int = 0
    publish_mode: str = "skipped"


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


def _synthetic_rows_from_pages(blocks: list[dict[str, Any]], *, limit: int) -> list[dict[str, Any]]:
    """Если таблиц нет — по одной строке на страницу/текстовый блок (для PDF-каталогов)."""
    rows: list[dict[str, Any]] = []
    for index, block in enumerate(blocks):
        if block.get("block_type") not in {"pdf_page", "paragraph", "document"} and block.get("block_family") not in {
            "page",
            "text",
        }:
            continue
        text = str(block.get("raw_content") or "").strip()
        if not text:
            continue
        title = next((line.strip() for line in text.splitlines() if line.strip()), f"Item {index + 1}")
        rows.append(
            {
                "title": title[:240],
                "source_product_code": f"P{index + 1:04d}",
                "brand": "Catalog",
                "currency": "USD",
                "price": "9.99",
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


def _persist_catalog(
    session: Session,
    *,
    structured: Any,
) -> tuple[int, int]:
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
    return facts


def _listing_draft_from_card(card: ProductCard, settings: Settings) -> ListingDraft:
    payload = card.payload or {}
    facts = payload.get("facts") or {}
    fields = payload.get("fields") or {}
    title = str(fields.get("title") or facts.get("title") or card.category_path or f"Card {card.card_id}")
    description = str(fields.get("description") or facts.get("description") or title)
    brand = str(facts.get("brand") or "Catalog")
    sku = str(facts.get("sku") or facts.get("source_product_code") or f"SKU-{card.card_id.hex[:12]}")
    price_raw = facts.get("price")
    currency = str(facts.get("currency") or "USD")
    price = Decimal(str(price_raw)) if price_raw is not None else Decimal("9.99")
    policies = ListingPolicies(
        fulfillment_policy_id=settings.ebay_sandbox_fulfillment_policy_id or None,
        payment_policy_id=settings.ebay_sandbox_payment_policy_id or None,
        return_policy_id=settings.ebay_sandbox_return_policy_id or None,
    )
    draft = ListingDraft(
        marketplace_id=settings.ebay_sandbox_marketplace_id,
        sku=sku[:50],
        title=title[:80],
        description=description[:4000],
        category_id=card.category_code or "1000",
        condition="NEW",
        brand=brand,
        mpn=str(facts.get("model_code") or "") or None,
        gtin=str(facts.get("gtin") or "") or None,
        aspects={"Brand": [brand]},
        price=price,
        currency=currency if len(currency) == 3 else "USD",
        price_confirmed=True,
        quantity=max(1, settings.pipeline_default_quantity),
        image_urls=list(settings.pipeline_image_urls),
        policies=policies,
        merchant_location_key=settings.ebay_sandbox_merchant_location_key or None,
        card_version=card.version,
    )
    return draft.model_copy(update={"approved_fingerprint": compute_fingerprint(draft)})


def continue_after_parse(
    session: Session,
    settings: Settings,
    *,
    job_id: UUID,
    document_id: UUID,
) -> PipelineResult:
    """Запускает оставшиеся этапы после успешного `source_parse`."""
    result = PipelineResult()
    job = session.get(ProcessingJob, job_id)
    document = session.get(SourceDocument, document_id)
    if job is None or document is None:
        return result

    blocks = list(
        session.execute(
            select(DocumentBlock)
            .where(DocumentBlock.source_document_id == document_id)
            .order_by(DocumentBlock.reading_order, DocumentBlock.created_at)
        ).scalars()
    )
    block_dicts = _blocks_as_dicts(blocks)
    input_fp = content_fingerprint("pipeline", str(document_id), str(len(block_dicts)))

    # --- catalog_extract ---
    extract_run = _start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="catalog_extract", input_fp=input_fp
    )
    extract_agent = CatalogExtractionAgent()
    extraction = extract_agent.run(job_id, block_dicts)
    table_extraction, _ = extract_agent.extract_rows(block_dicts)
    result.evidence = _persist_evidence(
        session, job_id=job_id, document_id=document_id, stage_run_id=extract_run.id, agent_result=extraction
    )
    _finish_stage(
        extract_run,
        status=StageRunStatus.SUCCEEDED,
        checkpoint={
            "evidence": result.evidence,
            "issues": len(extraction.issues),
            "rows": len(table_extraction.rows),
        },
    )

    rows = list(table_extraction.rows)
    if not rows:
        rows = _synthetic_rows_from_pages(block_dicts, limit=settings.pipeline_max_cards)
    rows = rows[: settings.pipeline_max_cards]

    # --- product_structuring ---
    struct_run = _start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="product_structuring", input_fp=input_fp
    )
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

    # --- card_content ---
    card_run = _start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="card_content", input_fp=input_fp
    )
    profile = _content_profile(settings)
    agent = CardContentAgent(profile=profile)
    product_stmt = select(Product).where(Product.processing_job_id == job_id).order_by(Product.created_at)
    products = list(session.execute(product_stmt).scalars())
    created_cards: list[ProductCard] = []
    for product in products:
        if product.entity_role == ProductEntityRole.MODEL.value:
            variant_stmt = (
                select(ProductVariant)
                .where(ProductVariant.product_id == product.id)
                .order_by(ProductVariant.created_at)
            )
            variants = list(session.execute(variant_stmt).scalars())
            targets: list[tuple[Product, ProductVariant | None]] = [(product, variant) for variant in variants]
        else:
            targets = [(product, None)]
        for product_row, variant in targets:
            facts = _facts_for_product(product_row, variant)
            if not facts.get("title"):
                continue
            content = agent.run(
                CardContentInput(
                    processing_job_id=job_id,
                    product_id=product_row.id,
                    variant_id=variant.id if variant else None,
                    confirmed_facts=facts,
                    fact_origins={key: "SOURCE_DOCUMENT" for key in facts},
                )
            )
            locales = build_locales(content.card.payload, profile=profile)
            card = create_card(
                session,
                processing_job_id=job_id,
                contract=content.card,
                locales=locales,
                product_id=product_row.id,
                variant_id=variant.id if variant else None,
            )
            created_cards.append(card)
            if settings.pipeline_auto_approve:
                decide_card(
                    session,
                    card.card_id,
                    decision=ApprovalStatus.APPROVED,
                    version=card.version,
                    fingerprint=card.fingerprint,
                    reviewer="pipeline",
                    comment="Автосогласование пайплайна",
                )
            if len(created_cards) >= settings.pipeline_max_cards:
                break
        if len(created_cards) >= settings.pipeline_max_cards:
            break
    result.cards = len(created_cards)
    refresh_job_review_status(session, job_id)
    _finish_stage(card_run, status=StageRunStatus.SUCCEEDED, checkpoint={"cards": result.cards})

    # --- export ---
    export_run = _start_stage(session, job_id=job_id, document_id=document_id, stage_name="export", input_fp=input_fp)
    try:
        mapping = load_mapping_or_error(settings, "default_ebay_sandbox")
        cards = list(
            session.execute(
                select(ProductCard)
                .where(ProductCard.processing_job_id == job_id, ProductCard.is_latest.is_(True))
                .options(selectinload(ProductCard.locales))
            ).scalars()
        )
        storage = S3ExportStorage(S3StorageService(settings), bucket=settings.s3_storage_bucket)
        export_results = ExportService(storage).export(
            session,
            job,
            [export_card_from_orm(card) for card in cards],
            mapping,
            ExportContext(approved_only=False),
        )
        result.exports = len(export_results)
        job.workflow_status = WorkflowStatus.EXPORTING.value
        _finish_stage(export_run, status=StageRunStatus.SUCCEEDED, checkpoint={"artifacts": result.exports})
    except Exception as exc:  # noqa: BLE001
        _finish_stage(export_run, status=StageRunStatus.FAILED, error=str(exc))

    # --- marketplace_publish ---
    publish_run = _start_stage(
        session, job_id=job_id, document_id=document_id, stage_name="marketplace_publish", input_fp=input_fp
    )
    if not settings.pipeline_auto_publish:
        _finish_stage(publish_run, status=StageRunStatus.SKIPPED, checkpoint={"reason": "disabled"})
        result.publish_mode = "disabled"
    else:
        latest_cards = list(
            session.execute(
                select(ProductCard).where(ProductCard.processing_job_id == job_id, ProductCard.is_latest.is_(True))
            ).scalars()
        )
        ebay_ready = bool(
            settings.ebay_sandbox_client_id
            and settings.ebay_sandbox_client_secret
            and settings.ebay_sandbox_refresh_token
            and settings.ebay_sandbox_fulfillment_policy_id
            and settings.ebay_sandbox_payment_policy_id
            and settings.ebay_sandbox_return_policy_id
            and settings.ebay_sandbox_merchant_location_key
        )
        publications = 0
        if ebay_ready:
            adapter = build_ebay_adapter(settings)
            try:
                for card in latest_cards:
                    draft = _listing_draft_from_card(card, settings)
                    key = f"job:{job_id}:card:{card.card_id}:v{card.version}"
                    publish_result = adapter.publish(
                        draft,
                        idempotency_key=key,
                        current_card_version=card.version,
                    )
                    fields = publish_result.to_publication_fields(draft)
                    session.add(
                        MarketplacePublication(
                            processing_job_id=job_id,
                            product_card_id=card.id,
                            product_card_version=card.version,
                            adapter_key=str(fields.get("adapter_key") or "ebay"),
                            marketplace_id=str(fields.get("marketplace_id") or draft.marketplace_id),
                            external_category_id=fields.get("external_category_id"),
                            external_item_id=fields.get("external_item_id"),
                            external_offer_id=fields.get("external_offer_id"),
                            external_listing_id=fields.get("external_listing_id"),
                            idempotency_key=key,
                            approved_fingerprint=str(
                                fields.get("approved_fingerprint") or draft.approved_fingerprint or card.fingerprint
                            ),
                            publication_status=str(fields.get("publication_status") or PublicationStatus.FAILED.value),
                            media_manifest=list(fields.get("media_manifest") or []),
                            request_payload=draft.model_dump(mode="json"),
                            response_payload=publish_result.model_dump(mode="json"),
                            error_details=dict(fields.get("error_details") or {}),
                        )
                    )
                    card.publication_status = str(fields.get("publication_status") or PublicationStatus.FAILED.value)
                    publications += 1
                result.publish_mode = "ebay_sandbox"
            finally:
                adapter.close()
        else:
            for card in latest_cards:
                draft = _listing_draft_from_card(card, settings)
                session.add(
                    MarketplacePublication(
                        processing_job_id=job_id,
                        product_card_id=card.id,
                        product_card_version=card.version,
                        adapter_key="dry_run",
                        marketplace_id=draft.marketplace_id,
                        external_category_id=draft.category_id,
                        external_listing_id=f"DRY-{card.card_id.hex[:12]}",
                        idempotency_key=f"dry:{job_id}:card:{card.card_id}:v{card.version}",
                        approved_fingerprint=draft.approved_fingerprint or card.fingerprint,
                        publication_status=PublicationStatus.PUBLISHED.value,
                        request_payload=draft.model_dump(mode="json"),
                        response_payload={"mode": "dry_run", "message": "eBay credentials/policies not configured"},
                        adapter_metadata={"dry_run": True},
                    )
                )
                card.publication_status = PublicationStatus.PUBLISHED.value
                publications += 1
            result.publish_mode = "dry_run"
        result.publications = publications
        session.flush()
        _finish_stage(
            publish_run,
            status=StageRunStatus.SUCCEEDED,
            checkpoint={"publications": publications, "mode": result.publish_mode},
        )

    job.processing_outcome = ProcessingOutcome.COMPLETED.value
    if job.workflow_status not in {
        WorkflowStatus.APPROVED.value,
        WorkflowStatus.PARTIALLY_APPROVED.value,
        WorkflowStatus.DONE.value,
    }:
        refresh_job_review_status(session, job_id)
    if result.publications:
        job.workflow_status = WorkflowStatus.DONE.value
    session.flush()
    return result
