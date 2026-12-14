"""Pre-flight Health Audit карточек перед публикацией и алерты с маскированием секретов."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from app.services.diagnostics import extract_url_secrets, sanitize_error_message


class PreflightIssue(BaseModel):
    """Единичная проблема, выявленная при pre-flight проверке карточки."""

    code: str
    severity: Literal["error", "warning"]
    field: str | None = None
    message: str


class PreflightHealthSummary(BaseModel):
    """Сводный результат pre-flight аудита карточки."""

    status: Literal["ok", "warning", "error"]
    issues: list[PreflightIssue] = Field(default_factory=list)


def audit_card_preflight(
    card_payload: Mapping[str, Any],
    *,
    require_images: bool = True,
) -> PreflightHealthSummary:
    """Проверяет готовность карточки к публикации: заголовок, цена, валюта, описание, изображения."""
    issues: list[PreflightIssue] = []

    title = str(card_payload.get("title") or "").strip()
    if not title:
        issues.append(
            PreflightIssue(
                code="missing_title",
                severity="error",
                field="title",
                message="Не заполнен заголовок карточки.",
            )
        )
    elif len(title) < 3:
        issues.append(
            PreflightIssue(
                code="short_title",
                severity="warning",
                field="title",
                message="Заголовок карточки слишком короткий (менее 3 символов).",
            )
        )

    description = str(card_payload.get("description") or "").strip()
    if not description:
        issues.append(
            PreflightIssue(
                code="missing_description",
                severity="warning",
                field="description",
                message="Отсутствует описание товара.",
            )
        )

    raw_price = card_payload.get("price")
    if raw_price is None or str(raw_price).strip() == "":
        issues.append(
            PreflightIssue(
                code="missing_price",
                severity="error",
                field="price",
                message="Не указана цена товара.",
            )
        )
    else:
        try:
            price = Decimal(str(raw_price))
            if price <= 0:
                issues.append(
                    PreflightIssue(
                        code="non_positive_price",
                        severity="error",
                        field="price",
                        message="Цена товара должна быть больше нуля.",
                    )
                )
        except InvalidOperation:
            issues.append(
                PreflightIssue(
                    code="invalid_price",
                    severity="error",
                    field="price",
                    message="Некорректный формат цены товара.",
                )
            )

    currency = str(card_payload.get("currency") or "").strip().upper()
    if not currency or len(currency) != 3:
        issues.append(
            PreflightIssue(
                code="invalid_currency",
                severity="error",
                field="currency",
                message="Валюта должна быть указана в формате ISO 4217 (3 символа).",
            )
        )

    raw_images = card_payload.get("images")
    images = [str(item).strip() for item in raw_images if str(item).strip()] if isinstance(raw_images, list) else []
    if require_images and not images:
        issues.append(
            PreflightIssue(
                code="missing_images",
                severity="warning",
                field="images",
                message="У карточки нет прикреплённых изображений.",
            )
        )
    elif len(images) != len(set(images)):
        issues.append(
            PreflightIssue(
                code="duplicate_images",
                severity="warning",
                field="images",
                message="В списке изображений обнаружены дубликаты.",
            )
        )

    if any(issue.severity == "error" for issue in issues):
        overall: Literal["ok", "warning", "error"] = "error"
    elif issues:
        overall = "warning"
    else:
        overall = "ok"

    return PreflightHealthSummary(status=overall, issues=issues)


async def send_preflight_alerts(
    summary: PreflightHealthSummary,
    *,
    card_id: str,
    webhook_url: str = "",
    telegram_bot_token: str = "",
    telegram_chat_id: str = "",
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[list[str], list[str]]:
    """Отправляет алерты о проблемах pre-flight в Webhook/Telegram с маскированием секретов в ошибках."""
    delivered: list[str] = []
    errors: list[str] = []

    webhook = webhook_url.strip()
    bot_token = telegram_bot_token.strip()
    chat_id = telegram_chat_id.strip()
    if not webhook and not (bot_token and chat_id):
        return delivered, errors

    issue_lines = [f"• [{i.severity}] {i.message}" for i in summary.issues[:10]]
    text = f"Pre-flight Audit (card {card_id}) [{summary.status}]:\n" + ("\n".join(issue_lines) or "OK")

    webhook_secrets = extract_url_secrets(webhook)
    async with httpx.AsyncClient(timeout=10.0, transport=transport) as client:
        if webhook:
            try:
                resp = await client.post(
                    webhook,
                    json={
                        "card_id": card_id,
                        "status": summary.status,
                        "message": text,
                        "issues": [i.model_dump() for i in summary.issues],
                    },
                )
                resp.raise_for_status()
                delivered.append("webhook")
            except Exception as exc:
                errors.append(f"webhook: {sanitize_error_message(exc, extra_secrets=webhook_secrets)}")

        if bot_token and chat_id:
            try:
                tg_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
                resp = await client.post(tg_url, json={"chat_id": chat_id, "text": text})
                resp.raise_for_status()
                delivered.append("telegram")
            except Exception as exc:
                errors.append(f"telegram: {sanitize_error_message(exc, extra_secrets=[bot_token])}")

    return delivered, errors
