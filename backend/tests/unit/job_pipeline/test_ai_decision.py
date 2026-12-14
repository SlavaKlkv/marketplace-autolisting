"""Пауза генерации при недоступности AI-моделей."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models import OutboxEvent, ProcessingJob, ProcessingStageRun, SourceDocument
from app.services.job_progress import build_job_progress
from app.services.stage_runs import latest_stage_attempts
from app.workers.tasks import _finish_document, _pause_for_ai_decision, reconcile_stale_stage_runs


def test_finish_document_keeps_files_recorded_by_another_session(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Параллельный воркер не затирает файлы, уже записанные другим воркером."""
    job, first = make_job_and_doc()
    second = SourceDocument(
        processing_job_id=job.id,
        original_filename="second.csv",
        content_sha256="b" * 64,
        storage_key="quarantine/second.csv",
        size_bytes=64,
        scan_status="CLEAN",
    )
    session.add(second)
    job.settings_snapshot = {"expected_files": 2}
    session.commit()

    other_factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    with other_factory() as other:
        stale = other.get(ProcessingJob, job.id)
        assert stale is not None
        _finish_document(session, job_id=job.id, document_id=first.id, failed=False)
        assert list(stale.settings_snapshot.get("finished_documents") or []) == []
        _finish_document(other, job_id=job.id, document_id=second.id, failed=False)

    session.expire_all()
    fresh = session.get(ProcessingJob, job.id)
    assert fresh is not None
    assert set(fresh.settings_snapshot["finished_documents"]) == {str(first.id), str(second.id)}
    assert fresh.workflow_status == "MATCHING"


def test_finish_document_advances_as_soon_as_file_processing_hits_100(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Потерянный счётчик не держит задачу, если этапы всех файлов уже успешны."""
    job, first = make_job_and_doc()
    second = SourceDocument(
        processing_job_id=job.id,
        original_filename="second.csv",
        content_sha256="b" * 64,
        storage_key="quarantine/second.csv",
        size_bytes=64,
        scan_status="CLEAN",
    )
    session.add(second)
    session.flush()
    job.settings_snapshot = {"expected_files": 2, "finished_documents": []}
    for document in (first, second):
        for stage_name in ("source_parse", "catalog_extract", "product_structuring"):
            session.add(
                ProcessingStageRun(
                    processing_job_id=job.id,
                    source_document_id=document.id,
                    stage_name=stage_name,
                    status="SUCCEEDED",
                    checkpoint={},
                )
            )
    session.commit()

    progress = build_job_progress(session, job)
    assert progress.percent == 100
    assert progress.files_done == 2
    assert progress.workflow_status == "PROCESSING"

    _finish_document(session, job_id=job.id, document_id=first.id, failed=False)
    session.refresh(job)
    assert job.workflow_status == "MATCHING"
    assert set(job.settings_snapshot["finished_documents"]) == {str(first.id), str(second.id)}
    assert session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")).first()


def test_reconcile_closes_completed_files_without_waiting_for_staleness(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Уже разобранный файл переводит задачу дальше, не дожидаясь таймаута сверки."""
    job, document = make_job_and_doc()
    job.settings_snapshot = {"expected_files": 1}
    session.add(
        ProcessingStageRun(
            processing_job_id=job.id,
            source_document_id=document.id,
            stage_name="product_structuring",
            status="SUCCEEDED",
            checkpoint={},
            updated_at=datetime.now(UTC),
        )
    )
    session.commit()
    job_id = job.id
    with patch("app.workers.stages.reconcile.get_worker_sync_session_factory") as factory:
        factory.return_value = (
            type("Engine", (), {"dispose": lambda self: None})(),
            sessionmaker(session.get_bind(), expire_on_commit=False),
        )
        result = reconcile_stale_stage_runs()
    session.expire_all()
    refreshed = session.get(ProcessingJob, job_id)
    assert refreshed is not None
    assert result["completed"] == 1
    assert refreshed.workflow_status == "MATCHING"


def test_finalize_waits_for_all_files_and_records_partial_set(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Последняя обработка файла ставит единую задачу сопоставления."""
    job, first = make_job_and_doc()
    second = SourceDocument(
        processing_job_id=job.id,
        original_filename="second.csv",
        content_sha256="b" * 64,
        storage_key="quarantine/second.csv",
        size_bytes=64,
        scan_status="CLEAN",
    )
    session.add(second)
    job.settings_snapshot = {"expected_files": 2}
    session.commit()
    _finish_document(session, job_id=job.id, document_id=first.id, failed=False)
    assert session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")).first() is None
    _finish_document(session, job_id=job.id, document_id=second.id, failed=True)
    session.refresh(job)
    assert job.workflow_status == "RETRYING_FILES"
    assert job.settings_snapshot["failed_documents"] == [str(second.id)]
    assert job.settings_snapshot["file_round"] == 2
    assert session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "document.retry_processing")).first()

    _finish_document(session, job_id=job.id, document_id=second.id, failed=True, round_number=2)
    session.refresh(job)
    assert job.workflow_status == "RETRYING_FILES"
    assert job.settings_snapshot["file_round"] == 3

    _finish_document(session, job_id=job.id, document_id=second.id, failed=False, round_number=3)
    session.refresh(job)
    assert job.workflow_status == "MATCHING"
    assert job.settings_snapshot["failed_documents"] == []
    assert session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "job.finalize_products")).first()


def test_pause_records_round_and_latest_stage(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Пауза сохраняет прогресс и повторный запуск с тем же attempt становится актуальным."""
    job, document = make_job_and_doc()
    first = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="card_content",
        status="RUNNING",
        checkpoint={"items_done": 1, "items_total": 3},
    )
    session.add(first)
    session.commit()
    with patch("app.workers.tasks.resume_card_generation_stage.apply_async") as schedule:
        _pause_for_ai_decision(session, job_id=job.id, document_id=document.id)
    schedule.assert_called_once_with(
        args=[str(job.id), str(document.id)], kwargs={"expected_ai_round": 1}, countdown=90
    )
    session.refresh(job)
    session.refresh(first)
    assert job.workflow_status == "AWAITING_AI_DECISION"
    assert job.settings_snapshot["ai_provider_rounds"] == 1
    assert job.settings_snapshot["ai_pending_documents"] == [str(document.id)]
    assert first.status == "PAUSED"
    assert build_job_progress(session, job).percent == 100

    resumed = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="card_content",
        status="SUCCEEDED",
        checkpoint={"items_done": 2, "items_total": 2},
    )
    session.add(resumed)
    session.flush()
    runs = list(session.execute(select(ProcessingStageRun).order_by(ProcessingStageRun.created_at)).scalars())
    assert latest_stage_attempts(runs) == [resumed]


def test_reconcile_resumes_orphaned_stage(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    """Потерянный worker не оставляет документ навсегда в RUNNING."""
    job, document = make_job_and_doc()
    old = datetime.now(UTC) - timedelta(minutes=40)
    run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="catalog_extract",
        status="RUNNING",
        checkpoint={"items_done": 12, "items_total": 52},
        started_at=old,
        created_at=old,
        updated_at=old,
    )
    session.add(run)
    session.commit()
    run_id = run.id
    with patch("app.workers.stages.reconcile.get_worker_sync_session_factory") as factory:
        factory.return_value = (
            type("Engine", (), {"dispose": lambda self: None})(),
            sessionmaker(session.get_bind(), expire_on_commit=False),
        )
        result = reconcile_stale_stage_runs()
    session.expire_all()
    recovered_run = session.get(ProcessingStageRun, run_id)
    assert recovered_run is not None
    assert result["queued"] == 1
    assert recovered_run.status == "FAILED"
    assert recovered_run.checkpoint["vlm_incomplete"] is True
    assert session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "document.retry_processing")).first()


def test_failed_file_stops_after_third_round(
    session: Session, make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]]
) -> None:
    job, document = make_job_and_doc()
    job.settings_snapshot = {"expected_files": 1}
    session.commit()
    for round_number in (1, 2, 3):
        _finish_document(session, job_id=job.id, document_id=document.id, failed=True, round_number=round_number)
    session.refresh(job)
    assert job.workflow_status == "MATCHING"
    assert job.settings_snapshot["file_round"] == 3
    assert job.settings_snapshot["failed_documents"] == [str(document.id)]
    assert session.query(OutboxEvent).filter_by(event_type="job.finalize_products").count() == 1
