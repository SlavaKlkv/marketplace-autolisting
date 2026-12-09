"""Пакетный разбор источника с checkpoint и изоляцией ошибок областей."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import DocumentBlock, ProcessingIssue, ProcessingStageRun, SourceDocument
from app.parsers.fingerprint import content_fingerprint
from app.parsers.registry import ParsedBlock, ParserRegistry
from app.schemas.enums import StageRunStatus


@dataclass(slots=True)
class ParseDocumentResult:
    """Результат разбора документа с числом блоков и изолированных ошибок."""

    stage_run_id: UUID
    blocks_created: int
    issues_created: int
    cache_hit: bool


def parse_source_document(
    session: Session,
    *,
    registry: ParserRegistry,
    source_document: SourceDocument,
    content: bytes,
    mime_type: str,
    commit_progress: bool = False,
) -> ParseDocumentResult:
    """Разбирает документ, сохраняет блоки и ProcessingIssue для изолированных ошибок."""
    input_fp = content_fingerprint(mime_type, content)
    existing = (
        session.query(ProcessingStageRun)
        .filter(
            ProcessingStageRun.source_document_id == source_document.id,
            ProcessingStageRun.stage_name == "source_parse",
            ProcessingStageRun.input_fingerprint == input_fp,
            ProcessingStageRun.status == StageRunStatus.SUCCEEDED.value,
        )
        .order_by(ProcessingStageRun.created_at.desc())
        .first()
    )
    if existing is not None:
        return ParseDocumentResult(
            stage_run_id=existing.id,
            blocks_created=0,
            issues_created=0,
            cache_hit=True,
        )

    stage_run = ProcessingStageRun(
        processing_job_id=source_document.processing_job_id,
        source_document_id=source_document.id,
        stage_name="source_parse",
        status=StageRunStatus.RUNNING.value,
        attempt=1,
        input_fingerprint=input_fp,
        checkpoint={"mime_type": mime_type},
        started_at=datetime.now(UTC),
    )
    session.add(stage_run)
    session.flush()
    if commit_progress:
        session.commit()

    parser = registry.resolve(mime_type)
    blocks_created = 0
    issues_created = 0
    try:
        parsed_blocks = parser.parse(
            content,
            mime_type=mime_type,
            source_name=source_document.original_filename,
        )
        for index, block in enumerate(parsed_blocks):
            if block.metadata.get("isolated") == "true" or block.block_type.endswith("_error"):
                session.add(
                    ProcessingIssue(
                        processing_job_id=source_document.processing_job_id,
                        source_document_id=source_document.id,
                        stage_run_id=stage_run.id,
                        scope_type="block",
                        severity="ERROR",
                        code="PARSE_AREA_FAILED",
                        message=block.metadata.get("error") or "Изолированная ошибка области",
                        retryable=True,
                        details={"source_locator": block.source_locator},
                    )
                )
                issues_created += 1
                continue
            session.add(
                DocumentBlock(
                    source_document_id=source_document.id,
                    block_family=block.block_family,
                    block_type=block.block_type,
                    source_locator=block.source_locator,
                    reading_order=index,
                    raw_content=block.raw_content,
                    extraction_route=block.metadata.get("extraction_route"),
                    metadata_json=dict(block.metadata),
                )
            )
            blocks_created += 1
        stage_run.status = StageRunStatus.SUCCEEDED.value
        stage_run.finished_at = datetime.now(UTC)
        stage_run.output_fingerprint = content_fingerprint(
            input_fp,
            str(blocks_created),
            str(issues_created),
        )
        stage_run.checkpoint = {
            "mime_type": mime_type,
            "blocks_created": blocks_created,
            "issues_created": issues_created,
        }
    except Exception as exc:  # noqa: BLE001
        stage_run.status = StageRunStatus.FAILED.value
        stage_run.finished_at = datetime.now(UTC)
        stage_run.error_code = "PARSE_FAILED"
        stage_run.error_message = str(exc)[:1000]
        session.add(
            ProcessingIssue(
                processing_job_id=source_document.processing_job_id,
                source_document_id=source_document.id,
                stage_run_id=stage_run.id,
                scope_type="document",
                severity="ERROR",
                code="PARSE_FAILED",
                message=str(exc)[:1000],
                retryable=True,
                details={},
            )
        )
        issues_created += 1
        raise
    finally:
        session.flush()
        if commit_progress:
            session.commit()

    return ParseDocumentResult(
        stage_run_id=stage_run.id,
        blocks_created=blocks_created,
        issues_created=issues_created,
        cache_hit=False,
    )


def parsed_blocks_to_dicts(blocks: list[ParsedBlock]) -> list[dict[str, Any]]:
    """Вспомогательное представление блоков для тестов/отладки."""
    return [
        {
            "block_family": block.block_family,
            "block_type": block.block_type,
            "source_locator": block.source_locator,
            "raw_content": block.raw_content,
            "metadata": dict(block.metadata),
        }
        for block in blocks
    ]
