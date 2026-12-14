"""Этап обработки одного исходного документа (`source_parse` и подготовка)."""

from __future__ import annotations

from uuid import UUID

from app.config import get_settings
from app.database import create_sync_engine_and_session
from app.logging_config import bind_log_context, clear_log_context, get_logger
from app.models import ProcessingJob, SourceDocument
from app.parsers.factory import build_parser_registry
from app.providers.text_router import ProviderCycleExhausted
from app.services.document_parse import parse_source_document
from app.services.job_pipeline import continue_after_parse
from app.services.job_pipeline.stages import JobCancelled, check_job_cancelled
from app.services.s3 import S3StorageService
from app.workers.stages.helpers import _finish_document

logger = get_logger(__name__)


def run_process_document_stage(
    job_id: str,
    document_id: str,
    object_key: str,
    round_number: int = 1,
    *,
    resume_attempt: int = 0,
) -> dict[str, str]:
    """`source_parse`, затем подготовка карточек до READY_FOR_REVIEW (без publish)."""
    settings = get_settings()
    engine, session_factory = create_sync_engine_and_session(settings.sync_database_url)
    clear_log_context()
    bind_log_context(job_id=job_id, document_id=document_id, resume_attempt=resume_attempt, file_round=round_number)
    logger.info("process_document_stage_started", object_key=object_key)
    try:
        with session_factory() as session:
            session.info["processing_job_id"] = UUID(job_id)
            session.info["file_round"] = round_number
            check_job_cancelled(session, UUID(job_id))
            job = session.get(ProcessingJob, UUID(job_id))
            if job is None or int((job.settings_snapshot or {}).get("file_round") or 1) != round_number:
                return {"status": "superseded", "job_id": job_id, "document_id": document_id}
            document = session.get(SourceDocument, UUID(document_id))
            if document is None:
                logger.warning("process_document_stage_missing_document", object_key=object_key)
                return {
                    "status": "missing_document",
                    "job_id": job_id,
                    "document_id": document_id,
                    "object_key": object_key,
                }
            check_job_cancelled(session, UUID(job_id))
            try:
                from app.services.cancellation import (
                    OperationCancelledError,
                    check_cancelled,
                    get_cancellation_registry,
                )

                cancel_check = get_cancellation_registry(settings.redis_url).make_cancel_check(job_id)
                check_cancelled(cancel_check, stage="process_document_stage", job_id=job_id)
            except OperationCancelledError:
                return {"status": "cancelled", "job_id": job_id, "document_id": document_id}
            except Exception:  # noqa: BLE001
                pass
            storage = S3StorageService(settings)
            content = storage.get_object_bytes(
                bucket=settings.s3_quarantine_bucket,
                key=object_key,
                version_id=document.verified_object_version_id,
            )
            mime_type = document.detected_mime_type or document.declared_mime_type or "application/octet-stream"
            parsed = parse_source_document(
                session,
                registry=build_parser_registry(settings),
                source_document=document,
                content=content,
                mime_type=mime_type,
                commit_progress=True,
            )
            logger.info(
                "source_parse_completed",
                stage_run_id=str(parsed.stage_run_id),
                blocks_created=parsed.blocks_created,
                cache_hit=parsed.cache_hit,
                mime_type=mime_type,
            )
            check_job_cancelled(session, UUID(job_id))
            try:
                pipeline = continue_after_parse(
                    session,
                    settings,
                    job_id=UUID(job_id),
                    document_id=UUID(document_id),
                    content=content,
                    commit_progress=True,
                    generate_cards=False,
                )
            except ProviderCycleExhausted:
                session.rollback()
                _finish_document(
                    session, job_id=UUID(job_id), document_id=UUID(document_id), failed=True, round_number=round_number
                )
                return {"status": "partial", "job_id": job_id, "document_id": document_id}
            check_job_cancelled(session, UUID(job_id))
            session.commit()
            _finish_document(
                session,
                job_id=UUID(job_id),
                document_id=UUID(document_id),
                failed=pipeline.needs_vlm_resume,
                round_number=round_number,
            )
            logger.info(
                "process_document_stage_completed",
                cards=pipeline.cards,
                products=pipeline.products,
                resume_scheduled=False,
            )
            return {
                "status": "parsed" if not parsed.cache_hit else "cache_hit",
                "job_id": job_id,
                "document_id": document_id,
                "object_key": object_key,
                "stage_run_id": str(parsed.stage_run_id),
                "blocks_created": str(parsed.blocks_created),
                "cards": str(pipeline.cards),
                "products": str(pipeline.products),
                "resume_scheduled": "false",
            }
    except JobCancelled:
        logger.info("process_document_stage_cancelled", object_key=object_key)
        return {"status": "cancelled", "job_id": job_id, "document_id": document_id, "object_key": object_key}
    except Exception:
        logger.exception("process_document_stage_failed", object_key=object_key)
        with session_factory() as failure_session:
            _finish_document(
                failure_session,
                job_id=UUID(job_id),
                document_id=UUID(document_id),
                failed=True,
                round_number=round_number,
            )
        return {"status": "failed", "job_id": job_id, "document_id": document_id}
    finally:
        clear_log_context()
        engine.dispose()
