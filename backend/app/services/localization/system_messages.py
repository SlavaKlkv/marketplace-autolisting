"""Централизованная локализация системных сообщений (готовность, магазин, уточнения).

Системные сообщения — фиксированные шаблоны с машинным `code`/`kind` и параметрами.
Перевод хранится в реестре `_TEXT_TABLE` для всех поддерживаемых локалей (`ru`, `en`, `zh-CN`),
поэтому строки готовности и уточнений не зависят от LLM и доступны офлайн.

Динамический контент (названия товаров, `visual_summary` из VLM) переводится через
`TextTranslator` (см. `translate_dynamic_text`) с проверкой сохранения чисел.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.schemas.enums import SupportedLocale
from app.services.localization.language import detect_language
from app.services.localization.translation import _translate_safely
from app.services.localization.translator import TextTranslator

DEFAULT_LOCALE = SupportedLocale.RU.value


def normalize_locale(locale: str | None) -> str:
    """Приводит локаль запроса к одной из поддерживаемых (`ru`, `en`, `zh-CN`), иначе — `ru`."""
    if not locale:
        return DEFAULT_LOCALE
    raw = locale.strip()
    for candidate in SupportedLocale:
        if candidate.value.lower() == raw.lower():
            return candidate.value
    lowered = raw.lower()
    if lowered.startswith("zh"):
        return SupportedLocale.ZH_CN.value
    if lowered.startswith("en"):
        return SupportedLocale.EN.value
    if lowered.startswith("ru"):
        return SupportedLocale.RU.value
    return DEFAULT_LOCALE


def locale_from_accept_language(header: str | None) -> str:
    """Берёт первый поддерживаемый язык из заголовка `Accept-Language` (или `ru`)."""
    if not header:
        return DEFAULT_LOCALE
    for part in header.split(","):
        tag = part.split(";")[0].strip()
        if not tag:
            continue
        normalized = normalize_locale(tag)
        if normalized != DEFAULT_LOCALE or tag.lower().startswith("ru"):
            return normalized
    return DEFAULT_LOCALE


# ─────────────────────────── шаблоны системных сообщений ───────────────────────────

# Локализованные подписи полей для шаблонов `field:<name>` (согласованы с фронтенд-ключами `factLabel*`).
_FIELD_LABELS: dict[str, dict[str, str]] = {
    "title": {"ru": "Название", "en": "Title", "zh-CN": "标题"},
    "description": {"ru": "Описание", "en": "Description", "zh-CN": "描述"},
    "price": {"ru": "Цена", "en": "Price", "zh-CN": "价格"},
    "category": {"ru": "Категория", "en": "Category", "zh-CN": "类目"},
    "sku": {"ru": "Артикул", "en": "SKU", "zh-CN": "货号"},
    "brand": {"ru": "Бренд", "en": "Brand", "zh-CN": "品牌"},
}

_TEXT_TABLE: dict[str, dict[str, str]] = {
    # готовность карточки — поля
    "readiness_field_ok": {
        "ru": "Обязательное поле «{field}» заполнено",
        "en": "Required field “{field}” is filled",
        "zh-CN": "必填字段“{field}”已填写",
    },
    "readiness_field_missing": {
        "ru": "Обязательное поле «{field}» не заполнено",
        "en": "Required field “{field}” is missing",
        "zh-CN": "必填字段“{field}”未填写",
    },
    # готовность карточки — локали
    "readiness_locales_ok": {
        "ru": "Все локали заполнены",
        "en": "All locales are filled",
        "zh-CN": "所有语言均已填写",
    },
    "readiness_locales_missing": {
        "ru": "Нет заполненных локалей карточки",
        "en": "No filled card locales",
        "zh-CN": "商品卡没有已填写的语言",
    },
    "readiness_locales_untranslated": {
        "ru": "Не переведено название для локалей: {locales}",
        "en": "Title is not translated for locales: {locales}",
        "zh-CN": "以下语言的标题未翻译：{locales}",
    },
    # готовность карточки — медиа, уточнения, подтверждение
    "readiness_media": {
        "ru": "Медиа: {have} из {need} необходимых",
        "en": "Media: {have} of {need} required",
        "zh-CN": "媒体：{have}/{need}（需要）",
    },
    "readiness_clarifications_ok": {
        "ru": "Нет открытых блокирующих уточнений",
        "en": "No open blocking clarifications",
        "zh-CN": "没有未解决的阻塞性澄清",
    },
    "readiness_clarifications_open": {
        "ru": "Открытых блокирующих уточнений: {count}",
        "en": "Open blocking clarifications: {count}",
        "zh-CN": "未解决的阻塞性澄清：{count}",
    },
    "readiness_approval_ok": {
        "ru": "Действующее подтверждение текущей версии",
        "en": "Current version is approved",
        "zh-CN": "当前版本已确认",
    },
    "readiness_approval_missing": {
        "ru": "Текущая версия не подтверждена",
        "en": "Current version is not approved",
        "zh-CN": "当前版本未确认",
    },
    # замечания готовности к публикации в магазин
    "market_price_missing": {
        "ru": "Не задана цена продажи.",
        "en": "Sale price is not set.",
        "zh-CN": "未设置销售价格。",
    },
    "market_price_not_confirmed": {
        "ru": "Цена продажи должна быть подтверждена.",
        "en": "Sale price must be confirmed.",
        "zh-CN": "必须确认销售价格。",
    },
    "market_price_invalid": {
        "ru": "Цена должна быть положительной, не более 2 знаков после запятой.",
        "en": "Price must be positive with at most 2 decimal places.",
        "zh-CN": "价格必须为正数，且小数不超过两位。",
    },
    "market_currency_invalid": {
        "ru": "Код валюты должен быть ISO 4217 (например, RUB).",
        "en": "Currency code must be ISO 4217 (e.g. RUB).",
        "zh-CN": "货币代码必须符合 ISO 4217（例如 RUB）。",
    },
    "market_currency_unsupported": {
        "ru": "Валюта {currency} не поддерживается для площадки {adapter}.",
        "en": "Currency {currency} is not supported for marketplace {adapter}.",
        "zh-CN": "货币 {currency} 不支持该平台 {adapter}。",
    },
    "market_currency_mismatch": {
        "ru": "Валюта карточки {currency} не совпадает с валютой магазина {store_currency}.",
        "en": "Card currency {currency} does not match store currency {store_currency}.",
        "zh-CN": "商品卡货币 {currency} 与商店货币 {store_currency} 不一致。",
    },
    "market_version_conflict": {
        "ru": "Версия карточки устарела: в черновике {draft}, актуальная {actual}.",
        "en": "Card version is outdated: draft has {draft}, current is {actual}.",
        "zh-CN": "商品卡版本已过期：草稿为 {draft}，当前为 {actual}。",
    },
    "market_fingerprint_missing": {
        "ru": "Карточка ещё не одобрена.",
        "en": "Card has not been approved yet.",
        "zh-CN": "商品卡尚未批准。",
    },
    "market_fingerprint_conflict": {
        "ru": "Карточка изменилась после одобрения.",
        "en": "Card changed after approval.",
        "zh-CN": "商品卡在批准后已更改。",
    },
    "market_sku_invalid": {
        "ru": "SKU: до 64 символов (A-Z, a-z, 0-9, '-' и '_').",
        "en": "SKU: up to 64 characters (A-Z, a-z, 0-9, '-' and '_').",
        "zh-CN": "SKU：最多 64 个字符（A-Z、a-z、0-9、'-' 和 '_'）。",
    },
    "market_title_missing": {
        "ru": "Не задан заголовок.",
        "en": "Title is not set.",
        "zh-CN": "未设置标题。",
    },
    "market_title_too_long": {
        "ru": "Заголовок длиннее {limit} символов.",
        "en": "Title is longer than {limit} characters.",
        "zh-CN": "标题超过 {limit} 个字符。",
    },
    "market_description_missing": {
        "ru": "Описание не задано.",
        "en": "Description is not set.",
        "zh-CN": "未设置描述。",
    },
    "market_quantity_invalid": {
        "ru": "Количество не может быть отрицательным.",
        "en": "Quantity cannot be negative.",
        "zh-CN": "数量不能为负数。",
    },
    "market_images_missing": {
        "ru": "Нет фотографий товара (товар будет опубликован без фото).",
        "en": "No product photos (the product will be published without photos).",
        "zh-CN": "没有商品照片（商品将不带照片发布）。",
    },
    # уточнения
    "clarify_media_assign_summary": {
        "ru": "К какому товару относится это изображение ({summary})?",
        "en": "Which product does this image belong to ({summary})?",
        "zh-CN": "这张图片属于哪个商品（{summary}）？",
    },
    "clarify_media_assign_catalog": {
        "ru": "К какому товару относится это изображение из каталога?",
        "en": "Which catalog product does this image belong to?",
        "zh-CN": "这张图片属于目录中的哪个商品？",
    },
    "clarify_media_assign_filename": {
        "ru": "К какому товару привязать изображение «{filename}»?",
        "en": "Which product should image “{filename}” be attached to?",
        "zh-CN": "图片“{filename}”应关联到哪个商品？",
    },
    "clarify_product_merge": {
        "ru": "Похожие товары «{left}» и «{right}» — объединить их в одну карточку или оставить разными?",
        "en": "Similar products “{left}” and “{right}” — merge them into one card or keep them separate?",
        "zh-CN": "相似商品“{left}”和“{right}”——合并为一张商品卡还是保持独立？",
    },
    "clarify_merge_action": {
        "ru": "Объединить в один товар",
        "en": "Merge into one product",
        "zh-CN": "合并为一个商品",
    },
    "clarify_keep_separate_action": {
        "ru": "Оставить разными товарами",
        "en": "Keep as separate products",
        "zh-CN": "保持为不同商品",
    },
    "clarify_skip_action": {
        "ru": "Не товар / пропустить",
        "en": "Not a product / skip",
        "zh-CN": "不是商品 / 跳过",
    },
    "clarify_user_request": {
        "ru": "Запрос пользователя",
        "en": "User request",
        "zh-CN": "用户请求",
    },
    # preflight карточки (Bulk Edit / экспорт)
    "preflight_missing_title": {
        "ru": "Не заполнен заголовок карточки.",
        "en": "Card title is not filled.",
        "zh-CN": "商品卡标题未填写。",
    },
    "preflight_short_title": {
        "ru": "Заголовок карточки слишком короткий (менее 3 символов).",
        "en": "Card title is too short (less than 3 characters).",
        "zh-CN": "商品卡标题过短（少于 3 个字符）。",
    },
    "preflight_missing_description": {
        "ru": "Отсутствует описание товара.",
        "en": "Product description is missing.",
        "zh-CN": "缺少商品描述。",
    },
    "preflight_missing_price": {
        "ru": "Не указана цена товара.",
        "en": "Product price is not specified.",
        "zh-CN": "未指定商品价格。",
    },
    "preflight_non_positive_price": {
        "ru": "Цена товара должна быть больше нуля.",
        "en": "Product price must be greater than zero.",
        "zh-CN": "商品价格必须大于零。",
    },
    "preflight_invalid_price": {
        "ru": "Некорректный формат цены товара.",
        "en": "Invalid product price format.",
        "zh-CN": "商品价格格式不正确。",
    },
    "preflight_invalid_currency": {
        "ru": "Валюта должна быть указана в формате ISO 4217 (3 символа).",
        "en": "Currency must be in ISO 4217 format (3 characters).",
        "zh-CN": "货币必须以 ISO 4217 格式填写（3 个字符）。",
    },
    "preflight_missing_images": {
        "ru": "У карточки нет прикреплённых изображений.",
        "en": "The card has no attached images.",
        "zh-CN": "商品卡没有附加图片。",
    },
    "preflight_duplicate_images": {
        "ru": "В списке изображений обнаружены дубликаты.",
        "en": "Duplicate images found in the image list.",
        "zh-CN": "图片列表中发现重复图片。",
    },
    # ошибки публикации в магазин (CardPublicationResult.error_message)
    "publish_card_not_approved": {
        "ru": "Публикация доступна только для одобренных карточек (APPROVED).",
        "en": "Publishing is available only for approved cards (APPROVED).",
        "zh-CN": "仅已批准（APPROVED）的商品卡可发布。",
    },
    "publish_connection_required": {
        "ru": "Подключение к магазину WooCommerce не настроено.",
        "en": "Connection to the WooCommerce store is not configured.",
        "zh-CN": "未配置到 WooCommerce 商店的连接。",
    },
}

_PUBLISH_ERROR_CODE_TO_KEY: dict[str, str] = {
    "CARD_NOT_APPROVED": "publish_card_not_approved",
    "CONNECTION_REQUIRED": "publish_connection_required",
}


def localize_publication_error(code: str | None, message: str | None, locale: str | None) -> str | None:
    """Локализует сообщение об ошибке публикации по её коду (если он известен)."""
    if not code or message is None:
        return message
    key = _PUBLISH_ERROR_CODE_TO_KEY.get(code)
    if key is None:
        return message
    return system_text(key, locale)


_PREFLIGHT_CODE_TO_KEY: dict[str, str] = {
    "missing_title": "preflight_missing_title",
    "short_title": "preflight_short_title",
    "missing_description": "preflight_missing_description",
    "missing_price": "preflight_missing_price",
    "non_positive_price": "preflight_non_positive_price",
    "invalid_price": "preflight_invalid_price",
    "invalid_currency": "preflight_invalid_currency",
    "missing_images": "preflight_missing_images",
    "duplicate_images": "preflight_duplicate_images",
}


def localize_preflight_summary(summary: Any, locale: str | None) -> Any:
    """Локализует `PreflightHealthSummary` (карточка/экспорт) по кодам замечаний."""
    target = normalize_locale(locale)
    localized_issues = []
    for issue in summary.issues:
        key = _PREFLIGHT_CODE_TO_KEY.get(issue.code)
        if key is None:
            localized_issues.append(issue)
            continue
        localized_issues.append(issue.model_copy(update={"message": system_text(key, target)}))
    return summary.model_copy(update={"issues": localized_issues})


def system_text(key: str, locale: str | None = None, **params: Any) -> str:
    """Возвращает локализованный системный текст по ключу с подстановкой параметров."""
    variants = _TEXT_TABLE.get(key)
    if variants is None:
        return key
    target = normalize_locale(locale)
    template = variants.get(target) or variants.get(DEFAULT_LOCALE) or key
    if not params:
        return template
    try:
        return template.format(**params)
    except KeyError, IndexError, ValueError:
        return template


def has_system_text(key: str) -> bool:
    """True, если ключ есть в реестре системных сообщений."""
    return key in _TEXT_TABLE


def translate_dynamic_text(
    text: str | None,
    *,
    locale: str | None,
    translator: TextTranslator | None,
    cache: dict[str, str] | None = None,
) -> str | None:
    """Переводит динамический текст (название товара, visual_summary) на целевую локаль.

    При недоступности перевода возвращает исходный текст, чтобы не терять данные.
    """
    if text is None:
        return None
    cleaned = text.strip()
    if not cleaned:
        return cleaned
    target = normalize_locale(locale)
    source = detect_language(cleaned)
    if source == target:
        return cleaned
    cache_key = f"{target}:{source}:{cleaned}"
    if cache is not None and cache_key in cache:
        return cache[cache_key]
    if translator is None:
        return cleaned
    translated, ok = _translate_safely(translator, cleaned, source, target)
    result = translated if ok and translated else cleaned
    if cache is not None:
        cache[cache_key] = result
    return result


def localize_readiness_message(
    code: str,
    message: str,
    locale: str | None,
    *,
    params: Mapping[str, Any] | None = None,
    ok: bool | None = None,
) -> str:
    """Локализует сообщение проверки готовности по её `code` и `params`.

    Коды: `field:<name>`, `locales`, `media`, `clarifications`, `approval`.
    Если код незнаком — возвращает исходное `message` (обратная совместимость).
    """
    target = normalize_locale(locale)
    resolved = dict(params or {})
    if code.startswith("field:"):
        field_name = str(resolved.get("field") or code.split(":", 1)[1])
        label = _FIELD_LABELS.get(field_name, {}).get(target) or field_name
        passed = ok if ok is not None else not _field_missing_in_message(message)
        key = "readiness_field_ok" if passed else "readiness_field_missing"
        return system_text(key, target, field=label)
    if code == "locales":
        has_titled = resolved.get("has_titled_locale")
        untranslated = resolved.get("untranslated") or []
        if has_titled is None:
            has_titled = any(
                marker in message.lower() for marker in ("все локали", "all locales", "untranslated", "не переведено")
            )
        if has_titled and not untranslated:
            return system_text("readiness_locales_ok", target)
        parts: list[str] = []
        if not has_titled:
            parts.append(system_text("readiness_locales_missing", target))
        if untranslated:
            joined = ", ".join(map(str, untranslated))
            parts.append(system_text("readiness_locales_untranslated", target, locales=joined))
        return "; ".join(parts)
    if code == "media":
        have = resolved.get("have")
        need = resolved.get("need")
        if have is None or need is None:
            have, need = _extract_media_counts(message)
        return system_text("readiness_media", target, have=have, need=need)
    if code == "clarifications":
        count = resolved.get("count")
        if count is None:
            count = 0 if ("нет" in message.lower() or "no open" in message.lower()) else _extract_trailing_int(message)
        key = "readiness_clarifications_ok" if int(count) == 0 else "readiness_clarifications_open"
        return system_text(key, target, count=int(count))
    if code == "approval":
        approved = resolved.get("ok") if "ok" in resolved else ok
        if approved is None:
            approved = "не подтверждена" not in message.lower() and "not approved" not in message.lower()
        key = "readiness_approval_ok" if approved else "readiness_approval_missing"
        return system_text(key, target)
    return message


def _field_missing_in_message(message: str) -> bool:
    lowered = message.lower()
    return "не заполнено" in lowered or "missing" in lowered


def _extract_media_counts(message: str) -> tuple[int, int]:
    numbers = [int(token) for token in message.replace(":", " ").split() if token.isdigit()]
    if len(numbers) >= 2:
        return numbers[0], numbers[1]
    return (numbers[0] if numbers else 0), 0


def _extract_trailing_int(message: str) -> int:
    for token in reversed(message.replace(":", " ").split()):
        if token.isdigit():
            return int(token)
    return 0


def localize_marketplace_issue_message(
    code: str,
    message: str,
    locale: str | None,
    *,
    params: Mapping[str, Any] | None = None,
) -> str:
    """Локализует замечание готовности магазина по его `code`."""
    target = normalize_locale(locale)
    resolved = dict(params or {})
    direct = {
        "PRICE_MISSING": "market_price_missing",
        "PRICE_NOT_CONFIRMED": "market_price_not_confirmed",
        "PRICE_INVALID": "market_price_invalid",
        "CURRENCY_INVALID": "market_currency_invalid",
        "CURRENCY_UNSUPPORTED": "market_currency_unsupported",
        "CURRENCY_MISMATCH": "market_currency_mismatch",
        "VERSION_CONFLICT": "market_version_conflict",
        "FINGERPRINT_MISSING": "market_fingerprint_missing",
        "FINGERPRINT_CONFLICT": "market_fingerprint_conflict",
        "SKU_INVALID": "market_sku_invalid",
        "TITLE_MISSING": "market_title_missing",
        "TITLE_TOO_LONG": "market_title_too_long",
        "DESCRIPTION_MISSING": "market_description_missing",
        "QUANTITY_INVALID": "market_quantity_invalid",
        "IMAGES_MISSING": "market_images_missing",
    }
    key = direct.get(code)
    if key is None:
        return message
    if key == "market_currency_unsupported":
        resolved.setdefault("currency", _extract_word(message, kind="upper"))
        resolved.setdefault("adapter", _extract_word(message, kind="lower"))
    elif key == "market_currency_mismatch":
        tokens = _upper_tokens(message)
        resolved.setdefault("currency", tokens[0] if tokens else "")
        resolved.setdefault("store_currency", tokens[1] if len(tokens) > 1 else "")
    elif key == "market_version_conflict":
        numbers = [token for token in message.split() if token.strip(".,").isdigit()]
        resolved.setdefault("draft", numbers[0] if numbers else "")
        resolved.setdefault("actual", numbers[1] if len(numbers) > 1 else "")
    elif key == "market_title_too_long":
        resolved.setdefault("limit", _extract_trailing_int(message))
    return system_text(key, target, **resolved)


def _upper_tokens(message: str) -> list[str]:
    tokens: list[str] = []
    for raw in message.split():
        token = raw.strip(".,;:()«»\"'")
        if token and token.isupper() and token.isalpha() and len(token) >= 3:
            tokens.append(token)
    return tokens


def _extract_word(message: str, *, kind: str) -> str:
    if kind == "upper":
        tokens = _upper_tokens(message)
        return tokens[0] if tokens else ""
    for raw in reversed(message.split()):
        token = raw.strip(".,;:()«»\"'")
        if token and token.islower() and token.isalpha() and token not in {"не", "для", "and", "for"}:
            return token
    return ""


def localize_readiness_report(report: Any, locale: str | None) -> Any:
    """Возвращает копию `ReadinessReport` с локализованными сообщениями проверок."""
    target = normalize_locale(locale)
    localized_checks = [
        check.model_copy(
            update={
                "message": localize_readiness_message(
                    check.code,
                    check.message,
                    target,
                    params=getattr(check, "params", None),
                    ok=check.ok,
                )
            }
        )
        for check in report.checks
    ]
    return report.model_copy(update={"checks": localized_checks})


def localize_marketplace_report(report: Any, locale: str | None) -> Any:
    """Возвращает копию отчёта готовности магазина с локализованными замечаниями."""
    target = normalize_locale(locale)
    issues = [
        issue.model_copy(
            update={
                "message": localize_marketplace_issue_message(
                    issue.code,
                    issue.message,
                    target,
                    params=getattr(issue, "params", None),
                )
            }
        )
        for issue in report.issues
    ]
    return report.model_copy(update={"issues": issues})


def localize_marketplace_issue_list(issues: list[Any], locale: str | None) -> list[Any]:
    """Возвращает список замечаний готовности магазина с локализованными сообщениями."""
    target = normalize_locale(locale)
    return [
        issue.model_copy(
            update={
                "message": localize_marketplace_issue_message(
                    issue.code,
                    issue.message,
                    target,
                    params=getattr(issue, "params", None),
                )
            }
        )
        for issue in issues
    ]


def localize_clarification_question(
    reason: str | None,
    question_text: str,
    locale: str | None,
    *,
    params: Mapping[str, Any] | None = None,
    translator: TextTranslator | None = None,
    cache: dict[str, str] | None = None,
) -> str:
    """Локализует текст вопроса уточнения по `reason` и параметрам.

    Динамические части (названия, `visual_summary`) — через `translator`.
    """
    target = normalize_locale(locale)
    resolved = dict(params or {})
    reason_key = (reason or "").split(":", 1)[0]
    if reason_key == "SIMILAR_PRODUCTS_CONFLICT":
        left = str(resolved.get("left") or "")
        right = str(resolved.get("right") or "")
        return system_text("clarify_product_merge", target, left=left, right=right)
    if reason_key == "AMBIGUOUS_MEDIA_ASSOCIATION":
        if resolved.get("summary"):
            summary = translate_dynamic_text(
                str(resolved["summary"]), locale=target, translator=translator, cache=cache
            )
            return system_text("clarify_media_assign_summary", target, summary=summary or "")
        if resolved.get("filename"):
            return system_text("clarify_media_assign_filename", target, filename=str(resolved["filename"]))
        return system_text("clarify_media_assign_catalog", target)
    if reason_key == "USER_REQUEST":
        return system_text("clarify_user_request", target)
    return question_text


def localize_clarification_options(
    options: list[Any] | None,
    locale: str | None,
    *,
    translator: TextTranslator | None = None,
    cache: dict[str, str] | None = None,
) -> list[Any]:
    """Локализует варианты ответа уточнения: служебные действия — из реестра, названия — через переводчик."""
    target = normalize_locale(locale)
    result: list[Any] = []
    for option in options or []:
        if not isinstance(option, Mapping):
            result.append(option)
            continue
        localized = dict(option)
        action = localized.get("action")
        if action == "merge":
            localized["label"] = system_text("clarify_merge_action", target)
        elif action == "keep_separate":
            localized["label"] = system_text("clarify_keep_separate_action", target)
        elif action == "skip":
            localized["label"] = system_text("clarify_skip_action", target)
        elif isinstance(localized.get("label"), str):
            translated = translate_dynamic_text(localized["label"], locale=target, translator=translator, cache=cache)
            if translated is not None:
                localized["label"] = translated
        result.append(localized)
    return result
