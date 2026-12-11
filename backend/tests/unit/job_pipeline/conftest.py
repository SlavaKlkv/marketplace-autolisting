"""Общие фикстуры для unit-тестов `job_pipeline`."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, DocumentBlock, ProcessingJob, SourceDocument
from app.schemas.enums import WorkflowStatus


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        yield db
    engine.dispose()


@pytest.fixture
def make_job_and_doc(session: Session) -> Callable[..., tuple[ProcessingJob, SourceDocument]]:
    def _factory(
        filename: str = "catalog.csv",
        *,
        sha_char: str = "a",
        mime_type: str | None = None,
        size_bytes: int = 64,
    ) -> tuple[ProcessingJob, SourceDocument]:
        job = ProcessingJob(
            workflow_status=WorkflowStatus.PROCESSING.value,
            max_ai_budget=Decimal("5"),
            ai_budget_currency="USD",
        )
        session.add(job)
        session.flush()
        document = SourceDocument(
            processing_job_id=job.id,
            original_filename=filename,
            detected_mime_type=mime_type,
            content_sha256=sha_char * 64,
            storage_key=f"quarantine/{filename}",
            size_bytes=size_bytes,
            scan_status="CLEAN",
            source_metadata_raw={},
        )
        session.add(document)
        session.flush()
        return job, document

    return _factory


@pytest.fixture
def add_table_cells(session: Session) -> Callable[[SourceDocument, list[tuple[str, str, int, int, bool]], str], None]:
    def _add(
        document: SourceDocument,
        cells: list[tuple[str, str, int, int, bool]],
        locator_prefix: str = "catalog.csv",
    ) -> None:
        for index, (btype, value, row, col, is_header) in enumerate(cells):
            session.add(
                DocumentBlock(
                    source_document_id=document.id,
                    block_family="table",
                    block_type=btype,
                    source_locator=f"{locator_prefix}:row={row}:col={col}",
                    reading_order=index,
                    raw_content=value,
                    metadata_json={
                        "row": row,
                        "col": col,
                        "is_header_row": "true" if is_header else "false",
                    },
                )
            )

    return _add
