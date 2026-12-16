"""HTTP API карточек: Side-by-side Review, версионное согласование, уточнения, готовность, курсы."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import FieldEvidence, FieldReviewItem, OutboxEvent, ProcessingJob, ProductCard, ProductMedia
from app.services.clarification import create_clarification
from tests.unit.stage5.conftest import override_settings


def _guard(card: dict[str, Any]) -> dict[str, Any]:
    return {"version": card["version"], "fingerprint": card["fingerprint"]}


def test_list_and_get_card_detail(client: TestClient, session: Session, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    product_id = uuid4()
    card.product_id = product_id
    media = ProductMedia(
        processing_job_id=card.processing_job_id, product_id=product_id, storage_key="k/a.jpg", content_sha256="1" * 64
    )
    session.add(media)
    session.commit()

    listing = client.get("/api/v1/cards", params={"job_id": str(card.processing_job_id)}).json()
    assert [item["card_id"] for item in listing] == [str(card.card_id)]
    assert client.get("/api/v1/cards", params={"approval_status": "APPROVED"}).json() == []

    detail = client.get(f"/api/v1/cards/{card.card_id}").json()
    assert detail["version"] == 1 and detail["approval_status"] == "PENDING"
    assert detail["field_origins"]["title"] == "DETERMINISTIC"
    assert detail["payload"]["generation"]["field_origin_policy"] == "producer"
    assert {loc["locale"] for loc in detail["locales"]} == {"ru", "en", "zh-CN"}
    ru = next(loc for loc in detail["locales"] if loc["locale"] == "ru")
    assert ru["is_original"] and ru["origin_label"] == "Оригинал"
    assert detail["media"][0]["storage_key"] == "k/a.jpg" and detail["approval_current"] is False
    checks = {c["code"]: c["ok"] for c in detail["readiness"]["checks"]}
    assert checks["media"] is True and checks["approval"] is False and detail["readiness"]["ready"] is False
    assert client.get(f"/api/v1/cards/{card.card_id}", params={"version": 1}).json()["version"] == 1
    assert client.get(f"/api/v1/cards/{card.card_id}", params={"version": 9}).status_code == 404
    assert client.get(f"/api/v1/cards/{uuid4()}").json()["error"]["code"] == "CARD_NOT_FOUND"
    assert client.get(f"/api/v1/cards/{card.card_id}/locales").json()[0]["locale"] == "en"
    assert client.get(f"/api/v1/cards/{card.card_id}/media").json()[0]["is_primary"] is False


def test_legacy_card_detail_relabels_template_text(
    client: TestClient, session: Session, make_card: Callable[..., ProductCard]
) -> None:
    """Карточка без политики происхождения отдаёт дословный текст как факт каталога, склейку — как правило."""
    card = make_card()
    payload = dict(card.payload)
    generation = dict(payload["generation"])
    generation.pop("field_origin_policy", None)
    payload["generation"] = generation
    origins = dict(payload["field_origins"])
    origins["title"] = "GENERATED"
    origins["description"] = "GENERATED"
    payload["field_origins"] = origins
    card.payload = payload
    session.commit()

    detail = client.get(f"/api/v1/cards/{card.card_id}").json()
    assert detail["field_origins"]["title"] == "DETERMINISTIC"
    assert detail["field_origins"]["description"] == "SOURCE_DOCUMENT"
    assert detail["payload"]["field_origins"]["description"] == "SOURCE_DOCUMENT"


def test_edit_then_stale_review_is_blocked(client: TestClient, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    v1 = client.get(f"/api/v1/cards/{card.card_id}").json()
    approved = client.post(
        f"/api/v1/cards/{card.card_id}/review", json={**_guard(v1), "decision": "APPROVED", "reviewer": "tg:1"}
    )
    assert approved.status_code == 200 and approved.json()["approval_status"] == "APPROVED"
    assert client.get(f"/api/v1/cards/{card.card_id}").json()["approval_current"] is True

    edited = client.patch(
        f"/api/v1/cards/{card.card_id}",
        json={**{"expected_version": 1}, "fields": {"title": "Правка"}, "media": {"primary": "m", "excluded": []}},
    )
    assert edited.status_code == 200
    body = edited.json()
    assert body["created_new_version"] is True
    assert (body["card"]["version"], body["card"]["approval_status"]) == (2, "PENDING")

    stale = client.post(f"/api/v1/cards/{card.card_id}/review", json={**_guard(v1), "decision": "APPROVED"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_APPROVAL"
    stale_edit = client.patch(f"/api/v1/cards/{card.card_id}", json={"expected_version": 1, "fields": {"title": "x"}})
    assert stale_edit.status_code == 409

    history = client.get(f"/api/v1/cards/{card.card_id}/versions").json()
    assert [(h["to_version"], h["change_source"]) for h in history] == [(1, "GENERATION"), (2, "USER_EDIT")]
    unknown = client.patch(f"/api/v1/cards/{card.card_id}", json={"fields": {"gtin": "1"}})
    assert unknown.status_code == 422


def test_patch_card_locale_edits_clear_price_and_clear_attribute(
    client: TestClient, make_card: Callable[..., ProductCard]
) -> None:
    card = make_card()
    v1 = client.get(f"/api/v1/cards/{card.card_id}").json()
    patched = client.patch(
        f"/api/v1/cards/{card.card_id}",
        json={
            "expected_version": v1["version"],
            "expected_fingerprint": v1["fingerprint"],
            "fields": {"title": "Новое название", "attributes": {"brand": "", "color": "синий"}},
            "locale_edits": {"ru": {"title": "Новое название", "description": "Новое описание"}},
            "clear_price": True,
            "category": {"code": "MANUAL", "path": "Электрика / Автоматы"},
        },
    )
    assert patched.status_code == 200
    assert patched.json()["created_new_version"] is True

    detail = client.get(f"/api/v1/cards/{card.card_id}").json()
    assert detail["price"] is None
    assert detail["category_path"] == "Электрика / Автоматы"
    assert "brand" not in detail["payload"]["fields"]["attributes"]
    assert detail["field_origins"]["attributes.brand"] == "USER_INPUT"
    assert detail["payload"]["fields"]["attributes"]["color"] == "синий"
    ru = next(loc for loc in detail["locales"] if loc["locale"] == "ru")
    assert ru["title"] == "Новое название"
    assert ru["description"] == "Новое описание"
    assert ru["fields"]["price_display"] is None


def test_edit_locale_and_bulk_review(client: TestClient, make_card: Callable[..., ProductCard]) -> None:
    first, second = make_card(), make_card({"title": "Стол", "price": "5", "currency": "RUB", "model_code": "T1"})
    first_detail = client.get(f"/api/v1/cards/{first.card_id}").json()
    second_detail = client.get(f"/api/v1/cards/{second.card_id}").json()
    locale = client.put(f"/api/v1/cards/{first.card_id}/locales/en", json={"title": "English title"})
    assert locale.status_code == 200 and locale.json()["card"]["version"] == 2

    bulk = client.post(
        "/api/v1/cards/review/bulk",
        json={
            "decision": "APPROVED",
            "reviewer": "tg:1",
            "items": [
                {"card_id": str(first.card_id), **_guard(first_detail)},  # устарела после правки локали
                {"card_id": str(second.card_id), **_guard(second_detail)},
                {"card_id": str(uuid4()), "version": 1, "fingerprint": "f" * 16},
            ],
        },
    ).json()
    assert [(r["ok"], r["error_code"]) for r in bulk] == [
        (False, "STALE_APPROVAL"),
        (True, None),
        (False, "CARD_NOT_FOUND"),
    ]
    approved = client.get("/api/v1/cards", params={"approval_status": "APPROVED"}).json()
    assert [c["card_id"] for c in approved] == [str(second.card_id)]


def test_regenerate_endpoint(client: TestClient, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    ok = client.post(f"/api/v1/cards/{card.card_id}/regenerate", json={"fields": ["title"], "locale": "ru"})
    assert ok.status_code == 200 and ok.json()["created_new_version"] is False
    bad = client.post(f"/api/v1/cards/{card.card_id}/regenerate", json={"fields": ["gtin"]})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "UNKNOWN_FIELD"
    client.patch(f"/api/v1/cards/{card.card_id}", json={"fields": {"title": "Ручной"}})
    redo = client.post(f"/api/v1/cards/{card.card_id}/regenerate", json={"fields": ["title"], "expected_version": 2})
    assert redo.json()["created_new_version"] is True and redo.json()["card"]["title"].startswith("Ergo")


def _candidate(session: Session, card: ProductCard, field: str, value: str) -> FieldReviewItem:
    evidence = FieldEvidence(
        processing_job_id=card.processing_job_id,
        target_field=field,
        association_status="CANDIDATE",
        source_type="EXTERNAL_WEB",
        publisher_domain="example.com",
        canonical_url="https://example.com/p",
    )
    session.add(evidence)
    session.flush()
    item = FieldReviewItem(
        processing_job_id=card.processing_job_id,
        product_card_id=card.id,
        evidence_id=evidence.id,
        target_field=field,
        candidate_value=value,
    )
    session.add(item)
    session.commit()
    return item


def test_field_review_endpoints(client: TestClient, session: Session, make_card: Callable[..., ProductCard]) -> None:
    card = make_card()
    weight = _candidate(session, card, "weight", "12 кг")
    warranty = _candidate(session, card, "warranty", "2 года")
    _candidate(session, card, "price", "")  # пустая заглушка missing-field — не в review_items
    detail = client.get(f"/api/v1/cards/{card.card_id}").json()
    items = {i["target_field"]: i for i in detail["review_items"]}
    assert "price" not in items
    assert items["weight"]["publisher_domain"] == "example.com" and items["weight"]["source_type"] == "EXTERNAL_WEB"

    accepted = client.post(
        f"/api/v1/cards/{card.card_id}/field-reviews/{weight.id}/decision",
        json={**_guard(detail), "decision": "ACCEPT", "decided_by": "tg:1"},
    ).json()
    assert accepted["created_new_version"] and accepted["card"]["version"] == 2

    stale = client.post(
        f"/api/v1/cards/{card.card_id}/field-reviews/{warranty.id}/decision",
        json={**_guard(detail), "decision": "REJECT"},
    )
    assert stale.status_code == 409
    latest = client.get(f"/api/v1/cards/{card.card_id}").json()
    suitable = client.post(f"/api/v1/cards/{card.card_id}/field-reviews/accept-suitable", json=_guard(latest)).json()
    assert suitable["accepted_item_ids"] == [str(warranty.id)] and suitable["created_new_version"] is True
    nothing = client.post(
        f"/api/v1/cards/{card.card_id}/field-reviews/accept-suitable", json=_guard(suitable["card"])
    ).json()
    assert nothing["accepted_item_ids"] == [] and nothing["created_new_version"] is False
    rejected = _candidate(session, card, "color_x", "z")
    final = client.get(f"/api/v1/cards/{card.card_id}").json()
    res = client.post(
        f"/api/v1/cards/{card.card_id}/field-reviews/{rejected.id}/decision",
        json={**_guard(final), "decision": "REJECT"},
    ).json()
    assert res["created_new_version"] is False


def test_clarification_endpoints(
    client: TestClient, session: Session, job: ProcessingJob, make_card: Callable[..., ProductCard]
) -> None:
    card = make_card()
    create_clarification(
        session,
        processing_job_id=job.id,
        question_id="q-color",
        scope_type="PRODUCT",
        question_text="Какой цвет?",
        target_field="color",
        answer_options=["чёрный", "белый"],
    )
    foreign_product = uuid4()
    create_clarification(
        session,
        processing_job_id=job.id,
        question_id="q-foreign-merge",
        scope_type="product",
        scope_entity_ids=[str(foreign_product), str(uuid4())],
        question_text="Чужой merge?",
        target_field="product_merge",
        is_blocking=False,
        answer_options=[
            {"action": "merge", "label": "merge"},
            {"action": "keep_separate", "label": "keep"},
        ],
    )
    session.commit()
    open_items = client.get("/api/v1/cards/clarifications", params={"job_id": str(job.id)}).json()
    by_id = {item["question_id"]: item for item in open_items}
    assert set(by_id) == {"q-color", "q-foreign-merge"}
    assert by_id["q-color"]["answer_options"] == ["чёрный", "белый"]
    detail = client.get(f"/api/v1/cards/{card.card_id}").json()
    assert [c["question_id"] for c in detail["clarifications"]] == ["q-color"]
    assert {c["code"]: c["ok"] for c in detail["readiness"]["checks"]}["clarifications"] is False

    stale = client.post("/api/v1/cards/clarifications/q-color/answer", json={"answer_text": "x", "question_version": 3})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_CLARIFICATION"
    answered = client.post(
        "/api/v1/cards/clarifications/q-color/answer", json={"answer_text": "чёрный", "question_version": 1}
    ).json()
    assert answered["status"] == "RESOLVED" and answered["answer_text"] == "чёрный"
    assert client.post("/api/v1/cards/clarifications/q-color/answer", json={"answer_text": "чёрный"}).status_code == 200
    assert client.post("/api/v1/cards/clarifications/none/answer", json={"answer_text": "x"}).status_code == 404
    # После ответа вопрос больше не показывается в карточке.
    assert client.get(f"/api/v1/cards/{card.card_id}").json()["clarifications"] == []
    events = session.query(OutboxEvent).filter(OutboxEvent.event_type == "clarification.answered").all()
    assert len(events) == 1  # идемпотентный ключ
    resolved = client.get("/api/v1/cards/clarifications", params={"job_id": str(job.id), "status": "RESOLVED"}).json()
    assert len(resolved) == 1

    request = client.post(f"/api/v1/cards/{card.card_id}/requests", json={"text": "Сделай описание короче"})
    assert request.status_code == 200
    body = request.json()
    assert body["status"] == "RESOLVED" and body["is_blocking"] is False and body["answer_text"].startswith("Сделай")
    assert session.query(OutboxEvent).filter(OutboxEvent.event_type == "card.user_request").count() == 1


def test_readiness_endpoint_and_fx_snapshot(
    client: TestClient, session: Session, make_card: Callable[..., ProductCard]
) -> None:
    card = make_card()
    readiness = client.get(f"/api/v1/cards/{card.card_id}/readiness").json()
    assert readiness["ready"] is False
    failed = {c["code"] for c in readiness["checks"] if not c["ok"]}
    assert failed == {"media", "approval"}

    override_settings(client, fx_static_rates="RUB:USD=0.011,RUB:CNY=0.08")
    first = client.post(f"/api/v1/cards/jobs/{card.processing_job_id}/fx-snapshot")
    assert first.status_code == 200
    body = first.json()
    assert body["new_versions"] == 1 and body["rates"] == {"RUBCNY": "0.08", "RUBUSD": "0.011"}
    latest = client.get(f"/api/v1/cards/{card.card_id}").json()
    assert latest["version"] == 2 and latest["payload"]["fx"]["snapshot_fingerprint"] == body["snapshot_fingerprint"]
    en = next(loc for loc in latest["locales"] if loc["locale"] == "en")
    assert en["fields"]["price_display"]["converted"]["amount"] == "13.21"
    # Курс изменился → снова новая PENDING-версия
    override_settings(client, fx_static_rates="RUB:USD=0.012,RUB:CNY=0.08")
    second = client.post(f"/api/v1/cards/jobs/{card.processing_job_id}/fx-snapshot").json()
    assert second["new_versions"] == 1
    assert client.get(f"/api/v1/cards/{card.card_id}").json()["version"] == 3
    assert client.post(f"/api/v1/cards/jobs/{uuid4()}/fx-snapshot").status_code == 404
    assert Decimal(second["rates"]["RUBUSD"]) == Decimal("0.012")
    fx_rates = client.get("/api/v1/cards/fx-rates", params={"base": "RUB", "targets": "USD,CNY,RUB"}).json()
    assert fx_rates["base"] == "RUB"
    assert fx_rates["rates"]["RUB"] == "1"
    assert Decimal(fx_rates["rates"]["USD"]) == Decimal("0.012")
    assert Decimal(fx_rates["rates"]["CNY"]) == Decimal("0.08")
