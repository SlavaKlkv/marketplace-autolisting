"""Локализация системных сообщений: готовность, магазин, уточнения, Accept-Language."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.localization import system_messages


def test_normalize_locale_and_accept_language() -> None:
    assert system_messages.normalize_locale(None) == "ru"
    assert system_messages.normalize_locale("en-US") == "en"
    assert system_messages.normalize_locale("zh") == "zh-CN"
    assert system_messages.normalize_locale("de") == "ru"
    assert system_messages.locale_from_accept_language("en-GB,en;q=0.8") == "en"
    assert system_messages.locale_from_accept_language("zh-CN,zh;q=0.9,en;q=0.8") == "zh-CN"
    assert system_messages.locale_from_accept_language(None) == "ru"


def test_localize_readiness_report_by_locale() -> None:
    from app.services.readiness import ReadinessCheck, ReadinessReport

    report = ReadinessReport(
        ready=False,
        checks=[
            ReadinessCheck(
                code="field:price",
                ok=False,
                message="Обязательное поле «price» не заполнено",
                params={"field": "price"},
            ),
            ReadinessCheck(
                code="media",
                ok=False,
                message="Медиа: 0 из 1 необходимых",
                params={"have": 0, "need": 1},
            ),
            ReadinessCheck(
                code="approval",
                ok=False,
                message="Текущая версия не подтверждена",
                params={"ok": False},
            ),
        ],
    )
    en = {c.code: c.message for c in system_messages.localize_readiness_report(report, "en").checks}
    assert en["field:price"] == "Required field “Price” is missing"
    assert en["media"] == "Media: 0 of 1 required"
    assert en["approval"] == "Current version is not approved"

    zh = {c.code: c.message for c in system_messages.localize_readiness_report(report, "zh-CN").checks}
    assert "必填" in zh["field:price"] and "0/1" in zh["media"]
    assert zh["approval"] == "当前版本未确认"

    ru = {c.code: c.message for c in system_messages.localize_readiness_report(report, "ru").checks}
    assert ru["field:price"] == "Обязательное поле «Цена» не заполнено"
    assert ru["media"] == "Медиа: 0 из 1 необходимых"


def test_localize_marketplace_issue_by_locale() -> None:
    from app.marketplace.base import ReadinessIssue

    issue = ReadinessIssue(
        code="TITLE_TOO_LONG",
        message="Заголовок длиннее 200 символов.",
        params={"limit": 200},
    )
    localized = system_messages.localize_marketplace_issue_list([issue], "en")[0]
    assert localized.message == "Title is longer than 200 characters."
    zh_issue = system_messages.localize_marketplace_issue_list([issue], "zh-CN")[0]
    assert "200" in zh_issue.message


def test_localize_clarification_question_and_options() -> None:
    question = system_messages.localize_clarification_question(
        "SIMILAR_PRODUCTS_CONFLICT",
        "Похожие товары «A» и «B» — объединить их в одну карточку или оставить разными?",
        "en",
        params={"left": "A", "right": "B"},
    )
    assert "Similar products" in question and "“A”" in question and "“B”" in question

    options = system_messages.localize_clarification_options(
        [
            {"action": "merge", "label": "Объединить в один товар"},
            {"action": "keep_separate", "label": "Оставить разными товарами"},
        ],
        "zh-CN",
    )
    assert options[0]["label"] == "合并为一个商品"
    assert options[1]["label"] == "保持为不同商品"

    skip = system_messages.localize_clarification_options([{"action": "skip", "label": "Не товар / пропустить"}], "en")
    assert skip[0]["label"] == "Not a product / skip"


def test_card_readiness_endpoint_localizes_by_accept_language(
    client: TestClient, session: Session, make_card: Any
) -> None:
    card = make_card()
    ru = client.get(f"/api/v1/cards/{card.card_id}/readiness").json()
    ru_messages = {c["code"]: c["message"] for c in ru["checks"]}
    assert ru_messages["media"].startswith("Медиа: 0 из")

    en = client.get(f"/api/v1/cards/{card.card_id}/readiness", headers={"Accept-Language": "en"}).json()
    en_messages = {c["code"]: c["message"] for c in en["checks"]}
    assert en_messages["approval"] == "Current version is not approved"
    assert en_messages["media"].startswith("Media: 0 of")

    zh = client.get(f"/api/v1/cards/{card.card_id}/readiness", headers={"Accept-Language": "zh-CN"}).json()
    zh_messages = {c["code"]: c["message"] for c in zh["checks"]}
    assert zh_messages["approval"] == "当前版本未确认"
