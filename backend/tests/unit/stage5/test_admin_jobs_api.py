"""Admin API: задачи, этапы, страницы, блоки, evidence, цены, проблемы, перезапуск; progress и отчёт качества."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.models import (
    AIUsageRecord,
    DocumentBlock,
    DocumentPage,
    FieldEvidence,
    OutboxEvent,
    PriceObservation,
    ProcessingIssue,
    ProcessingJob,
    ProcessingQualityReport,
    ProcessingStageRun,
    ProductCard,
    SourceDocument,
)
from tests.unit.stage5.conftest import override_settings


@pytest.fixture
def seeded(session: Session, job: ProcessingJob) -> dict[str, Any]:
    doc = SourceDocument(processing_job_id=job.id, original_filename="a.pdf", content_sha256="0" * 64, storage_key="k")
    session.add(doc)
    session.flush()
    page1 = DocumentPage(source_document_id=doc.id, page_number=1, source_locator="p1", processing_status="COMPLETED")
    page2 = DocumentPage(source_document_id=doc.id, page_number=2, source_locator="p2", processing_status="FAILED")
    session.add_all([page1, page2])
    session.flush()
    session.add_all(
        [
            DocumentBlock(
                source_document_id=doc.id,
                page_id=page1.id,
                block_family="TEXT",
                block_type="paragraph",
                source_locator="p1:b1",
                reading_order=1,
                raw_content="text",
            ),
            FieldEvidence(processing_job_id=job.id, target_field="title", association_status="CONFIRMED"),
            FieldEvidence(processing_job_id=job.id, target_field="gtin", association_status="REJECTED"),
            PriceObservation(
                processing_job_id=job.id, amount=Decimal("12.5"), currency_code="RUB", scope_confirmed=True
            ),
            PriceObservation(processing_job_id=job.id, amount=Decimal("7"), currency_code="RUB", scope_confirmed=False),
            ProcessingIssue(
                processing_job_id=job.id,
                scope_type="PAGE",
                severity="ERROR",
                code="OCR_FAIL",
                message="boom",
                page_id=page2.id,
            ),
            ProcessingIssue(processing_job_id=job.id, scope_type="DOC", severity="WARNING", code="W", message="w"),
        ]
    )
    ok = ProcessingStageRun(
        processing_job_id=job.id, source_document_id=doc.id, page_id=page1.id, stage_name="ocr", status="SUCCEEDED"
    )
    failed = ProcessingStageRun(
        processing_job_id=job.id,
        source_document_id=doc.id,
        page_id=page2.id,
        stage_name="ocr",
        status="FAILED",
        error_code="OCR_FAIL",
        error_message="boom",
    )
    session.add_all([ok, failed])
    session.commit()
    return {"doc": doc, "page1": page1, "page2": page2, "ok": ok, "failed": failed}


def test_admin_job_listing_and_detail(client: TestClient, job: ProcessingJob, seeded: dict[str, Any]) -> None:
    page = client.get("/api/v1/admin/jobs").json()
    assert [item["id"] for item in page["items"]] == [str(job.id)]
    assert page["total"] == 1
    assert client.get("/api/v1/admin/jobs", params={"workflow_status": "DONE"}).json() == {"items": [], "total": 0}
    assert client.get("/api/v1/admin/jobs", params={"processing_outcome": "IN_PROGRESS"}).json()["total"] == 1
    detail = client.get(f"/api/v1/admin/jobs/{job.id}").json()
    assert detail["counts"] == {
        "documents": 1,
        "pages": 2,
        "blocks": 1,
        "evidence": 2,
        "prices": 2,
        "issues": 2,
        "cards": 0,
    }
    assert [s["status"] for s in detail["stages"]] == ["SUCCEEDED", "FAILED"]
    assert {i["code"] for i in detail["issues"]} == {"OCR_FAIL", "W"}
    assert client.get(f"/api/v1/admin/jobs/{uuid4()}").json()["error"]["code"] == "JOB_NOT_FOUND"


def test_admin_sublists_and_filters(client: TestClient, job: ProcessingJob, seeded: dict[str, Any]) -> None:
    base = f"/api/v1/admin/jobs/{job.id}"
    assert len(client.get(f"{base}/stages").json()) == 2
    assert [i["code"] for i in client.get(f"{base}/issues", params={"severity": "ERROR"}).json()] == ["OCR_FAIL"]
    assert len(client.get(f"{base}/issues", params={"scope_type": "DOC"}).json()) == 1
    assert len(client.get(f"{base}/pages").json()) == 2
    assert [p["page_number"] for p in client.get(f"{base}/pages", params={"processing_status": "FAILED"}).json()] == [2]
    assert client.get(f"{base}/blocks").json()[0]["raw_content"] == "text"
    assert client.get(f"{base}/blocks", params={"page_id": str(seeded["page2"].id)}).json() == []
    assert len(client.get(f"{base}/evidence").json()) == 2
    assert len(client.get(f"{base}/evidence", params={"target_field": "gtin"}).json()) == 1
    assert len(client.get(f"{base}/evidence", params={"association_status": "CONFIRMED"}).json()) == 1
    assert len(client.get(f"{base}/prices").json()) == 2
    unscoped = client.get(f"{base}/prices", params={"scope_confirmed": "false"}).json()
    assert [p["amount"] for p in unscoped] == ["7.000000"]
    assert client.get(f"/api/v1/admin/jobs/{uuid4()}/pages").status_code == 404


def test_targeted_restart_creates_new_attempt_and_outbox(
    client: TestClient, session: Session, job: ProcessingJob, seeded: dict[str, Any]
) -> None:
    base = f"/api/v1/admin/jobs/{job.id}/restart"
    wrong_page = client.post(base, json={"scope": "page", "page_id": str(seeded["page1"].id)})
    assert wrong_page.status_code == 409 and wrong_page.json()["error"]["code"] == "NOTHING_TO_RESTART"
    for body in ({"scope": "stage"}, {"scope": "page"}, {"scope": "document"}):
        assert client.post(base, json=body).json()["error"]["code"] == "RESTART_SCOPE_INVALID"
    done = client.post(base, json={"scope": "stage", "stage_run_id": str(seeded["ok"].id)})
    assert done.status_code == 409  # успешный этап не перезапускается

    restarted = client.post(
        base, json={"scope": "page", "page_id": str(seeded["page2"].id)}, headers={"X-Admin-Actor": "ops@example.com"}
    )
    assert restarted.status_code == 200
    body = restarted.json()
    assert [(r["stage_name"], r["attempt"]) for r in body["restarted"]] == [("ocr", 2)]
    event = session.get(OutboxEvent, UUID(body["outbox_event_id"]))
    assert event is not None and event.event_type == "admin.restart_scope"
    assert event.payload["requested_by"] == "ops@example.com" and event.processing_job_id == job.id
    session.refresh(job)
    assert (job.workflow_status, job.processing_outcome) == ("PROCESSING", "IN_PROGRESS")
    new_run = session.get(ProcessingStageRun, UUID(body["restarted"][0]["id"]))
    assert (
        new_run is not None
        and new_run.status == "PENDING"
        and new_run.checkpoint["restart_of"] == str(seeded["failed"].id)
    )
    # Повторный клик не плодит попытки: последняя попытка уже PENDING
    assert client.post(base).status_code == 409


def test_restart_all_failed_and_document_scope(
    client: TestClient, session: Session, job: ProcessingJob, seeded: dict[str, Any]
) -> None:
    base = f"/api/v1/admin/jobs/{job.id}/restart"
    by_doc = client.post(base, json={"scope": "document", "source_document_id": str(seeded["doc"].id)})
    assert by_doc.status_code == 200 and len(by_doc.json()["restarted"]) == 1
    seeded["failed"].status = "SUCCEEDED"
    session.commit()
    again = ProcessingStageRun(processing_job_id=job.id, stage_name="export", status="FAILED", attempt=1)
    session.add(again)
    session.commit()
    all_failed = client.post(base, json={"scope": "failed"})
    assert all_failed.status_code == 200
    stages = client.get(f"/api/v1/admin/jobs/{job.id}/stages").json()
    assert sorted(s["attempt"] for s in stages if s["stage_name"] == "export") == [1, 2]
    by_stage = client.post(base, json={"scope": "stage", "stage_run_id": str(again.id)})
    assert by_stage.status_code == 409  # уже перезапущен: последняя попытка PENDING


def test_admin_open_without_token_and_enforced_when_configured(client: TestClient, job: ProcessingJob) -> None:
    override_settings(client, environment="prod", admin_api_token="")
    opened = client.get("/api/v1/admin/jobs")
    assert opened.status_code == 200 and opened.json()["items"][0]["id"] == str(job.id)
    override_settings(client, admin_api_token="s3cret")
    assert client.get("/api/v1/admin/jobs").json()["error"]["code"] == "ADMIN_FORBIDDEN"
    assert client.get("/api/v1/admin/jobs", headers={"X-Admin-Token": "wrong"}).status_code == 403
    allowed = client.get("/api/v1/admin/jobs", headers={"X-Admin-Token": "s3cret"})
    assert allowed.status_code == 200 and allowed.json()["items"][0]["id"] == str(job.id)


def test_progress_polling_endpoint(
    client: TestClient, session: Session, job: ProcessingJob, make_card: Callable[..., ProductCard]
) -> None:
    job.workflow_status = "PROCESSING"
    session.commit()
    empty = client.get(f"/api/v1/jobs/{job.id}/progress").json()
    assert (empty["stages_total"], empty["percent"], empty["cards_total"]) == (0, 0, 0)
    session.add_all(
        [
            ProcessingStageRun(processing_job_id=job.id, stage_name="parse", status="SUCCEEDED"),
            ProcessingStageRun(processing_job_id=job.id, stage_name="ocr", status="FAILED", attempt=1),
            ProcessingStageRun(processing_job_id=job.id, stage_name="ocr", status="SUCCEEDED", attempt=2),
            ProcessingStageRun(processing_job_id=job.id, stage_name="content", status="RUNNING"),
            ProcessingStageRun(processing_job_id=job.id, stage_name="export", status="FAILED"),
        ]
    )
    make_card()
    session.commit()
    progress = client.get(f"/api/v1/jobs/{job.id}/progress").json()
    assert progress["stages_total"] == 4 and progress["stages_succeeded"] == 2
    assert (progress["stages_failed"], progress["stages_running"], progress["percent"]) == (1, 1, 50)
    assert progress["cards_total"] == 1 and progress["is_terminal"] is False
    job.workflow_status = "READY_FOR_REVIEW"
    session.commit()
    assert client.get(f"/api/v1/jobs/{job.id}/progress").json()["is_terminal"] is True
    job.workflow_status = "DONE"
    session.commit()
    assert client.get(f"/api/v1/jobs/{job.id}/progress").json()["is_terminal"] is True
    assert client.get(f"/api/v1/jobs/{uuid4()}/progress").status_code == 404


def test_quality_report_endpoint(
    client: TestClient, session: Session, job: ProcessingJob, make_card: Callable[..., ProductCard]
) -> None:
    card = make_card()
    session.add_all(
        [
            AIUsageRecord(
                processing_job_id=job.id, provider="p", model_id="m", operation="o", actual_amount=Decimal("0.4")
            ),
            AIUsageRecord(
                processing_job_id=job.id, provider="p", model_id="m", operation="o", estimated_amount=Decimal("0.1")
            ),
        ]
    )
    session.commit()
    detail = client.get(f"/api/v1/cards/{card.card_id}").json()
    client.post(
        f"/api/v1/cards/{card.card_id}/review",
        json={"version": 1, "fingerprint": detail["fingerprint"], "decision": "APPROVED"},
    )
    report = client.get(f"/api/v1/jobs/{job.id}/quality-report").json()
    assert report["persisted"] is False and report["approved_cards_count"] == 1
    assert (report["ai_cost_actual"], report["ai_cost_estimated"], report["ai_cost_unknown"]) == (
        "0.400000",
        "0.100000",
        False,
    )
    per_card = report["metrics"]["ai"]["cost_per_approved_card"]
    assert per_card["value"] == "0.500000" and per_card["basis"] == "actual_plus_estimated"
    saved = client.get(f"/api/v1/jobs/{job.id}/quality-report", params={"persist": "true"}).json()
    assert saved["persisted"] is True and saved["approved_cards_count"] == 1
    assert session.query(ProcessingQualityReport).count() == 1
    assert client.get(f"/api/v1/jobs/{uuid4()}/quality-report").status_code == 404


def test_cancel_processing_is_terminal_and_idempotent(client: TestClient, session: Session, job: ProcessingJob) -> None:
    job.workflow_status = "PROCESSING"
    job.processing_outcome = "IN_PROGRESS"
    session.commit()
    url = f"/api/v1/jobs/{job.id}/cancel"
    first = client.post(url)
    assert first.status_code == 200
    assert (first.json()["workflow_status"], first.json()["processing_outcome"]) == ("CANCELLED", "CANCELLED")
    assert client.post(url).status_code == 200
    assert client.get(f"/api/v1/jobs/{job.id}/progress").json()["is_terminal"] is True


def test_cancel_finished_job_conflicts(client: TestClient, job: ProcessingJob) -> None:
    response = client.post(f"/api/v1/jobs/{job.id}/cancel")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "JOB_NOT_CANCELLABLE"


def test_skip_file_retries_starts_matching_once(client: TestClient, session: Session, job: ProcessingJob) -> None:
    job.workflow_status = "RETRYING_FILES"
    job.settings_snapshot = {"file_round": 2, "failed_documents": [str(uuid4())]}
    session.commit()
    url = f"/api/v1/jobs/{job.id}/skip-file-retries"
    response = client.post(url)
    assert response.status_code == 200
    assert response.json()["workflow_status"] == "MATCHING"
    session.refresh(job)
    assert job.settings_snapshot["skip_file_retries"] is True
    assert session.query(OutboxEvent).filter_by(event_type="job.finalize_products").count() == 1
    assert client.post(url).status_code == 409


def test_ai_decision_requires_pause_and_schedules_remaining_cards(
    client: TestClient, session: Session, job: ProcessingJob
) -> None:
    """Пользователь выбирает продолжение; сервер сохраняет режим и ставит незавершённый документ в очередь."""
    document_id = str(uuid4())
    job.workflow_status = "AWAITING_AI_DECISION"
    job.settings_snapshot = {"ai_pending_documents": [document_id], "ai_provider_rounds": 2}
    session.commit()
    url = f"/api/v1/jobs/{job.id}/ai-decision"
    response = client.post(url, json={"decision": "deterministic"})
    assert response.status_code == 200
    assert response.json()["workflow_status"] == "GENERATING_CARDS"
    session.refresh(job)
    assert job.settings_snapshot["card_generation_mode"] == "deterministic"
    assert job.settings_snapshot["ai_pending_documents"] == []
    event = session.query(OutboxEvent).filter_by(event_type="job.resume_card_generation").one()
    assert event.payload == {"processing_job_id": str(job.id), "source_document_id": document_id}
    assert client.post(url, json={"decision": "retry_ai"}).status_code == 409


def test_resume_skips_celery_when_card_content_already_running(
    client: TestClient, session: Session, job: ProcessingJob
) -> None:
    """Pause→resume при живом finalize не ставит вторую Celery-задачу генерации карточек."""
    from datetime import UTC, datetime
    from unittest.mock import patch

    from app.schemas.enums import StageRunStatus, WorkflowStatus

    document = SourceDocument(
        processing_job_id=job.id,
        original_filename="photo.jpg",
        content_sha256="a" * 64,
        storage_key="quarantine/photo.jpg",
        size_bytes=64,
        scan_status="CLEAN",
        source_metadata_raw={},
    )
    session.add(document)
    session.flush()
    job.workflow_status = WorkflowStatus.PAUSED.value
    job.settings_snapshot = {
        "paused_from_status": WorkflowStatus.GENERATING_CARDS.value,
        "paused_document_id": str(document.id),
    }
    session.add(
        ProcessingStageRun(
            processing_job_id=job.id,
            source_document_id=document.id,
            stage_name="card_content",
            status=StageRunStatus.RUNNING.value,
            attempt=1,
            checkpoint={"items_done": 0, "items_total": 1, "cards": 0},
            started_at=datetime.now(UTC),
        )
    )
    session.commit()

    with patch("app.workers.tasks.resume_card_generation_stage.apply_async") as schedule:
        response = client.post(f"/api/v1/jobs/{job.id}/resume")

    assert response.status_code == 200
    assert response.json()["workflow_status"] == WorkflowStatus.GENERATING_CARDS.value
    schedule.assert_not_called()
