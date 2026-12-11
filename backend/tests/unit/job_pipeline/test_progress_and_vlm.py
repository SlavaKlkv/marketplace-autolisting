"""Тесты расчёта прогресса и чекпоинтов VLM по страницам."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import DocumentBlock, ProcessingJob, ProcessingStageRun, SourceDocument
from app.schemas.enums import StageRunStatus
from app.services.job_pipeline import continue_after_parse
from app.services.job_progress import build_job_progress


def test_build_job_progress_reports_smooth_weighted_percent(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Прогресс канонического пайплайна растёт плавно от 1% до 100% с шагом по страницам и карточкам."""
    job, document = make_job_and_doc("catalog.pdf", sha_char="d", size_bytes=128)

    parse_run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="source_parse",
        status=StageRunStatus.RUNNING.value,
        checkpoint={},
    )
    session.add(parse_run)
    session.flush()
    assert build_job_progress(session, job).percent == 0

    parse_run.status = StageRunStatus.SUCCEEDED.value
    session.flush()
    assert build_job_progress(session, job).percent == 15

    extract_run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="catalog_extract",
        status=StageRunStatus.RUNNING.value,
        checkpoint={"items_done": 0, "items_total": 10},
    )
    session.add(extract_run)
    session.flush()

    extract_percents: list[int] = []
    for done in range(1, 11):
        extract_run.checkpoint = {"items_done": done, "items_total": 10}
        session.flush()
        extract_percents.append(build_job_progress(session, job).percent)
    assert extract_percents == [21, 27, 34, 40, 46, 53, 59, 65, 72, 78]

    extract_run.status = StageRunStatus.SUCCEEDED.value
    struct_run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="product_structuring",
        status=StageRunStatus.SUCCEEDED.value,
        checkpoint={},
    )
    session.add(struct_run)
    session.flush()
    assert build_job_progress(session, job).percent == 100

    card_run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="card_content",
        status=StageRunStatus.RUNNING.value,
        checkpoint={"items_done": 0, "items_total": 5},
    )
    session.add(card_run)
    session.flush()
    card_percents: list[int] = []
    for done in range(1, 6):
        card_run.checkpoint = {"items_done": done, "items_total": 5}
        session.flush()
        card_percents.append(build_job_progress(session, job).percent)
    assert card_percents == [100] * 5

    card_run.status = StageRunStatus.SUCCEEDED.value
    session.flush()
    assert build_job_progress(session, job).percent == 100


def test_cards_expected_uses_latest_global_target_count(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
) -> None:
    """Счётчики разных документов не складываются: каждый охватывает всю задачу."""
    job, first_document = make_job_and_doc()
    second_document = SourceDocument(
        processing_job_id=job.id,
        original_filename="second.csv",
        content_sha256="b" * 64,
        storage_key="quarantine/second.csv",
        size_bytes=64,
        scan_status="CLEAN",
    )
    session.add(second_document)
    session.flush()
    started = datetime.now(UTC)
    session.add_all(
        [
            ProcessingStageRun(
                processing_job_id=job.id,
                source_document_id=first_document.id,
                stage_name="card_content",
                status=StageRunStatus.PAUSED.value,
                checkpoint={"items_done": 0, "items_total": 113},
                created_at=started,
            ),
            ProcessingStageRun(
                processing_job_id=job.id,
                source_document_id=second_document.id,
                stage_name="card_content",
                status=StageRunStatus.RUNNING.value,
                checkpoint={"items_done": 0, "items_total": 358},
                created_at=started + timedelta(seconds=1),
            ),
        ]
    )
    session.flush()
    assert build_job_progress(session, job).cards_expected == 358


def test_vlm_pipeline_updates_running_checkpoint_per_page(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Во время VLM этап `catalog_extract` остаётся RUNNING и обновляет прогресс на каждой странице."""
    job, document = make_job_and_doc("sofa.pdf", sha_char="e", size_bytes=256)
    session.add(
        ProcessingStageRun(
            processing_job_id=job.id,
            source_document_id=document.id,
            stage_name="source_parse",
            status=StageRunStatus.SUCCEEDED.value,
            checkpoint={},
        )
    )
    for page in (1, 2, 3):
        session.add(
            DocumentBlock(
                source_document_id=document.id,
                block_family="page",
                block_type="pdf_page",
                source_locator=f"sofa.pdf:page={page}",
                reading_order=page,
                raw_content="",
                metadata_json={"page_number": page},
            )
        )
    session.commit()

    monkeypatch.setattr(
        "app.services.job_pipeline.vlm_extract.iter_pdf_pages_jpeg",
        lambda *_a, **_kw: iter([(1, b"\xff\xd8\xff\xe0"), (2, b"\xff\xd8\xff\xe0"), (3, b"\xff\xd8\xff\xe0")]),
    )

    observed_during_vlm: list[tuple[str, int, int, int]] = []

    class _FakeVLM:
        provider_name = "openrouter"

        def __init__(self, **_kwargs: object) -> None:
            pass

        def extract_products_from_image(
            self,
            *_args: object,
            page_number: int | None = None,
            **_kwargs: object,
        ) -> list[dict[str, object]]:
            run = session.execute(
                select(ProcessingStageRun).where(
                    ProcessingStageRun.processing_job_id == job.id,
                    ProcessingStageRun.stage_name == "catalog_extract",
                )
            ).scalar_one()
            cp = run.checkpoint or {}
            observed_during_vlm.append(
                (
                    run.status,
                    int(cp.get("items_done", -1)),
                    int(cp.get("items_total", -1)),
                    build_job_progress(session, job).percent,
                )
            )
            return [{"title": f"Sofa {page_number}", "brand": "QIXIN", "category": "Sofas"}]

    monkeypatch.setattr("app.services.job_pipeline.vlm_extract.OpenRouterVisionProvider", _FakeVLM)

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        openrouter_api_key="test-key",
        openrouter_text_model="",
        pipeline_max_cards=10,
    )
    result = continue_after_parse(
        session,
        settings,
        job_id=job.id,
        document_id=document.id,
        content=b"%PDF-1.4",
        commit_progress=True,
    )
    assert result.cards == 3
    assert observed_during_vlm == [
        (StageRunStatus.RUNNING.value, 0, 3, 15),
        (StageRunStatus.RUNNING.value, 1, 3, 32),
        (StageRunStatus.RUNNING.value, 2, 3, 50),
    ]
    final_progress = build_job_progress(session, job)
    assert final_progress.percent == 100
    assert final_progress.stages_succeeded == 4
