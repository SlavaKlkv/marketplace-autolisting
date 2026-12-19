"""Админ-список задач: серверная пагинация, фильтры, сортировка, архив и restore."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.models import ProcessingJob


@pytest.fixture
def jobs(session: Session) -> list[ProcessingJob]:
    """Три задачи с разным created_at/статусом; одна в архиве."""
    base = datetime(2026, 1, 1, tzinfo=UTC)
    created = [
        ProcessingJob(workflow_status="FAILED", processing_outcome="FAILED", created_at=base),
        ProcessingJob(
            workflow_status="READY_FOR_REVIEW", processing_outcome="COMPLETED", created_at=base + timedelta(days=1)
        ),
        ProcessingJob(
            workflow_status="DONE",
            processing_outcome="COMPLETED",
            created_at=base + timedelta(days=2),
            archived_at=base + timedelta(days=10),
        ),
    ]
    session.add_all(created)
    session.commit()
    return created


def test_list_is_paginated_with_total_and_hides_archived_by_default(
    client: TestClient, jobs: list[ProcessingJob]
) -> None:
    first = client.get("/api/v1/admin/jobs", params={"limit": 1, "offset": 0}).json()
    assert first["total"] == 2
    assert [item["id"] for item in first["items"]] == [str(jobs[1].id)]
    second = client.get("/api/v1/admin/jobs", params={"limit": 1, "offset": 1}).json()
    assert [item["id"] for item in second["items"]] == [str(jobs[0].id)]
    assert second["total"] == 2


def test_list_archived_modes_and_filters(client: TestClient, jobs: list[ProcessingJob]) -> None:
    only = client.get("/api/v1/admin/jobs", params={"archived": "only"}).json()
    assert only["total"] == 1 and only["items"][0]["id"] == str(jobs[2].id)
    assert only["items"][0]["archived_at"] is not None

    all_items = client.get("/api/v1/admin/jobs", params={"archived": "all"}).json()
    assert all_items["total"] == 3

    failed = client.get("/api/v1/admin/jobs", params={"workflow_status": "FAILED"}).json()
    assert failed["total"] == 1 and failed["items"][0]["id"] == str(jobs[0].id)

    archived_failed = client.get(
        "/api/v1/admin/jobs", params={"archived": "only", "processing_outcome": "COMPLETED"}
    ).json()
    assert [item["id"] for item in archived_failed["items"]] == [str(jobs[2].id)]


def test_list_sort_and_reverse(client: TestClient, jobs: list[ProcessingJob]) -> None:
    asc = client.get("/api/v1/admin/jobs", params={"order": "asc"}).json()
    assert [item["id"] for item in asc["items"]] == [str(jobs[0].id), str(jobs[1].id)]
    desc = client.get("/api/v1/admin/jobs", params={"order": "desc"}).json()
    assert [item["id"] for item in desc["items"]] == [str(jobs[1].id), str(jobs[0].id)]

    by_status = client.get("/api/v1/admin/jobs", params={"sort": "workflow_status", "order": "asc"}).json()
    assert [item["workflow_status"] for item in by_status["items"]] == ["FAILED", "READY_FOR_REVIEW"]


def test_list_accepts_workflow_status_group(client: TestClient, session: Session) -> None:
    """Группа UI-статуса «Идёт обработка» фильтрует по PROCESSING и RETRYING_FILES разом."""
    base = datetime(2026, 2, 1, tzinfo=UTC)
    processing = ProcessingJob(workflow_status="PROCESSING", processing_outcome="IN_PROGRESS", created_at=base)
    retrying = ProcessingJob(
        workflow_status="RETRYING_FILES", processing_outcome="IN_PROGRESS", created_at=base + timedelta(minutes=1)
    )
    done = ProcessingJob(workflow_status="DONE", processing_outcome="COMPLETED", created_at=base + timedelta(minutes=2))
    session.add_all([processing, retrying, done])
    session.commit()

    grouped = client.get("/api/v1/admin/jobs", params={"workflow_status": "PROCESSING,RETRYING_FILES"}).json()
    assert {item["workflow_status"] for item in grouped["items"]} == {"PROCESSING", "RETRYING_FILES"}
    assert grouped["total"] == 2
    single = client.get("/api/v1/admin/jobs", params={"workflow_status": "DONE,RETRYING_FILES"}).json()
    assert {item["workflow_status"] for item in single["items"]} == {"DONE", "RETRYING_FILES"}
    assert client.get("/api/v1/admin/jobs", params={"workflow_status": "NOPE"}).status_code == 422


def test_list_rejects_unknown_sort(client: TestClient) -> None:
    assert client.get("/api/v1/admin/jobs", params={"sort": "nope"}).status_code == 422
    assert client.get("/api/v1/admin/jobs", params={"archived": "yes"}).status_code == 422


def test_restore_returns_job_to_main_list(client: TestClient, session: Session, jobs: list[ProcessingJob]) -> None:
    archived_id = jobs[2].id
    response = client.post(f"/api/v1/admin/jobs/{archived_id}/restore", headers={"X-Admin-Actor": "ops"})
    assert response.status_code == 200
    assert response.json()["archived_at"] is None

    session.expire_all()
    assert session.get(ProcessingJob, archived_id).archived_at is None  # type: ignore[union-attr]
    assert client.get("/api/v1/admin/jobs").json()["total"] == 3
    assert client.get("/api/v1/admin/jobs", params={"archived": "only"}).json()["total"] == 0


def test_restore_active_job_is_idempotent_and_unknown_is_404(client: TestClient, jobs: list[ProcessingJob]) -> None:
    active = client.post(f"/api/v1/admin/jobs/{jobs[0].id}/restore")
    assert active.status_code == 200 and active.json()["archived_at"] is None
    missing = client.post("/api/v1/admin/jobs/00000000-0000-0000-0000-000000000000/restore")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "JOB_NOT_FOUND"
