"""Флаг `cross_document_match_enabled`: кросс-файловое сопоставление товаров выключено по умолчанию."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ProcessingJob, ProcessingStageRun, Product, SourceDocument
from app.schemas.enums import ProductEntityRole, StageRunStatus, WorkflowStatus
from app.services.job_pipeline import continue_after_parse
from app.workers.stages.finalize import run_finalize_job_products


def test_product_match_flag_is_disabled_by_default() -> None:
    """Без переменной окружения кросс-сопоставление выключено."""
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.cross_document_match_enabled is False
    assert Settings(_env_file=None, cross_document_match_enabled=True).cross_document_match_enabled is True  # type: ignore[call-arg]


def _two_same_sku_products(session: Session, job: ProcessingJob) -> tuple[Product, Product]:
    first = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="AUD-001",
        title_raw="Wireless Over-Ear Headphones",
        source_price_amount=Decimal("149.9"),
        source_price_currency="USD",
        attributes={},
        source_metadata_raw={},
    )
    second = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="AUD-001",
        title_raw="Wireless Over-Ear Headphones",
        attributes={},
        source_metadata_raw={},
    )
    session.add_all([first, second])
    session.flush()
    return first, second


def test_pipeline_skips_product_matching_stage_when_flag_disabled(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    add_table_cells: Callable[[SourceDocument, list[tuple[str, str, int, int, bool]], str], None],
) -> None:
    """Этап `product_matching` при выключенном флаге завершается SKIPPED без слияния."""
    job, document = make_job_and_doc("catalog.csv", sha_char="a", size_bytes=12)
    add_table_cells(
        document,
        [
            ("header_cell", "Артикул", 0, 0, True),
            ("header_cell", "Наименование", 0, 1, True),
            ("header_cell", "Цена", 0, 2, True),
            ("header_cell", "Валюта", 0, 3, True),
            ("cell", "S1", 1, 0, False),
            ("cell", "Стул", 1, 1, False),
            ("cell", "10", 1, 2, False),
            ("cell", "USD", 1, 3, False),
        ],
        "catalog.csv",
    )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10)  # type: ignore[call-arg]
    assert settings.cross_document_match_enabled is False
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.cards >= 1
    runs = list(
        session.execute(
            select(ProcessingStageRun).where(
                ProcessingStageRun.processing_job_id == job.id,
                ProcessingStageRun.stage_name == "product_matching",
            )
        ).scalars()
    )
    # Флаг выключен: кросс-документное сравнение не идёт; внутри одного товара (1 строка) сливать нечего.
    assert runs and runs[-1].status == StageRunStatus.SKIPPED.value
    assert runs[-1].checkpoint.get("reason") == "within_document_only"


def test_finalize_skips_matching_when_flag_disabled(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """`run_finalize_job_products` при выключенном флаге не вызывает matching и не сливает дубли."""
    job, _document = make_job_and_doc("catalog.xlsx", sha_char="c", size_bytes=128)
    job.workflow_status = WorkflowStatus.MATCHING.value
    job.settings_snapshot = {}
    first, second = _two_same_sku_products(session, job)
    session.commit()

    @contextmanager
    def factory() -> Iterator[Session]:
        yield session

    called: list[str] = []

    def _fail_collapse(*_args: object, **_kwargs: object) -> int:
        called.append("collapse")
        raise AssertionError("cross-document collapse must not run when flag is disabled")

    def _fail_cross_match(*_args: object, **_kwargs: object) -> object:
        called.append("match")
        raise AssertionError("cross-document matching must not run when flag is disabled")

    def _fail_reconcile(*_args: object, **_kwargs: object) -> object:
        called.append("reconcile")
        raise AssertionError("cross-document reconcile must not run when flag is disabled")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    with (
        patch("app.workers.stages.finalize.get_worker_sync_session_factory", return_value=(None, factory)),
        patch("app.workers.stages.finalize.get_settings", return_value=settings),
        patch("app.workers.stages.finalize.collapse_exact_identity_duplicates", side_effect=_fail_collapse),
        patch("app.workers.stages.finalize.match_and_merge_job_products", side_effect=_fail_cross_match),
        patch("app.workers.stages.finalize.reconcile_sku_named_media", side_effect=_fail_reconcile),
    ):
        result = run_finalize_job_products(str(job.id))
    assert result["status"] in {"completed", "empty"}
    assert called == []
    assert session.get(Product, first.id) is not None
    assert session.get(Product, second.id) is not None


def test_pipeline_runs_product_matching_stage_when_flag_enabled(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    add_table_cells: Callable[[SourceDocument, list[tuple[str, str, int, int, bool]], str], None],
) -> None:
    """При включённом флаге этап `product_matching` выполняется штатно (SUCCEEDED)."""
    job, document = make_job_and_doc("catalog.csv", sha_char="b", size_bytes=12)
    add_table_cells(
        document,
        [
            ("header_cell", "Артикул", 0, 0, True),
            ("header_cell", "Наименование", 0, 1, True),
            ("header_cell", "Цена", 0, 2, True),
            ("header_cell", "Валюта", 0, 3, True),
            ("cell", "S1", 1, 0, False),
            ("cell", "Стул", 1, 1, False),
            ("cell", "10", 1, 2, False),
            ("cell", "USD", 1, 3, False),
        ],
        "catalog.csv",
    )
    session.commit()

    settings = Settings(_env_file=None, pipeline_max_cards=10, cross_document_match_enabled=True)  # type: ignore[call-arg]
    result = continue_after_parse(session, settings, job_id=job.id, document_id=document.id)
    session.commit()

    assert result.cards >= 1
    runs = list(
        session.execute(
            select(ProcessingStageRun).where(
                ProcessingStageRun.processing_job_id == job.id,
                ProcessingStageRun.stage_name == "product_matching",
            )
        ).scalars()
    )
    assert runs and runs[-1].status == StageRunStatus.SUCCEEDED.value


def test_within_document_duplicates_merge_without_cross_document_flag(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Внутри одного файла дубли сливаются в одну карточку всегда, даже при выключенном флаге."""
    from app.services.job_pipeline.matching import match_and_merge_within_document

    job, document = make_job_and_doc("catalog.csv", sha_char="f", size_bytes=64)
    doc_id = str(document.id)
    first = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="S1",
        title_raw="Стул офисный",
        attributes={},
        source_metadata_raw={"source_document_id": doc_id},
    )
    duplicate = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="S1",
        title_raw="Стул офисный",
        attributes={},
        source_metadata_raw={"source_document_id": doc_id},
    )
    other = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="S2",
        title_raw="Стол письменный",
        attributes={},
        source_metadata_raw={"source_document_id": doc_id},
    )
    foreign = Product(
        processing_job_id=job.id,
        entity_role=ProductEntityRole.STANDALONE_SELLABLE.value,
        source_product_code="S1",
        title_raw="Стул офисный",
        attributes={},
        source_metadata_raw={"source_document_id": "00000000-0000-0000-0000-000000000000"},
    )
    session.add_all([first, duplicate, other, foreign])
    session.flush()

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.cross_document_match_enabled is False
    summary = match_and_merge_within_document(
        session, job_id=job.id, document_id=document.id, new_product_ids=[duplicate.id]
    )
    session.flush()

    assert summary.auto_merged == 1
    assert session.get(Product, duplicate.id) is None
    assert session.get(Product, first.id) is not None
    # Разные товары того же документа не слиты; чужой документ не тронут.
    assert session.get(Product, other.id) is not None
    assert session.get(Product, foreign.id) is not None
