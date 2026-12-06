"""Тесты пакетного разбора с checkpoint и изоляцией ошибок."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from app.parsers.registry import ParsedBlock, ParserRegistry
from app.schemas.enums import StageRunStatus
from app.services.document_parse import parse_source_document


class _DummyParser:
    supported_mime_types: tuple[str, ...] = ("text/plain",)

    def parse(self, content: bytes, *, mime_type: str, source_name: str) -> list[ParsedBlock]:
        return [
            ParsedBlock(
                block_family="text",
                block_type="document",
                source_locator=f"{source_name}:0",
                raw_content=content.decode(),
                metadata={"extraction_route": "DETERMINISTIC"},
            ),
            ParsedBlock(
                block_family="page",
                block_type="pdf_page_error",
                source_locator=f"{source_name}:bad",
                raw_content="",
                metadata={"isolated": "true", "error": "boom"},
            ),
        ]


def test_parse_source_document_creates_blocks_and_issues() -> None:
    """Успешные блоки сохраняются, изолированные ошибки идут в ProcessingIssue."""
    job_id = uuid4()
    doc_id = uuid4()
    source = SimpleNamespace(
        id=doc_id,
        processing_job_id=job_id,
        original_filename="a.txt",
    )
    added: list[object] = []

    class _Query:
        def filter(self, *_a: object) -> _Query:
            return self

        def order_by(self, *_a: object) -> _Query:
            return self

        def first(self) -> None:
            return None

    class _Session:
        def query(self, _model: object) -> _Query:
            return _Query()

        def add(self, obj: object) -> None:
            target = cast(Any, obj)
            if target.id is None and obj.__class__.__name__ == "ProcessingStageRun":
                target.id = uuid4()
            added.append(obj)

        def flush(self) -> None:
            return None

    registry = ParserRegistry()
    registry.register(_DummyParser())
    result = parse_source_document(
        _Session(),  # type: ignore[arg-type]
        registry=registry,
        source_document=source,  # type: ignore[arg-type]
        content=b"hello",
        mime_type="text/plain",
    )
    assert result.cache_hit is False
    assert result.blocks_created == 1
    assert result.issues_created == 1
    stage_runs = [obj for obj in added if obj.__class__.__name__ == "ProcessingStageRun"]
    assert cast(Any, stage_runs[0]).status == StageRunStatus.SUCCEEDED.value
