"""Общие фикстуры для unit-тестов VLM-провайдеров и VLM-этапа пайплайна."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, DocumentBlock, ProcessingJob, SourceDocument
from app.schemas.enums import WorkflowStatus


@pytest.fixture
def session() -> Iterator[Session]:
    import gc

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        yield db
        db.close()
    engine.dispose()
    gc.collect()


@pytest.fixture
def seed_pdf_job(session: Session) -> Callable[..., tuple[ProcessingJob, SourceDocument]]:
    def _seed(
        *,
        page_count: int,
        filename: str = "catalog.pdf",
        sha_char: str = "d",
        budget: str = "50",
        size_bytes: int = 512,
    ) -> tuple[ProcessingJob, SourceDocument]:
        job = ProcessingJob(
            workflow_status=WorkflowStatus.PROCESSING.value,
            max_ai_budget=Decimal(budget),
            ai_budget_currency="USD",
        )
        session.add(job)
        session.flush()
        document = SourceDocument(
            processing_job_id=job.id,
            original_filename=filename,
            content_sha256=sha_char * 64,
            storage_key=f"quarantine/{filename}",
            size_bytes=size_bytes,
            scan_status="CLEAN",
            source_metadata_raw={},
        )
        session.add(document)
        session.flush()
        for page in range(1, page_count + 1):
            session.add(
                DocumentBlock(
                    source_document_id=document.id,
                    block_family="page",
                    block_type="pdf_page",
                    source_locator=f"{filename}:page={page}",
                    reading_order=page,
                    raw_content="",
                    metadata_json={"page_number": page},
                )
            )
        session.commit()
        return job, document

    return _seed


def mock_httpx_client(handler: Any) -> httpx.Client:
    """Создаёт `httpx.Client` поверх `MockTransport` для тестов VLM-провайдеров."""
    return httpx.Client(transport=httpx.MockTransport(handler))
