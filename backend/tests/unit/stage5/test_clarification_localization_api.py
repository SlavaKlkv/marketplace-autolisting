"""Локализация уточнений через API по заголовку `Accept-Language`."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import ProcessingJob
from app.services.clarification import create_clarification


def test_clarification_question_and_options_localized_by_accept_language(
    client: TestClient, session: Session, job: ProcessingJob
) -> None:
    create_clarification(
        session,
        processing_job_id=job.id,
        question_id="q-locale-media",
        scope_type="media",
        scope_entity_ids=[str(uuid4())],
        target_field="media",
        reason="AMBIGUOUS_MEDIA_ASSOCIATION",
        question_text="К какому товару относится это изображение (Recessed downlight fixture)?",
        question_params={"summary": "Recessed downlight fixture"},
        is_blocking=False,
        answer_options=[
            {"action": "skip", "label": "Не товар / пропустить"},
            {"product_id": "p1", "label": "Recessed downlight fixture"},
        ],
    )
    session.commit()

    ru = client.get("/api/v1/cards/clarifications", params={"job_id": str(job.id)}).json()
    ru_item = next(item for item in ru if item["question_id"] == "q-locale-media")
    assert ru_item["question_text"].startswith("К какому товару")
    assert ru_item["answer_options"][0]["label"] == "Не товар / пропустить"

    zh = client.get(
        "/api/v1/cards/clarifications", params={"job_id": str(job.id)}, headers={"Accept-Language": "zh-CN"}
    ).json()
    zh_item = next(item for item in zh if item["question_id"] == "q-locale-media")
    assert zh_item["question_text"].startswith("这张图片属于哪个商品")
    assert zh_item["answer_options"][0]["label"] == "不是商品 / 跳过"

    en = client.get(
        "/api/v1/cards/clarifications", params={"job_id": str(job.id)}, headers={"Accept-Language": "en"}
    ).json()
    en_item = next(item for item in en if item["question_id"] == "q-locale-media")
    assert en_item["question_text"].startswith("Which product does this image belong to")
    assert en_item["answer_options"][0]["label"] == "Not a product / skip"
