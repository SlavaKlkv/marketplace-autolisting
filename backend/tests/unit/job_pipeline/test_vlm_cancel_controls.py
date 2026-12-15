"""VLM прерывается по Redis-флагам cancel/pause/stop между батчами."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ProcessingJob, ProcessingStageRun, SourceDocument
from app.schemas.enums import StageRunStatus
from app.services.cancellation import OperationCancelledError, RedisCancellationRegistry
from app.services.job_pipeline import vlm_extract


def test_vlm_extract_stops_when_cancel_flag_set(
    session: Session,
    make_job_and_doc: Callable[..., tuple[ProcessingJob, SourceDocument]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job, document = make_job_and_doc("scan.pdf", mime_type="application/pdf")
    extract_run = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=document.id,
        stage_name="catalog_extract",
        status=StageRunStatus.RUNNING.value,
        attempt=1,
        checkpoint={},
    )
    session.add(extract_run)
    session.flush()

    registry = RedisCancellationRegistry(redis_client=None)
    monkeypatch.setattr(vlm_extract, "get_cancellation_registry", lambda _url=None: registry)
    monkeypatch.setattr(
        vlm_extract,
        "collect_vlm_targets",
        lambda *_a, **_k: ([(1, "page=1"), (2, "page=2")], []),
    )
    monkeypatch.setattr(vlm_extract, "load_source_bytes", lambda *_a, **_k: b"%PDF-1.4")
    monkeypatch.setattr(vlm_extract, "load_previous_vlm_state", lambda *_a, **_k: (set(), []))
    monkeypatch.setattr(
        vlm_extract,
        "_build_pdf_target_iterator",
        lambda *_a, **_k: iter(
            [
                (1, b"img1", "image/jpeg", "page=1"),
                (2, b"img2", "image/jpeg", "page=2"),
            ]
        ),
    )

    class _StubVlm:
        provider_name = "stub"
        last_usage = None

        def extract_products_from_image(self, *_a: object, **_k: object) -> list[dict[str, str]]:
            registry.request_cancel(str(job.id))
            return [{"title": "Chair"}]

        def close(self) -> None:
            return None

    def _stub_provider(_settings: Settings) -> tuple[_StubVlm, bool]:
        return _StubVlm(), True

    monkeypatch.setattr(vlm_extract, "_build_vlm_provider", _stub_provider)

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        gemini_api_key="x",
        openrouter_api_key="",
        vlm_concurrency=1,
        vlm_stage_max_seconds=120,
        vlm_max_consecutive_failures=5,
    )

    with pytest.raises(OperationCancelledError):
        vlm_extract.extract_rows_via_vlm(
            session,
            settings,
            job_id=job.id,
            document=document,
            blocks=[{"block_type": "pdf_page", "raw_content": "", "metadata": {"page_number": 1}}],
            extract_run=extract_run,
            content=b"%PDF",
            commit_progress=True,
        )
